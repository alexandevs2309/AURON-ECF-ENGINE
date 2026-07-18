"""
Funciones de auditoría para registrar acciones en AuditLog.

Uso:
    from ecf_api.audit import log_action
    log_action(request, "create", "DocumentoECF", doc.pk, changes={"encf": {"new": doc.encf}})
"""
import logging

from ecf_data.models import AuditLog

logger = logging.getLogger(__name__)


def log_action(
    request,
    action: str,
    resource_type: str,
    resource_id=None,
    changes: dict | None = None,
    tenant=None,
):
    """Registra una acción de auditoría.

    Args:
        request: HttpRequest con user, tenant_id, audit_ip, audit_user_agent.
        action: Acción realizada (create, update, delete, sign, send, etc.).
        resource_type: Tipo de recurso (DocumentoECF, CertificadoDigital, etc.).
        resource_id: ID del recurso (opcional).
        changes: Dict con cambios realizados (opcional).
        tenant: Override de tenant (opcional, se infiere del request).
    """
    user = getattr(request, "user", None)
    if user and not user.is_authenticated:
        user = None

    ip = getattr(request, "audit_ip", None)
    user_agent = getattr(request, "audit_user_agent", "")

    # Inferir tenant del request si no se provee
    if tenant is None:
        tenant_id = getattr(request, "tenant_id", None)
        if tenant_id:
            from ecf_data.models import Tenant
            try:
                tenant = Tenant.objects.get(pk=tenant_id)
            except Tenant.DoesNotExist:
                pass

    try:
        AuditLog.objects.create(
            user=user,
            tenant=tenant,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            changes=changes,
            ip_address=ip,
            user_agent=user_agent,
        )
    except Exception:
        # Nunca dejar que un error de audit interrumpa la operación principal
        logger.exception("Error al crear AuditLog")
