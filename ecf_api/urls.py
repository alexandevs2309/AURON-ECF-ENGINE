"""
URL routing para la API REST de e-CF.

/api/auth/              — JWT login/refresh/me
/api/tenants/           — CRUD tenants
/api/certificados/      — Upload/manage certificados .p12
/api/secuencias/        — CRUD secuencias NCF + reservar
/api/documentos/        — CRUD documentos + firmar/enviar/consultar
/api/build/{tipo}/      — Construir XML desde JSON
"""
from django.urls import include, path
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from . import views

router = DefaultRouter()
router.register(r"tenants", views.TenantViewSet)
router.register(r"certificados", views.CertificadoDigitalViewSet, basename="certificadodigital")
router.register(r"secuencias", views.SecuenciaNCFViewSet)
router.register(r"documentos", views.DocumentoECFViewSet, basename="documentoecf")

urlpatterns = [
    # JWT Auth
    path("auth/login/", TokenObtainPairView.as_view(), name="token_obtain_pair"),
    path("auth/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
    path("auth/me/", views.CurrentUserView.as_view(), name="current_user"),

    # Build XML
    path("build/<int:tipo>/", views.BuildXMLView.as_view(), name="build_xml"),

    # Router (CRUD + actions)
    path("", include(router.urls)),
]
