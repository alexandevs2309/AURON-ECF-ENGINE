"""
Vistas API para el motor e-CF.

Endpoints principales:
- /api/auth/         — JWT login/refresh
- /api/tenants/      — CRUD tenants (superadmin only)
- /api/certificados/ — Upload/manage certificados .p12 (admin only)
- /api/secuencias/   — CRUD secuencias NCF + reservar (admin only)
- /api/documentos/   — CRUD documentos + firmar + enviar + consultar
- /api/build/        — Construir XML desde datos estructurados
"""
from django.contrib.auth.models import User
from django.http import Http404
from django.shortcuts import get_object_or_404
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from ecf_data.models import (
    CertificadoDigital,
    DocumentoECF,
    DocumentoECFRecibido,
    EstadoDocumento,
    SecuenciaNCF,
    Tenant,
    WebhookSubscription,
)

from .permissions import (
    IsAdmin,
    IsAdminOrOperadorFiscal,
    IsAuthenticated,
    IsConsultaOrAbove,
    TenantAccessMixin,
    TenantQuerySetMixin,
    _get_tenant_id,
)
from .webhooks import dispatch_webhooks

from .serializers import (
    BatchEnviarSerializer,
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
    RecibirECFSerializer,
    ReservarNumeroSerializer,
    RFCEDocumentoSerializer,
    SecuenciaNCFSerializer,
    TenantSerializer,
    UserSerializer,
    WebhookSubscriptionSerializer,
)


# ── Auth ─────────────────────────────────────────────────────────────

class CurrentUserView(APIView):
    """GET /api/auth/me/ — retorna el usuario autenticado."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(UserSerializer(request.user).data)


# ── Tenant ───────────────────────────────────────────────────────────

class TenantViewSet(viewsets.ModelViewSet):
    """CRUD de tenants. Solo superadmin puede gestionar tenants.

    Los tenants son recursos globales, no pertenecen a un tenant.
    Solo admin puede crear/editar/eliminar.
    Cualquier usuario autenticado puede listar/ver.
    """
    queryset = Tenant.objects.all()
    serializer_class = TenantSerializer
    permission_classes = [IsAdmin]
    filterset_fields = ["rnc", "ambiente", "activo"]

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [IsConsultaOrAbove()]
        return [IsAdmin()]


# ── CertificadoDigital ──────────────────────────────────────────────

class CertificadoDigitalViewSet(TenantQuerySetMixin, TenantAccessMixin, viewsets.ModelViewSet):
    """Upload y gestión de certificados .p12 cifrados.

    Lectura: cualquier rol.
    Crear/editar/eliminar: solo admin.
    """
    permission_classes = [IsAdmin]

    def get_queryset(self):
        return self._apply_tenant_filter(
            CertificadoDigital.objects.select_related("tenant")
        )

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [IsConsultaOrAbove()]
        return [IsAdmin()]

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

class SecuenciaNCFViewSet(TenantQuerySetMixin, TenantAccessMixin, viewsets.ModelViewSet):
    """CRUD de secuencias NCF + acción reservar_siguiente_numero.

    Lectura: cualquier rol.
    Crear/editar/eliminar/reservar: solo admin.
    """
    serializer_class = SecuenciaNCFSerializer
    permission_classes = [IsAdmin]
    filterset_fields = ["tipo_documento", "activa"]

    def get_queryset(self):
        return self._apply_tenant_filter(
            SecuenciaNCF.objects.select_related("tenant")
        )

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [IsConsultaOrAbove()]
        return [IsAdmin()]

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

class DocumentoECFViewSet(TenantQuerySetMixin, TenantAccessMixin, viewsets.ModelViewSet):
    """CRUD de documentos e-CF + acciones de ciclo de vida.

    Permisos por acción:
    - list/retrieve: cualquier rol (consulta incluido)
    - create/contingencia: admin u operador_fiscal
    - firmar/enviar/rfce/batch-enviar: admin u operador_fiscal
    - aceptar/rechazar/consultar-estado: solo admin
    """
    permission_classes = [IsConsultaOrAbove]
    filterset_fields = ["tipo_documento", "estado"]

    def get_queryset(self):
        qs = DocumentoECF.objects.select_related("tenant", "certificado")
        encf = self.request.query_params.get("encf")
        if encf:
            qs = qs.filter(encf=encf)
        return self._apply_tenant_filter(qs)

    def get_serializer_class(self):
        if self.action == "retrieve":
            return DocumentoECFDetailSerializer
        return DocumentoECFSerializer

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [IsConsultaOrAbove()]
        if self.action in ("firmar", "enviar", "rfce", "batch_enviar",
                           "create", "contingencia", "update", "partial_update"):
            return [IsAdminOrOperadorFiscal()]
        if self.action in ("aceptar", "rechazar", "consultar_estado",
                           "destroy"):
            return [IsAdmin()]
        return [IsConsultaOrAbove()]

    def batch_enviar(self, request):
        """POST /api/documentos/batch-enviar/ — envía múltiples documentos firmados a DGII."""
        ser = BatchEnviarSerializer(data=request.data)
        ser.is_valid(raise_exception=True)

        doc_ids = ser.validated_data["documento_ids"]
        token = ser.validated_data["token"]

        tenant_id = _get_tenant_id(request.user)
        docs = DocumentoECF.objects.filter(
            pk__in=doc_ids, estado=EstadoDocumento.FIRMADO, tenant_id=tenant_id,
        )
        results = []

        for doc in docs:
            try:
                from ecf_dgii_client.client import submit_ecf
                result = submit_ecf(bytes(doc.xml_signed), token)
                track_id = result.get("trackId", result.get("TrackId", ""))
                doc.marcar_enviado(track_id)
                doc.dgii_response = result
                doc.save(update_fields=["dgii_response"])
                dispatch_webhooks(doc, "enviado")
                results.append({"id": doc.pk, "encf": doc.encf, "status": "enviado", "track_id": track_id})
            except Exception as e:
                results.append({"id": doc.pk, "encf": doc.encf, "status": "error", "error": str(e)})

        return Response({
            "total_enviados": sum(1 for r in results if r["status"] == "enviado"),
            "total_errores": sum(1 for r in results if r["status"] == "error"),
            "results": results,
        })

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
            dispatch_webhooks(doc, "enviado")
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
        dispatch_webhooks(doc, "aceptado")
        return Response(DocumentoECFSerializer(doc).data)

    @action(detail=True, methods=["post"], url_path="rechazar")
    def rechazar(self, request, pk=None):
        """POST /api/documentos/{id}/rechazar/ — marca como rechazado."""
        doc = self.get_object()
        try:
            doc.marcar_rechazado(dgii_response=request.data.get("dgii_response"))
        except ValueError as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        dispatch_webhooks(doc, "rechazado")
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
                dispatch_webhooks(doc, "aceptado")
            elif "rechazado" in dgii_estado:
                doc.marcar_rechazado(dgii_response=result)
                dispatch_webhooks(doc, "rechazado")
            else:
                doc.dgii_response = result
                doc.save(update_fields=["dgii_response"])
                dispatch_webhooks(doc, "consultar_estado")
        except Exception as e:
            return Response(
                {"error": f"Error al consultar DGII: {e}"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(DocumentoECFSerializer(doc).data)

    @action(detail=True, methods=["post"], url_path="rfce")
    def rfce(self, request, pk=None):
        """POST /api/documentos/{id}/rfce/ — envía tipo 32 como RFCE (facturas < $250k)."""
        doc = self.get_object()

        if doc.tipo_documento != 32:
            return Response(
                {"error": "RFCE solo aplica para facturas de consumo (tipo 32)."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        ser = RFCEDocumentoSerializer(data=request.data)
        ser.is_valid(raise_exception=True)

        if not doc.xml_signed:
            return Response(
                {"error": "El documento no está firmado."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            from ecf_dgii_client.client import submit_rfce
            result = submit_rfce(bytes(doc.xml_signed), ser.validated_data["token"])
            track_id = result.get("trackId", result.get("TrackId", ""))
            doc.marcar_enviado(track_id)
            doc.dgii_response = result
            doc.save(update_fields=["dgii_response"])
            dispatch_webhooks(doc, "enviado")
        except Exception as e:
            return Response(
                {"error": f"Error al enviar RFCE a DGII: {e}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(DocumentoECFSerializer(doc).data)

    @action(detail=False, methods=["post"], url_path="batch-enviar")
    def batch_enviar_action(self, request):
        """POST /api/documentos/batch-enviar/ — envía múltiples documentos firmados a DGII."""
        ser = BatchEnviarSerializer(data=request.data)
        ser.is_valid(raise_exception=True)

        doc_ids = ser.validated_data["documento_ids"]
        token = ser.validated_data["token"]

        tenant_id = _get_tenant_id(request.user)
        docs = DocumentoECF.objects.filter(
            pk__in=doc_ids, estado=EstadoDocumento.FIRMADO, tenant_id=tenant_id,
        )
        results = []

        for doc in docs:
            try:
                from ecf_dgii_client.client import submit_ecf
                result = submit_ecf(bytes(doc.xml_signed), token)
                track_id = result.get("trackId", result.get("TrackId", ""))
                doc.marcar_enviado(track_id)
                doc.dgii_response = result
                doc.save(update_fields=["dgii_response"])
                dispatch_webhooks(doc, "enviado")
                results.append({"id": doc.pk, "encf": doc.encf, "status": "enviado", "track_id": track_id})
            except Exception as e:
                results.append({"id": doc.pk, "encf": doc.encf, "status": "error", "error": str(e)})

        return Response({
            "total_enviados": sum(1 for r in results if r["status"] == "enviado"),
            "total_errores": sum(1 for r in results if r["status"] == "error"),
            "results": results,
        })


# ── Build XML ───────────────────────────────────────────────────────

class BuildXMLView(APIView):
    """POST /api/build/{tipo}/ — construye XML sin firmar desde datos JSON.

    Tipos: 31, 32, 33, 34.
    Retorna el XML como string en campo 'xml'.
    Requiere rol admin u operador_fiscal.
    """
    permission_classes = [IsAdminOrOperadorFiscal]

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


# ── Receptor de e-CFs ──────────────────────────────────────────────


class RecibirECFView(APIView):
    """POST /api/recibir/ — recibe un e-CF de otro contribuyente.

    El tenant se deriva del usuario autenticado, NO del body del request.
    """

    permission_classes = [IsAdminOrOperadorFiscal]

    def post(self, request):
        ser = RecibirECFSerializer(data=request.data)
        ser.is_valid(raise_exception=True)

        tenant_id = _get_tenant_id(request.user)
        tenant = get_object_or_404(Tenant, pk=tenant_id)

        import base64
        xml_data = ser.validated_data["xml_signed"]
        if ser.validated_data["formato"] == "base64":
            try:
                xml_bytes = base64.b64decode(xml_data)
            except Exception:
                return Response({"error": "base64 invalido."}, status=status.HTTP_400_BAD_REQUEST)
        else:
            xml_bytes = xml_data.encode("utf-8")

        try:
            from lxml import etree
            root = etree.fromstring(xml_bytes)
            ns = {"ecf": "http://dgii.gov.do/ecf/v1"}

            def _find(tag):
                el = root.find(f".//ecf:{tag}", ns)
                return el if el is not None else root.find(f".//{tag}")

            encf_el = _find("Encf")
            rnc_el = _find("RNCEmisor")
            razon_el = _find("RazonSocialEmisor")
            monto_el = _find("MontoTotal")
            itbis_el = _find("TotalITBIS")
            tipo_el = _find("TipoECF")
            fecha_el = _find("FechaEmision")

            encf = encf_el.text if encf_el is not None else ""
            rnc_emisor = rnc_el.text if rnc_el is not None else ""
            razon_social = razon_el.text if razon_el is not None else ""
            monto_total = float(monto_el.text or 0) if monto_el is not None else 0
            total_itbis = float(itbis_el.text or 0) if itbis_el is not None else 0
            tipo_doc = int(tipo_el.text or 32) if tipo_el is not None else 32
            fecha_str = fecha_el.text if fecha_el is not None else None

            from datetime import datetime as dt
            fecha_emision = None
            if fecha_str:
                for fmt in ("%d-%m-%Y", "%Y-%m-%d"):
                    try:
                        fecha_emision = dt.strptime(fecha_str, fmt).date()
                        break
                    except ValueError:
                        continue
        except Exception as e:
            return Response({"error": f"Error al parsear XML: {e}"}, status=status.HTTP_400_BAD_REQUEST)

        if DocumentoECFRecibido.objects.filter(tenant=tenant, encf=encf).exists():
            return Response({"error": f"El e-CF {encf} ya fue recibido."}, status=status.HTTP_409_CONFLICT)

        recibido = DocumentoECFRecibido.objects.create(
            tenant=tenant, tipo_documento=tipo_doc, encf=encf,
            rnc_emisor=rnc_emisor, razon_social_emisor=razon_social,
            monto_total=monto_total, total_itbis=total_itbis,
            xml_signed=xml_bytes, fecha_emision=fecha_emision, estado="recibido",
        )
        return Response({"id": recibido.pk, "encf": encf, "rnc_emisor": rnc_emisor, "estado": "recibido"},
                        status=status.HTTP_201_CREATED)


# ── Catálogos DGII ─────────────────────────────────────────────────


CATALOGOS = {
    "unidades_medida": [
        {"codigo": 1, "nombre": "Unidad"}, {"codigo": 2, "nombre": "Gramos"},
        {"codigo": 3, "nombre": "Kilogramos"}, {"codigo": 4, "nombre": "Litros"},
        {"codigo": 5, "nombre": "Galones"}, {"codigo": 6, "nombre": "Onzas"},
        {"codigo": 7, "nombre": "Metro"}, {"codigo": 8, "nombre": "Metro Cuadrado"},
        {"codigo": 9, "nombre": "Metro Cubico"}, {"codigo": 10, "nombre": "Pieza"},
        {"codigo": 11, "nombre": "Par"}, {"codigo": 12, "nombre": "Docena"},
        {"codigo": 13, "nombre": "Quintal"}, {"codigo": 14, "nombre": "Tonelada"},
        {"codigo": 15, "nombre": "Medio"},
    ],
    "tipos_pago": [
        {"codigo": 1, "nombre": "Contado"}, {"codigo": 2, "nombre": "Credito"},
        {"codigo": 3, "nombre": "Tarjeta Credito"}, {"codigo": 4, "nombre": "Tarjeta Debito"},
        {"codigo": 5, "nombre": "Cheque"},
    ],
    "tipos_ingresos": [
        {"codigo": "01", "nombre": "Ventas"}, {"codigo": "02", "nombre": "Servicios"},
        {"codigo": "03", "nombre": "Both"},
    ],
    "indicador_facturacion": [
        {"codigo": 1, "nombre": "Fisico"}, {"codigo": 2, "nombre": "Electronico"},
    ],
    "indicador_bien_servicio": [
        {"codigo": 1, "nombre": "Bien"}, {"codigo": 2, "nombre": "Servicio"},
    ],
    "codigo_modificacion": [
        {"codigo": 1, "nombre": "Anula"}, {"codigo": 2, "nombre": "Corrige Texto"},
        {"codigo": 3, "nombre": "Corrige Montos"}, {"codigo": 4, "nombre": "Reemplazo"},
        {"codigo": 5, "nombre": "Ref. Consumo"},
    ],
}


class CatalogoView(APIView):
    """GET /api/catalogos/ o GET /api/catalogos/{nombre}/"""

    permission_classes = [IsConsultaOrAbove]

    def get(self, request, nombre=None):
        if nombre:
            if nombre not in CATALOGOS:
                return Response(
                    {"error": f"Catalogo '{nombre}' no encontrado. Disponibles: {list(CATALOGOS.keys())}"},
                    status=status.HTTP_404_NOT_FOUND,
                )
            return Response({"nombre": nombre, "items": CATALOGOS[nombre]})
        return Response({"catalogos": list(CATALOGOS.keys())})


# ── Export / Backup ─────────────────────────────────────────────────


class ExportDocumentoView(APIView):
    """GET /api/export/{id}/ — descarga el XML de un documento.

    Valida que el documento pertenece al tenant del usuario.
    """

    permission_classes = [IsConsultaOrAbove]

    def get(self, request, pk):
        doc = get_object_or_404(DocumentoECF, pk=pk)
        tenant_id = _get_tenant_id(request.user)
        if not request.user.is_superuser and doc.tenant_id != tenant_id:
            raise Http404
        xml_data = doc.xml_signed or doc.xml_unsigned
        if not xml_data:
            return Response({"error": "El documento no tiene XML."}, status=status.HTTP_404_NOT_FOUND)
        from django.http import HttpResponse
        resp = HttpResponse(bytes(xml_data), content_type="application/xml")
        resp["Content-Disposition"] = f'attachment; filename="{doc.encf}.xml"'
        return resp


class ExportHistorialView(APIView):
    """GET /api/export/historial/{tenant_id}/ — historial de docs como JSON.

    is_superuser puede ver historial de cualquier tenant.
    Otros usuarios solo pueden ver el historial de su propio tenant.
    """

    permission_classes = [IsConsultaOrAbove]

    def get(self, request, tenant_id):
        tenant = get_object_or_404(Tenant, pk=tenant_id)
        user_tenant_id = _get_tenant_id(request.user)
        if not request.user.is_superuser and user_tenant_id != tenant_id:
            raise Http404
        docs = DocumentoECF.objects.filter(tenant=tenant).order_by("-creado_en")
        historial = []
        for doc in docs:
            historial.append({
                "encf": doc.encf, "tipo_documento": doc.tipo_documento,
                "estado": doc.estado, "track_id": doc.track_id,
                "fecha_emision": doc.fecha_emision.isoformat(),
                "creado_en": doc.creado_en.isoformat(),
                "firmado_en": doc.firmado_en.isoformat() if doc.firmado_en else None,
                "enviado_en": doc.enviado_en.isoformat() if doc.enviado_en else None,
                "aceptado_en": doc.aceptado_en.isoformat() if doc.aceptado_en else None,
                "rechazado_en": doc.rechazado_en.isoformat() if doc.rechazado_en else None,
            })
        from django.http import JsonResponse
        return JsonResponse({
            "tenant": {"id": tenant.pk, "rnc": tenant.rnc, "razon_social": tenant.razon_social},
            "total_documentos": len(historial), "documentos": historial,
        })


# ── Webhooks ────────────────────────────────────────────────────────


class WebhookViewSet(TenantQuerySetMixin, TenantAccessMixin, viewsets.ModelViewSet):
    """CRUD de suscripciones a webhooks para notificaciones de estado.

    Lectura: cualquier rol.
    Crear/editar/eliminar: admin u operador_fiscal.
    """
    serializer_class = WebhookSubscriptionSerializer
    permission_classes = [IsAdminOrOperadorFiscal]

    def get_queryset(self):
        return self._apply_tenant_filter(
            WebhookSubscription.objects.select_related("tenant")
        )

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [IsConsultaOrAbove()]
        return [IsAdminOrOperadorFiscal()]
