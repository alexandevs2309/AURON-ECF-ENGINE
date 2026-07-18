"""
Permisos para la API REST de e-CF.

Permisos de tenant:
- TenantObjectPermission: Verifica que el objeto pertenece al tenant del usuario.
- TenantViewPermission: Verifica acceso al tenant (list/create).

Permisos por rol:
- IsSuperAdmin: Solo super_admin
- IsTenantAdmin: tenant_admin o super_admin
- IsEmisor: emisor, tenant_admin, o super_admin
- IsLector: Todos los usuarios autenticados

Todos los permisos resuelven el profile del usuario de forma independiente
del middleware: primero intentan usar request.user_profile (populado por
TenantMiddleware en producción), y si no está, hacen la consulta a la DB.
"""
import logging

from rest_framework import permissions

from ecf_data.models import RolChoices, UserProfile

logger = logging.getLogger(__name__)


def _resolve_profile(request):
    """Resuelve el UserProfile del request.

    Prioridad:
    1. request.user_profile (ya lo puso el middleware o un test)
    2. Query directa a la DB (fallback para tests y edge cases)
    """
    if hasattr(request, "user_profile") and request.user_profile is not None:
        return request.user_profile

    if not hasattr(request, "user") or not request.user.is_authenticated:
        return None

    try:
        profile = UserProfile.objects.select_related("tenant").get(user=request.user)
        # Cache for subsequent permission checks in the same request
        request.user_profile = profile
        request.tenant_id = profile.tenant_id
        return profile
    except UserProfile.DoesNotExist:
        return None


class TenantObjectPermission(permissions.BasePermission):
    """Verifica que el objeto pertenece al tenant del usuario autenticado.

    Para super_admin: permite acceso a cualquier tenant.
    """

    def has_object_permission(self, request, view, obj):
        profile = _resolve_profile(request)
        if profile is None:
            return False

        if profile.is_super_admin:
            return True

        obj_tenant_id = getattr(obj, "tenant_id", None)
        if obj_tenant_id is None:
            return True

        return obj_tenant_id == profile.tenant_id


class TenantViewPermission(permissions.BasePermission):
    """Para ViewSets: verifica que el usuario tiene profile y puede acceder."""

    def has_permission(self, request, view):
        profile = _resolve_profile(request)
        return profile is not None


class IsSuperAdmin(permissions.BasePermission):
    """Solo super_admin."""

    def has_permission(self, request, view):
        profile = _resolve_profile(request)
        return profile is not None and profile.is_super_admin


class IsTenantAdmin(permissions.BasePermission):
    """tenant_admin o super_admin."""

    def has_permission(self, request, view):
        profile = _resolve_profile(request)
        if profile is None:
            return False
        return profile.is_super_admin or profile.is_tenant_admin


class IsEmisor(permissions.BasePermission):
    """emisor, tenant_admin, o super_admin."""

    def has_permission(self, request, view):
        profile = _resolve_profile(request)
        if profile is None:
            return False
        return profile.is_emisor


class IsLector(permissions.BasePermission):
    """Todos los usuarios autenticados con profile."""

    def has_permission(self, request, view):
        profile = _resolve_profile(request)
        return profile is not None


class IsSuperAdminOrTenantAdmin(permissions.BasePermission):
    """Para operaciones de escritura en configuración (certificados, secuencias)."""

    def has_permission(self, request, view):
        if request.method in permissions.SAFE_METHODS:
            profile = _resolve_profile(request)
            return profile is not None
        profile = _resolve_profile(request)
        if profile is None:
            return False
        return profile.is_super_admin or profile.is_tenant_admin
