"""
Vistas API para el motor e-CF.

Endpoints principales:
- /api/auth/         — JWT login/refresh
- /api/tenants/      — CRUD tenants
- /api/certificados/ — Upload/manage certificados .p12
- /api/secuencias/   — CRUD secuencias NCF + reservar número
- /api/documentos/   — CRUD documentos + firmar + enviar + consultar
- /api/build/        — Construir XML desde datos estructurados
"""
from django.contrib.auth.models import User
from django.shortcuts import get_object_or_404
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from ecf_data.models import (
    CertificadoDigital,
    DocumentoECF,
    EstadoDocumento,
    SecuenciaNCF,
    Tenant,
)

from .serializers import (
    BuildECF31Serializer,
    BuildECF32Serializer,
    BuildECF33Serializer,
    BuildECF34Serializer,
    CertificadoDigitalReadSerializer,
    CertificadoDigitalSerializer,
    ConsultarEstadoSerializer,
    DocumentoECFDetailSerializer,
    DocumentoECFSerializer,
    EnviarDocumentoSerializer,
    FirmarDocumentoSerializer,
    ReservarNumeroSerializer,
    SecuenciaNCFSerializer,
    TenantSerializer,
    UserSerializer,
)


# ── Auth ─────────────────────────────────────────────────────────────

class CurrentUserView(APIView):
    """GET /api/auth/me/ — retorna el usuario autenticado."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        return Response(UserSerializer(request.user).data)


# ── Tenant ───────────────────────────────────────────────────────────

class TenantViewSet(viewsets.ModelViewSet):
    """CRUD de tenants (empresas contribuyentes)."""
    queryset = Tenant.objects.all()
    serializer_class = TenantSerializer
    permission_classes = [permissions.IsAuthenticated]
    filterset_fields = ["rnc", "ambiente", "activo"]


# ── CertificadoDigital ──────────────────────────────────────────────

class CertificadoDigitalViewSet(viewsets.ModelViewSet):
    """Upload y gestión de certificados .p12 cifrados."""
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        qs = CertificadoDigital.objects.select_related("tenant")
        tenant_id = self.request.query_params.get("tenant")
        if tenant_id:
            qs = qs.filter(tenant_id=tenant_id)
        return qs

    def get_serializer_class(self):
        if self.action in ("list", "retrieve"):
            return CertificadoDigitalReadSerializer
        return CertificadoDigitalSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        cert = serializer.save()
        return Response(
            CertificadoDigitalReadSerializer(cert).data,
            status=status.HTTP_201_CREATED,
        )


# ── SecuenciaNCF ────────────────────────────────────────────────────

class SecuenciaNCFViewSet(viewsets.ModelViewSet):
    """CRUD de secuencias NCF + acción reservar_siguiente_numero."""
    queryset = SecuenciaNCF.objects.select_related("tenant")
    serializer_class = SecuenciaNCFSerializer
    permission_classes = [permissions.IsAuthenticated]
    filterset_fields = ["tenant", "tipo_documento", "activa"]

    @action(detail=True, methods=["post"], url_path="reservar")
    def reservar(self, request, pk=None):
        """POST /api/secuencias/{id}/reservar/ — reserva el siguiente NCF."""
        secuencia = self.get_object()
        try:
            numero = secuencia.reservar_siguiente_numero()
        except ValueError as e:
            return Response(
                {"error": str(e)},
                status=status.HTTP_409_CONFLICT,
            )
        secuencia.refresh_from_db()
        return Response({
            "numero_reservado": numero,
            "proximo_numero": secuencia.proximo_numero,
            "agotada": secuencia.proximo_numero > secuencia.rango_fin,
        })


# ── DocumentoECF ────────────────────────────────────────────────────

class DocumentoECFViewSet(viewsets.ModelViewSet):
    """CRUD de documentos e-CF + acciones de ciclo de vida.

    Acciones:
    - firmar: BORRADOR → FIRMADO
    - enviar: FIRMADO → ENVIADO
    - aceptar: ENVIADO → ACEPTADO
    - rechazar: ENVIADO → RECHAZADO
    - contingencia: BORRADOR → EN_CONTINGENCIA
    """
    permission_classes = [permissions.IsAuthenticated]
    filterset_fields = ["tenant", "tipo_documento", "estado"]

    def get_queryset(self):
        qs = DocumentoECF.objects.select_related("tenant", "certificado")
        tenant_id = self.request.query_params.get("tenant")
        if tenant_id:
            qs = qs.filter(tenant_id=tenant_id)
        encf = self.request.query_params.get("encf")
        if encf:
            qs = qs.filter(encf=encf)
        return qs

    def get_serializer_class(self):
        if self.action == "retrieve":
            return DocumentoECFDetailSerializer
        return DocumentoECFSerializer

    @action(detail=True, methods=["post"], url_path="firmar")
    def firmar(self, request, pk=None):
        """POST /api/documentos/{id}/firmar/ — firma el documento con un certificado."""
        doc = self.get_object()
        ser = FirmarDocumentoSerializer(data=request.data)
        ser.is_valid(raise_exception=True)

        cert = get_object_or_404(
            CertificadoDigital, pk=ser.validated_data["certificado_id"], tenant=doc.tenant,
        )

        if not doc.xml_unsigned:
            return Response(
                {"error": "El documento no tiene XML unsigned para firmar."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            from ecf_signing import sign_ecf
            p12_bytes = cert.get_p12_bytes(cert.get_password())
            xml_signed = sign_ecf(bytes(doc.xml_unsigned), p12_bytes, cert.get_password())
            doc.marcar_firmado(xml_signed, cert)
        except Exception as e:
            return Response(
                {"error": f"Error al firmar: {e}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(DocumentoECFSerializer(doc).data)

    @action(detail=True, methods=["post"], url_path="enviar")
    def enviar(self, request, pk=None):
        """POST /api/documentos/{id}/enviar/ — envía a DGII y marca track_id."""
        doc = self.get_object()
        ser = EnviarDocumentoSerializer(data=request.data)
        ser.is_valid(raise_exception=True)

        if not doc.xml_signed:
            return Response(
                {"error": "El documento no está firmado."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            from ecf_dgii_client.client import submit_ecf
            result = submit_ecf(bytes(doc.xml_signed), ser.validated_data["token"])
            track_id = result.get("trackId", result.get("TrackId", ""))
            doc.marcar_enviado(track_id)
            doc.dgii_response = result
            doc.save(update_fields=["dgii_response"])
        except Exception as e:
            return Response(
                {"error": f"Error al enviar a DGII: {e}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(DocumentoECFSerializer(doc).data)

    @action(detail=True, methods=["post"], url_path="aceptar")
    def aceptar(self, request, pk=None):
        """POST /api/documentos/{id}/aceptar/ — marca como aceptado."""
        doc = self.get_object()
        try:
            doc.marcar_aceptado()
        except ValueError as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(DocumentoECFSerializer(doc).data)

    @action(detail=True, methods=["post"], url_path="rechazar")
    def rechazar(self, request, pk=None):
        """POST /api/documentos/{id}/rechazar/ — marca como rechazado."""
        doc = self.get_object()
        try:
            doc.marcar_rechazado(dgii_response=request.data.get("dgii_response"))
        except ValueError as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(DocumentoECFSerializer(doc).data)

    @action(detail=True, methods=["post"], url_path="contingencia")
    def contingencia(self, request, pk=None):
        """POST /api/documentos/{id}/contingencia/ — pone en contingencia."""
        doc = self.get_object()
        try:
            doc.marcar_contingencia()
        except ValueError as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(DocumentoECFSerializer(doc).data)

    @action(detail=True, methods=["post"], url_path="consultar-estado")
    def consultar_estado(self, request, pk=None):
        """POST /api/documentos/{id}/consultar-estado/ — consulta estado en DGII."""
        doc = self.get_object()
        if not doc.track_id:
            return Response(
                {"error": "El documento no tiene track_id (no fue enviado)."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        ser = ConsultarEstadoSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        try:
            from ecf_dgii_client.client import query_result_by_trackid
            result = query_result_by_trackid(doc.track_id, ser.validated_data["token"])
            dgii_estado = result.get("estado", "").lower()
            if "aceptado" in dgii_estado:
                doc.marcar_aceptado(dgii_response=result)
            elif "rechazado" in dgii_estado:
                doc.marcar_rechazado(dgii_response=result)
            else:
                doc.dgii_response = result
                doc.save(update_fields=["dgii_response"])
        except Exception as e:
            return Response(
                {"error": f"Error al consultar DGII: {e}"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(DocumentoECFSerializer(doc).data)


# ── Build XML ───────────────────────────────────────────────────────

class BuildXMLView(APIView):
    """POST /api/build/{tipo}/ — construye XML sin firmar desde datos JSON.

    Tipos: 31, 32, 33, 34.
    Retorna el XML como string en campo 'xml'.
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, tipo):
        tipo = int(tipo)
        from ecf_builder import ecf31_to_xml, ecf32_to_xml, ecf33_to_xml, ecf34_to_xml
        from ecf_builder.models import (
            ECF31, ECF32, ECF33, ECF34,
            Emisor, Totales, Item,
            Comprador31, Comprador32,
            IdDoc, IdDoc33, IdDoc34,
            InformacionReferencia,
        )

        BUILDERS = {
            31: (BuildECF31Serializer, ecf31_to_xml),
            32: (BuildECF32Serializer, ecf32_to_xml),
            33: (BuildECF33Serializer, ecf33_to_xml),
            34: (BuildECF34Serializer, ecf34_to_xml),
        }

        if tipo not in BUILDERS:
            return Response(
                {"error": f"Tipo {tipo} no soportado. Use 31, 32, 33 o 34."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer_cls, builder_fn = BUILDERS[tipo]
        ser = serializer_cls(data=request.data)
        ser.is_valid(raise_exception=True)

        from datetime import datetime, timedelta, timezone
        tz_rd = timezone(timedelta(hours=-4))
        fecha_hora_firma = datetime.now(tz_rd).strftime("%d-%m-%Y %H:%M:%S")

        try:
            data = dict(ser.validated_data)
            emisor_data = data.pop("emisor")
            comprador_data = data.pop("comprador", None)
            totales_data = data.pop("totales")
            items_data = data.pop("items")
            informacion_ref_data = data.pop("informacion_referencia", None)

            emisor = Emisor(**emisor_data)
            totales = Totales(**totales_data)
            items = [Item(**item) for item in items_data]

            if tipo == 31:
                id_doc = IdDoc(
                    tipo_ecf=31,
                    encf=data["encf"],
                    tipo_ingresos=data["tipo_ingresos"],
                    tipo_pago=data["tipo_pago"],
                    fecha_vencimiento_secuencia=data.get("fecha_vencimiento_secuencia"),
                )
                comprador = Comprador31(**comprador_data) if comprador_data else Comprador32()
                doc_model = ECF31(
                    id_doc=id_doc, emisor=emisor, comprador=comprador,
                    totales=totales, items=items,
                    fecha_hora_firma=fecha_hora_firma,
                )
            elif tipo == 32:
                id_doc = IdDoc(
                    tipo_ecf=32,
                    encf=data["encf"],
                    tipo_ingresos=data["tipo_ingresos"],
                    tipo_pago=data["tipo_pago"],
                    fecha_vencimiento_secuencia=data.get("fecha_vencimiento_secuencia"),
                )
                comprador = Comprador32(**comprador_data) if comprador_data else Comprador32()
                doc_model = ECF32(
                    id_doc=id_doc, emisor=emisor, comprador=comprador,
                    totales=totales, items=items,
                    fecha_hora_firma=fecha_hora_firma,
                )
            elif tipo == 33:
                informacion_ref = InformacionReferencia(**informacion_ref_data)
                comprador = Comprador32(**comprador_data) if comprador_data else None
                id_doc = IdDoc33(
                    tipo_ecf=33,
                    encf=data["encf"],
                    fecha_vencimiento_secuencia=data["fecha_vencimiento_secuencia"],
                )
                doc_model = ECF33(
                    id_doc=id_doc, emisor=emisor, totales=totales,
                    items=items, informacion_referencia=informacion_ref,
                    fecha_hora_firma=fecha_hora_firma, comprador=comprador,
                )
            else:
                informacion_ref = InformacionReferencia(**informacion_ref_data)
                comprador = Comprador32(**comprador_data) if comprador_data else None
                id_doc = IdDoc34(
                    tipo_ecf=34,
                    encf=data["encf"],
                    indicador_nota_credito=data["indicador_nota_credito"],
                )
                doc_model = ECF34(
                    id_doc=id_doc, emisor=emisor, totales=totales,
                    items=items, informacion_referencia=informacion_ref,
                    fecha_hora_firma=fecha_hora_firma, comprador=comprador,
                )

            xml_bytes = builder_fn(doc_model)
            return Response({
                "tipo_ecf": tipo,
                "xml": xml_bytes.decode("utf-8"),
                "fecha_hora_firma": fecha_hora_firma,
            })

        except Exception as e:
            return Response(
                {"error": f"Error al construir XML: {e}"},
                status=status.HTTP_400_BAD_REQUEST,
            )
