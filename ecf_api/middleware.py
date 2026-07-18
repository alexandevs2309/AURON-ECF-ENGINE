"""
Middleware para aislamiento multi-tenant y auditoría.

TenantMiddleware:
- Extrae tenant_id del UserProfile del usuario autenticado.
- Inyecta request.tenant_id para que los viewsets filtren automáticamente.
- Los super_admin pueden acceder a cualquier tenant via query param ?tenant=X.
- En producción evita queries extra: las vistas usan _resolve_profile() como fallback.

AuditMiddleware:
- Captura IP del cliente y user-agent para el AuditLog.

RequestLoggingMiddleware:
- Genera UUID4 correlation_id por request (o lee X-Correlation-ID header).
- Inyecta correlation_id, tenant_id, user_id al contexto de logging.
- Log request start y completion con duration_ms.
- Adjunta X-Correlation-ID al response header.
"""
import logging
import time
import uuid

logger = logging.getLogger(__name__)


class TenantMiddleware:
    """Inyecta request.tenant_id desde el profile del usuario autenticado.

    Para super_admin: request.tenant_id = None (debe filtrar explícitamente
    o usar query param ?tenant=X).
    Para otros roles: request.tenant_id = profile.tenant_id (filtro automático).
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.tenant_id = None
        request.user_profile = None

        if hasattr(request, "user") and request.user.is_authenticated:
            try:
                from ecf_data.models import UserProfile
                profile = UserProfile.objects.select_related("tenant").get(
                    user=request.user,
                )
                request.user_profile = profile
                request.tenant_id = profile.tenant_id
            except UserProfile.DoesNotExist:
                pass

        response = self.get_response(request)
        return response


class AuditContextMiddleware:
    """Captura IP y user-agent para usar en AuditLog.

    Almacena en request.audit_ip y request.audit_user_agent.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        x_forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR")
        if x_forwarded_for:
            request.audit_ip = x_forwarded_for.split(",")[0].strip()
        else:
            request.audit_ip = request.META.get("REMOTE_ADDR")

        request.audit_user_agent = request.META.get("HTTP_USER_AGENT", "")[:500]

        response = self.get_response(request)
        return response


class RequestLoggingMiddleware:
    """Logs structured request/response info with correlation tracking.

    - Generates or reads correlation_id from X-Correlation-ID header.
    - Injects correlation_id, tenant_id, user_id into logging context.
    - Logs request start at INFO, completion at INFO/WARNING/ERROR by status.
    - Attaches X-Correlation-ID to the response header.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        correlation_id = request.META.get("HTTP_X_CORRELATION_ID") or str(uuid.uuid4())
        request.correlation_id = correlation_id

        extra = {"correlation_id": correlation_id}

        tenant_id = getattr(request, "tenant_id", None)
        if tenant_id is not None:
            extra["tenant_id"] = str(tenant_id)

        user = getattr(request, "user", None)
        if user and user.is_authenticated:
            extra["user_id"] = str(user.pk)

        logger.info(
            "request_start",
            extra={**extra, "method": request.method, "path": request.path},
        )

        start = time.monotonic()
        response = self.get_response(request)
        duration_ms = round((time.monotonic() - start) * 1000, 2)

        status_code = response.status_code
        log_extra = {
            **extra,
            "status_code": status_code,
            "duration_ms": duration_ms,
            "method": request.method,
            "path": request.path,
        }

        if status_code >= 500:
            logger.error("request_completed", extra=log_extra)
        elif status_code >= 400:
            logger.warning("request_completed", extra=log_extra)
        else:
            logger.info("request_completed", extra=log_extra)

        response["X-Correlation-ID"] = correlation_id
        return response


class MetricsMiddleware:
    """Middleware that records request metrics for Prometheus."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from ecf_api.health import record_request
        record_request()

        response = self.get_response(request)

        if response.status_code >= 500:
            from ecf_api.health import record_error
            record_error()

        return response
