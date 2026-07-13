"""
Permisos y mixin de aislamiento de tenant para la API de e-CF.

Cada ViewSet debe usar TenantQuerySetMixin para filtrar automáticamente
por el tenant del usuario autenticado. Las permission_classes definen
quién puede ejecutar acciones de escritura críticas.
"""
from rest_framework import permissions

from ecf_data.models import UserProfile


def _get_profile(user):
    """Devuelve el UserProfile del usuario, o None si no tiene perfil."""
    return getattr(user, "ecf_profile", None)


def _get_tenant_id(user):
    """Devuelve el tenant_id del usuario, o None si no tiene perfil."""
    profile = _get_profile(user)
    return profile.tenant_id if profile else None


# ── Permission classes ────────────────────────────────────────────────


class IsAuthenticated(permissions.BasePermission):
    """Base: usuario autenticado con perfil (UserProfile existente)."""

    def has_permission(self, request, view):
        return (
            request.user
            and request.user.is_authenticated
            and _get_profile(request.user) is not None
        )


class IsAdmin(permissions.BasePermission):
    """Rol admin o superuser. Para acciones de administración:
    gestionar certificados, secuencias NCF, aceptar/rechazar documentos,
    CRUD de tenants."""

    def has_permission(self, request, view):
        user = request.user
        if not (user and user.is_authenticated):
            return False
        if user.is_superuser:
            return True
        profile = _get_profile(user)
        return profile is not None and profile.rol == UserProfile.Rol.ADMIN


class IsAdminOrOperadorFiscal(permissions.BasePermission):
    """Rol admin u operador_fiscal. Para crear, firmar y enviar documentos."""

    def has_permission(self, request, view):
        user = request.user
        if not (user and user.is_authenticated):
            return False
        if user.is_superuser:
            return True
        profile = _get_profile(user)
        return profile is not None and profile.rol in (
            UserProfile.Rol.ADMIN,
            UserProfile.Rol.OPERADOR_FISCAL,
        )


class IsConsultaOrAbove(permissions.BasePermission):
    """Cualquier rol (consulta, operador_fiscal, admin). Para lectura."""

    def has_permission(self, request, view):
        user = request.user
        if not (user and user.is_authenticated):
            return False
        return _get_profile(user) is not None


# ── Tenant isolation mixin ────────────────────────────────────────────


class TenantQuerySetMixin:
    """Mixin para ViewSets que filtra el queryset por tenant del usuario.

    superusers (is_superuser=True) pueden VER datos de TODOS los tenants
    en operaciones de lectura (list/retrieve). Las acciones de escritura
    SIEMPRE requieren tenant match (ver TenantAccessMixin).

    Uso: heredar de este mixin en TODOS los ViewSets que manejen datos
    por tenant.

    Para ViewSets que necesitan customizar get_queryset, usar
    _apply_tenant_filter(qs) al final del método.
    """

    def _apply_tenant_filter(self, qs):
        """Aplica filtro de tenant al queryset dado."""
        user = self.request.user
        if not user or not user.is_authenticated:
            return qs.none()
        if user.is_superuser:
            return qs
        tenant_id = _get_tenant_id(user)
        if tenant_id is None:
            return qs.none()
        return qs.filter(tenant_id=tenant_id)

    def get_queryset(self):
        qs = super().get_queryset()
        return self._apply_tenant_filter(qs)


class TenantAccessMixin:
    """Mixin que valida que un objeto específico pertenece al tenant del usuario.

    Se aplica a get_object() para evitar IDOR (Insecure Direct Object Reference).
    Un usuario del Tenant A no puede acceder al objeto ID=5 del Tenant B,
    ni por listado ni por acceso directo a su ID.

    superusers pueden acceder a cualquier objeto en lectura.
    En escritura, SIEMPRE se requiere tenant match sin excepción.
    """

    def get_object(self):
        obj = super().get_object()
        user = self.request.user
        if not user or not user.is_authenticated:
            from django.http import Http404
            raise Http404
        # Escritura: SIEMPRE requiere tenant match (sin bypass para superuser)
        if self.request.method not in permissions.SAFE_METHODS:
            if _get_tenant_id(user) != obj.tenant_id:
                from django.http import Http404
                raise Http404
        else:
            # Lectura: superuser bypass, resto filtra por tenant
            if not user.is_superuser:
                if _get_tenant_id(user) != obj.tenant_id:
                    from django.http import Http404
                    raise Http404
        return obj
