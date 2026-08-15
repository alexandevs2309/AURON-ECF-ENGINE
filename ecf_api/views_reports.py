"""
API views para reportes exportables.
"""
from rest_framework import permissions, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response
from drf_spectacular.utils import OpenApiParameter, extend_schema

from ecf_api.permissions import IsEmisor, _resolve_profile


@extend_schema(summary="Exportar documentos (CSV)", tags=["Reportes"])
@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated, IsEmisor])
def export_documents_csv(request):
    profile = _resolve_profile(request)
    if not profile:
        return Response({"error": "No autenticado"}, status=status.HTTP_401_UNAUTHORIZED)

    from ecf_api.reports import generate_documents_csv
    filters = _extract_filters(request)
    return generate_documents_csv(profile.tenant_id, filters)


@extend_schema(summary="Exportar documentos (Excel)", tags=["Reportes"])
@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated, IsEmisor])
def export_documents_xlsx(request):
    profile = _resolve_profile(request)
    if not profile:
        return Response({"error": "No autenticado"}, status=status.HTTP_401_UNAUTHORIZED)

    from ecf_api.reports import generate_documents_xlsx
    filters = _extract_filters(request)
    return generate_documents_xlsx(profile.tenant_id, filters)


@extend_schema(summary="Exportar documentos (PDF)", tags=["Reportes"])
@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated, IsEmisor])
def export_documents_pdf(request):
    profile = _resolve_profile(request)
    if not profile:
        return Response({"error": "No autenticado"}, status=status.HTTP_401_UNAUTHORIZED)

    from ecf_api.reports import generate_documents_pdf
    filters = _extract_filters(request)
    return generate_documents_pdf(profile.tenant_id, filters)


@extend_schema(summary="Exportar certificados (CSV)", tags=["Reportes"])
@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated, IsEmisor])
def export_certificates_csv(request):
    profile = _resolve_profile(request)
    if not profile:
        return Response({"error": "No autenticado"}, status=status.HTTP_401_UNAUTHORIZED)

    from ecf_api.reports import generate_certificates_csv
    return generate_certificates_csv(profile.tenant_id)


@extend_schema(summary="Exportar reporte de errores (CSV)", tags=["Reportes"])
@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated, IsEmisor])
def export_errors_csv(request):
    profile = _resolve_profile(request)
    if not profile:
        return Response({"error": "No autenticado"}, status=status.HTTP_401_UNAUTHORIZED)

    from ecf_api.reports import generate_error_report_csv
    filters = _extract_filters(request)
    return generate_error_report_csv(profile.tenant_id, filters)


@extend_schema(summary="Exportar reporte fiscal 606 (compras)", tags=["Reportes"],
    parameters=[
        OpenApiParameter("periodo", str, description="Período a reportar, formato AAAAMM (ej. 202601)."),
        OpenApiParameter("incluir_autogenerados", str,
                         description="Incluir e-CF tipo 41 autogenerados ('1' por defecto, '0' para excluir)."),
    ])
@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated, IsEmisor])
def export_reporte_606(request):
    """Exporta el TXT del Formato 606 (Compras de Bienes y Servicios) DGII."""
    profile = _resolve_profile(request)
    if not profile:
        return Response({"error": "No autenticado"}, status=status.HTTP_401_UNAUTHORIZED)

    from ecf_api.reportes_fiscales import PeriodoInvalido, generar_reporte_606
    from ecf_data.models import Tenant

    periodo = request.query_params.get("periodo", "")
    incluir = request.query_params.get("incluir_autogenerados", "1") not in ("0", "false", "False")
    try:
        tenant = Tenant.objects.get(pk=profile.tenant_id)
    except Tenant.DoesNotExist:
        return Response({"error": "Tenant no encontrado"}, status=status.HTTP_404_NOT_FOUND)
    try:
        return generar_reporte_606(tenant, periodo, incluir_autogenerados=incluir)
    except PeriodoInvalido as e:
        return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)


@extend_schema(summary="Estadísticas de reportes", tags=["Reportes"])
@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated, IsEmisor])
def report_stats(request):
    """Returns summary stats for the reports dashboard."""
    from django.db.models import Count
    from datetime import timedelta
    from django.utils import timezone
    from ecf_data.models import DocumentoECF

    profile = _resolve_profile(request)
    if not profile:
        return Response({})

    qs = DocumentoECF.objects.filter(tenant_id=profile.tenant_id)
    now = timezone.now()
    thirty_days = now - timedelta(days=30)

    return Response({
        "total": qs.count(),
        "ultimos_30_dias": qs.filter(creado_en__gte=thirty_days).count(),
        "por_estado": dict(
            qs.values_list("estado")
            .annotate(count=Count("id"))
            .values_list("estado", "count")
        ),
    })


def _extract_filters(request):
    return {
        "estado": request.query_params.get("estado"),
        "encf": request.query_params.get("encf"),
        "track_id": request.query_params.get("track_id"),
        "fecha_desde": request.query_params.get("fecha_desde"),
        "fecha_hasta": request.query_params.get("fecha_hasta"),
        "tipo_documento": request.query_params.get("tipo_documento"),
    }
