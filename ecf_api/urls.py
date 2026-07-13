"""
URL routing para la API REST de e-CF.

/api/auth/              — JWT login/refresh/me
/api/tenants/           — CRUD tenants
/api/certificados/      — Upload/manage certificados .p12
/api/secuencias/        — CRUD secuencias NCF + reservar
/api/documentos/        — CRUD documentos + firmar/enviar/rfce/batch
/api/recibir/           — Recibir e-CF de otros contribuyentes
/api/build/{tipo}/      — Construir XML desde JSON
/api/catalogos/         — Catálogos DGII
/api/export/{id}/       — Descargar XML de un documento
/api/export/historial/{tenant_id}/ — Historial de docs como JSON
/api/webhooks/          — CRUD suscripciones a webhooks
"""
from django.urls import include, path
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from . import views

router = DefaultRouter()
router.register(r"tenants", views.TenantViewSet)
router.register(r"certificados", views.CertificadoDigitalViewSet, basename="certificadodigital")
router.register(r"secuencias", views.SecuenciaNCFViewSet, basename="secuenciancf")
router.register(r"documentos", views.DocumentoECFViewSet, basename="documentoecf")
router.register(r"webhooks", views.WebhookViewSet, basename="webhook")

urlpatterns = [
    # JWT Auth
    path("auth/login/", TokenObtainPairView.as_view(), name="token_obtain_pair"),
    path("auth/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
    path("auth/me/", views.CurrentUserView.as_view(), name="current_user"),

    # Build XML
    path("build/<int:tipo>/", views.BuildXMLView.as_view(), name="build_xml"),

    # Receptor
    path("recibir/", views.RecibirECFView.as_view(), name="recibir_ecf"),

    # Catalogos
    path("catalogos/", views.CatalogoView.as_view(), name="catalogos_list"),
    path("catalogos/<str:nombre>/", views.CatalogoView.as_view(), name="catalogo_detail"),

    # Export
    path("export/<int:pk>/", views.ExportDocumentoView.as_view(), name="export_documento"),
    path("export/historial/<int:tenant_id>/", views.ExportHistorialView.as_view(), name="export_historial"),

    # Router (CRUD + actions)
    path("", include(router.urls)),
]
