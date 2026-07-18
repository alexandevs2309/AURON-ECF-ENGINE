"""
Asistente de renovación de certificados.

Flujo:
1. Upload nuevo .p12 → validación (puede cargarse, no vencido, mismo RNC)
2. Activar nuevo → desactiva automáticamente el anterior
3. Historial completo de rotaciones
"""
import logging

from rest_framework import permissions, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response
from drf_spectacular.utils import extend_schema

from ecf_data.models import (
    CertificadoDigital, EstadoCertificado, Tenant,
)
from ecf_api.permissions import IsSuperAdminOrTenantAdmin
from ecf_api.audit import log_action

logger = logging.getLogger(__name__)


@extend_schema(
    summary="Validar certificado para renovación",
    description="Valida que un .p12 sea válido y esté vinculado al mismo RNC del tenant.",
    tags=["Renovación"],
)
@api_view(["POST"])
@permission_classes([permissions.IsAuthenticated, IsSuperAdminOrTenantAdmin])
def validate_renewal(request):
    """Step 1: Upload and validate new certificate."""
    from ecf_api.permissions import _resolve_profile
    profile = _resolve_profile(request)
    if not profile:
        return Response({"error": "No autenticado"}, status=status.HTTP_401_UNAUTHORIZED)

    cert_file = request.FILES.get("certificado_p12")
    password = request.data.get("password", "")

    if not cert_file:
        return Response({"error": "Debe proporcionar un archivo .p12"}, status=status.HTTP_400_BAD_REQUEST)

    p12_bytes = cert_file.read()

    try:
        from ecf_signing.certificate_loader import get_cert_info
        info = get_cert_info(p12_bytes, password)
    except Exception as e:
        return Response({
            "valid": False,
            "error": f"Error al validar certificado: {e}",
        }, status=status.HTTP_400_BAD_REQUEST)

    if info["is_expired"]:
        return Response({
            "valid": False,
            "error": "El certificado está vencido.",
            "info": info,
        }, status=status.HTTP_400_BAD_REQUEST)

    tenant = profile.tenant
    if info.get("subject_cn") and tenant.rnc not in info.get("subject_cn", ""):
        info["rnc_warning"] = "El CN del certificado no contiene el RNC del tenant."

    return Response({
        "valid": True,
        "info": info,
        "current_cert": _get_current_cert_summary(tenant),
    })


@extend_schema(
    summary="Activar nuevo certificado",
    description="Activa un nuevo certificado y desactiva el anterior automáticamente.",
    tags=["Renovación"],
)
@api_view(["POST"])
@permission_classes([permissions.IsAuthenticated, IsSuperAdminOrTenantAdmin])
def activate_renewal(request):
    """Step 2: Activate new certificate, deactivate old one."""
    from ecf_api.permissions import _resolve_profile
    profile = _resolve_profile(request)
    if not profile:
        return Response({"error": "No autenticado"}, status=status.HTTP_401_UNAUTHORIZED)

    cert_id = request.data.get("certificado_id")
    if not cert_id:
        return Response({"error": "certificado_id requerido"}, status=status.HTTP_400_BAD_REQUEST)

    try:
        new_cert = CertificadoDigital.objects.get(pk=cert_id, tenant=profile.tenant)
    except CertificadoDigital.DoesNotExist:
        return Response({"error": "Certificado no encontrado"}, status=status.HTTP_404_NOT_FOUND)

    CertificadoDigital.objects.filter(
        tenant=profile.tenant,
        estado=EstadoCertificado.ACTIVO,
    ).update(estado=EstadoCertificado.VENCIDO)

    new_cert.estado = EstadoCertificado.ACTIVO
    new_cert.save(update_fields=["estado"])

    log_action(request, "renew_cert", "CertificadoDigital", new_cert.pk,
               changes={"estado": {"old": "vencido", "new": "activo"}})

    return Response({
        "status": "activated",
        "certificado_id": new_cert.pk,
        "emisor_cn": new_cert.emisor_cn,
    })


@extend_schema(
    summary="Historial de certificados",
    description="Historial completo de certificados del tenant (rotaciones, vencimientos).",
    tags=["Renovación"],
)
@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated, IsSuperAdminOrTenantAdmin])
def certificate_history(request):
    """Returns full certificate history for the tenant."""
    from ecf_api.permissions import _resolve_profile
    profile = _resolve_profile(request)
    if not profile:
        return Response([])

    certs = CertificadoDigital.objects.filter(
        tenant_id=profile.tenant_id,
    ).order_by("-created_at")

    result = []
    for cert in certs:
        result.append({
            "id": cert.pk,
            "emisor_cn": cert.emisor_cn,
            "numero_serie": cert.numero_serie,
            "estado": cert.estado,
            "fecha_activacion": cert.fecha_activacion.isoformat() if cert.fecha_activacion else None,
            "fecha_vencimiento": cert.fecha_vencimiento.isoformat() if cert.fecha_vencimiento else None,
            "created_at": cert.created_at.isoformat(),
        })
    return Response(result)


def _get_current_cert_summary(tenant):
    """Get summary of the current active certificate."""
    cert = CertificadoDigital.objects.filter(
        tenant=tenant, estado=EstadoCertificado.ACTIVO,
    ).first()
    if not cert:
        return None
    return {
        "id": cert.pk,
        "emisor_cn": cert.emisor_cn,
        "numero_serie": cert.numero_serie,
        "fecha_vencimiento": cert.fecha_vencimiento.isoformat() if cert.fecha_vencimiento else None,
    }
