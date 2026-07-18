from rest_framework import permissions, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response
from drf_spectacular.utils import extend_schema

from ecf_data.models import Alert
from ecf_api.permissions import IsEmisor
from ecf_api.audit import log_action


@extend_schema(summary="Listar alertas activas", tags=["Alertas"])
@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated, IsEmisor])
def alertas_activas(request):
    from ecf_api.permissions import _resolve_profile
    profile = _resolve_profile(request)
    if not profile:
        return Response([])

    alerts = Alert.objects.filter(
        tenant_id=profile.tenant_id,
        acknowledged=False,
    ).order_by("-created_at")[:50]

    result = []
    for a in alerts:
        result.append({
            "id": a.pk,
            "alert_type": a.alert_type,
            "severity": a.severity,
            "title": a.title,
            "message": a.message,
            "resource_type": a.resource_type,
            "resource_id": a.resource_id,
            "created_at": a.created_at.isoformat(),
        })
    return Response(result)


@extend_schema(summary="Confirmar alerta", tags=["Alertas"])
@api_view(["POST"])
@permission_classes([permissions.IsAuthenticated, IsEmisor])
def acknowledge_alert_view(request, pk):
    from ecf_api.alerts import acknowledge_alert
    if acknowledge_alert(pk):
        log_action(request, "acknowledge", "Alert", pk)
        return Response({"status": "acknowledged"})
    return Response({"error": "Alerta no encontrada"}, status=status.HTTP_404_NOT_FOUND)


@extend_schema(summary="Ejecutar chequeo de alertas", tags=["Alertas"])
@api_view(["POST"])
@permission_classes([permissions.IsAuthenticated])
def run_alert_checks(request):
    """Triggers all alert checks. Call periodically via cron."""
    from ecf_api.alerts import check_certificate_expiry, check_repetitive_errors
    check_certificate_expiry()
    check_repetitive_errors()
    return Response({"status": "checks_completed"})
