"""
URL routing para la API REST de e-CF.

/api/schema/             — OpenAPI 3.0 schema (drf-spectacular)
/api/docs/               — Swagger UI
/api/redoc/              — ReDoc
/api/auth/              — JWT login/refresh/me
/api/tenants/           — CRUD tenants
/api/certificados/      — Upload/manage certificados .p12
/api/secuencias/        — CRUD secuencias NCF + reservar
/api/documentos/        — CRUD documentos + firmar/enviar/rfce/batch
/api/recibir/           — Recibir e-CF de otros contribuyentes
/api/recibir/{id}/acuse/ — Generar/firmar/enviar Acuse de Recibo (ARECF)
/api/build/{tipo}/      — Construir XML desde JSON
/api/anulaciones/       — Anular rangos de e-NCF no usados (ANECF)
/api/catalogos/         — Catálogos DGII
/api/export/{id}/       — Descargar XML de un documento
/api/export/historial/{tenant_id}/ — Historial de docs como JSON
/api/webhooks/          — CRUD suscripciones a webhooks
"""
from django.urls import include, path
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularRedocView,
    SpectacularSwaggerView,
)
from rest_framework.routers import DefaultRouter

from . import views
from . import reenvio
from . import api_ui
from . import views_alerts, views_renewal
from . import views_reports
from . import health

router = DefaultRouter()
router.register(r"tenants", views.TenantViewSet, basename="tenant")
router.register(r"certificados", views.CertificadoDigitalViewSet, basename="certificadodigital")
router.register(r"secuencias", views.SecuenciaNCFViewSet, basename="secuenciancf")
router.register(r"documentos", views.DocumentoECFViewSet, basename="documentoecf")
router.register(r"webhooks", views.WebhookViewSet, basename="webhook")

urlpatterns = [
    # OpenAPI schema
    path("schema/", SpectacularAPIView.as_view(), name="schema"),
    path("docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    path("redoc/", SpectacularRedocView.as_view(url_name="schema"), name="redoc"),

    # JWT Auth
    path("auth/login/", views.LoginView.as_view(), name="token_obtain_pair"),
    path("auth/refresh/", views.TokenRefreshViewSchema.as_view(), name="token_refresh"),
    path("auth/me/", views.CurrentUserView.as_view(), name="current_user"),

    # Build XML
    path("build/<int:tipo>/", views.BuildXMLView.as_view(), name="build_xml"),

    # Anulación de rangos de e-NCF no usados (ANECF)
    path("anulaciones/", views.AnularSecuenciasView.as_view(), name="anular_secuencias"),

    # Receptor
    path("recibir/", views.RecibirECFView.as_view(), name="recibir_ecf"),
    path("recibir/<int:pk>/acuse/", views.EnviarAcuseView.as_view(), name="enviar_acuse"),
    path("recibir/<int:pk>/aprobacion/", views.EnviarAprobacionView.as_view(), name="enviar_aprobacion"),

    # Catalogos
    path("catalogos/", views.CatalogoListView.as_view(), name="catalogos_list"),
    path("catalogos/<str:nombre>/", views.CatalogoRetrieveView.as_view(), name="catalogo_detail"),

    # Export
    path("export/<int:pk>/", views.ExportDocumentoView.as_view(), name="export_documento"),
    path("export/<int:pk>/representacion/", views.RepresentacionImpresaView.as_view(), name="export_representacion"),
    path("export/historial/<int:tenant_id>/", views.ExportHistorialView.as_view(), name="export_historial"),

    # Reenvío inteligente
    path("documentos/<int:pk>/reenviar/", reenvio.ReenviarDocumentoView.as_view(), name="reenviar_documento"),
    path("documentos/<int:pk>/reenviar-directo/", reenvio.ReenviarDirectoView.as_view(), name="reenviar_directo"),

    # Estado de tareas batch
    path("documentos/batch-enviar/<str:task_id>/", views.BatchStatusView.as_view(), name="batch_status"),

    # Alertas
    path("alertas/", views_alerts.alertas_activas, name="alertas_activas"),
    path("alertas/<int:pk>/acknowledge/", views_alerts.acknowledge_alert_view, name="acknowledge_alert"),
    path("alertas/check/", views_alerts.run_alert_checks, name="run_alert_checks"),

    # Renovación
    path("renovacion/validate/", views_renewal.validate_renewal, name="validate_renewal"),
    path("renovacion/activate/", views_renewal.activate_renewal, name="activate_renewal"),
    path("renovacion/history/", views_renewal.certificate_history, name="certificate_history"),

    # UI API endpoints
    path("ui/certificados/", api_ui.certificados_ui_data, name="api_ui_certificados"),
    path("ui/dashboard/", api_ui.dashboard_stats, name="api_ui_dashboard"),
    path("ui/historial/", api_ui.historial_completo, name="api_ui_historial"),

    # Reportes (F2.9)
    path("reportes/documentos/csv/", views_reports.export_documents_csv, name="report_documents_csv"),
    path("reportes/documentos/xlsx/", views_reports.export_documents_xlsx, name="report_documents_xlsx"),
    path("reportes/documentos/pdf/", views_reports.export_documents_pdf, name="report_documents_pdf"),
    path("reportes/certificados/csv/", views_reports.export_certificates_csv, name="report_certificates_csv"),
    path("reportes/errores/csv/", views_reports.export_errors_csv, name="report_errors_csv"),
    path("reportes/fiscales/606/", views_reports.export_reporte_606, name="report_606"),
    path("reportes/stats/", views_reports.report_stats, name="report_stats"),

    # Health & Metrics (F2.10)
    path("health/", health.health_check, name="health_check"),
    path("health/ready/", health.readiness_check, name="readiness_check"),
    path("health/live/", health.liveness_check, name="liveness_check"),
    path("metrics/", health.metrics_prometheus, name="metrics_prometheus"),

    # Router (CRUD + actions)
    path("", include(router.urls)),
]
