"""
Vistas de reenvío inteligente (reenvío inteligente) para documentos e-CF.

Endpoints:
- POST /api/documentos/{id}/reenviar/         — RECHAZADO → FIRMADO (requiere re-firmar)
- POST /api/documentos/{id}/reenviar-directo/  — reenvía a DGII sin re-firmar
"""
import logging

from django.http import Http404
from drf_spectacular.utils import extend_schema
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from ecf_data.models import DocumentoECF, EstadoDocumento
from .audit import log_action
from .idempotency import check_idempotency, mark_submitted
from .permissions import IsEmisor, _resolve_profile
from .serializers import DocumentoECFSerializer, EnviarDocumentoSerializer
from .views import _token_de, _error_canal_rfce
from .webhooks import dispatch_webhooks

logger = logging.getLogger(__name__)


def _get_tenant_document(request, pk):
    """Obtiene un documento verificando que pertenece al tenant del usuario.

    super_admin puede acceder a cualquier documento.
    Otros roles solo acceden a documentos de su propio tenant.
    """
    profile = _resolve_profile(request)
    if profile is None:
        raise Http404

    qs = DocumentoECF.objects.all()
    if not profile.is_super_admin:
        qs = qs.filter(tenant_id=profile.tenant_id)

    doc = qs.select_related("tenant", "certificado").filter(pk=pk).first()
    if doc is None:
        raise Http404
    return doc


class ReenviarDocumentoView(APIView):
    """POST /api/documentos/{id}/reenviar/ — prepara para reenvío."""

    permission_classes = [permissions.IsAuthenticated, IsEmisor]

    @extend_schema(
        summary="Reenviar e-CF rechazado",
        description=(
            "Prepara un e-CF rechazado para reenvío. "
            "RECHAZADO → FIRMADO. Luego debe firmarse y enviarse nuevamente."
        ),
        tags=["Documentos e-CF"],
    )
    def post(self, request, pk):
        doc = _get_tenant_document(request, pk)
        try:
            doc.marcar_para_reenvio()
        except ValueError as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        log_action(request, "reenviar", "DocumentoECF", doc.pk,
                   changes={"estado": {"old": "rechazado", "new": "firmado"}})
        return Response(DocumentoECFSerializer(doc).data)


class ReenviarDirectoView(APIView):
    """POST /api/documentos/{id}/reenviar-directo/ — reenvía sin re-firmar."""

    permission_classes = [permissions.IsAuthenticated, IsEmisor]

    @extend_schema(
        summary="Reenviar directo a DGII",
        description=(
            "Reenvía un documento rechazado directamente a DGII sin re-firmar. "
            "Solo para documentos que conservan su xml_signed válido."
        ),
        tags=["Documentos e-CF"],
        request=EnviarDocumentoSerializer,
    )
    def post(self, request, pk):
        doc = _get_tenant_document(request, pk)

        if doc.estado != EstadoDocumento.RECHAZADO:
            return Response(
                {"error": f"Solo se pueden reenviar documentos rechazados. Estado actual: {doc.get_estado_display()}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not doc.xml_signed:
            return Response(
                {"error": "El documento no tiene XML firmado para reenviar."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        ser = EnviarDocumentoSerializer(data=request.data)
        ser.is_valid(raise_exception=True)

        cached = check_idempotency(doc.pk, doc.tenant_id)
        if cached:
            return Response(DocumentoECFSerializer(doc).data)

        try:
            from django.db import transaction
            from ecf_dgii_client.client import submit_ecf
            from ecf_dgii_client.rate_limiter import dgii_rate_limit
            from ecf_dgii_client.exceptions import (
                ECFRejectionError,
                PermanentRejectionError,
                ECFSubmitTimeoutError,
                TemporaryDGIIError,
            )

            with transaction.atomic():
                doc = DocumentoECF.objects.select_for_update().get(
                    pk=doc.pk, tenant_id=doc.tenant_id,
                )
                if doc.estado not in (
                    EstadoDocumento.RECHAZADO,
                    EstadoDocumento.FIRMADO,
                    EstadoDocumento.EN_CONTINGENCIA,
                ):
                    return Response(
                        {"error": f"No se puede reenviar: estado actual es '{doc.get_estado_display()}'."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                if not doc.xml_signed:
                    return Response(
                        {"error": "El documento no tiene XML firmado para reenviar."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                error_canal = _error_canal_rfce(doc)
                if error_canal:
                    return Response(
                        {"error": error_canal},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                token = _token_de(request, ser.validated_data, doc)
                with dgii_rate_limit():
                    result = submit_ecf(
                        bytes(doc.xml_signed), token, ambiente=doc.tenant.ambiente,
                    )
                track_id = result.get("trackId", result.get("TrackId", ""))
                doc.marcar_enviado(track_id)
                doc.dgii_response = result
                doc.save(update_fields=["dgii_response"])
        except ECFRejectionError as e:
            try:
                doc.marcar_rechazado(dgii_response={
                    "error": str(e), "contexto": "Reenviar",
                    "status_code": getattr(e, "status_code", None),
                    "dgii_code": getattr(e, "dgii_code", None),
                })
            except ValueError:
                pass
            dispatch_webhooks(doc, "rechazado")
            return Response(
                {"error": f"DGII rechazó: {e}", "estado": EstadoDocumento.RECHAZADO},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except PermanentRejectionError as e:
            try:
                doc.marcar_rechazado(dgii_response={
                    "error": str(e), "contexto": "Reenviar",
                    "status_code": getattr(e, "status_code", None),
                    "dgii_code": getattr(e, "dgii_code", None),
                })
            except ValueError:
                pass
            dispatch_webhooks(doc, "rechazado")
            return Response(
                {"error": f"DGII rechazó: {e}", "estado": EstadoDocumento.RECHAZADO},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except ECFSubmitTimeoutError as e:
            try:
                doc.marcar_pendiente_verificar(dgii_response={"error": str(e)})
                dispatch_webhooks(doc, "pendiente_verificacion")
            except ValueError:
                pass
            return Response(
                {
                    "error": (
                        "Timeout al reenviar: resultado incierto. El documento "
                        f"quedó en '{doc.get_estado_display()}'. Consulte su estado "
                        "antes de reenviar para evitar duplicados."
                    ),
                    "estado": EstadoDocumento.PENDIENTE_VERIFICAR,
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except TemporaryDGIIError as e:
            return Response(
                {"error": f"DGII no disponible (temporal). No se envió: {e}"},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except Exception as e:
            return Response(
                {"error": f"Error al reenviar a DGII: {e}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        mark_submitted(doc.pk, doc.tenant_id, track_id)
        dispatch_webhooks(doc, "reenviado")
        log_action(request, "reenviar_directo", "DocumentoECF", doc.pk,
                   changes={"estado": {"old": "rechazado", "new": "enviado"}, "track_id": {"new": track_id}})
        return Response(DocumentoECFSerializer(doc).data)
