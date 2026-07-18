from django.db.models import Avg, Count, F, ExpressionWrapper, DurationField
from django.db.models.functions import TruncDate
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from datetime import timedelta

from ecf_data.models import CertificadoDigital, DocumentoECF, EstadoDocumento


def _resolve_profile(request):
    if hasattr(request, "user_profile") and request.user_profile is not None:
        return request.user_profile
    try:
        from ecf_data.models import UserProfile
        return UserProfile.objects.select_related("tenant").get(user=request.user)
    except Exception:
        return None


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def certificados_ui_data(request):
    from ecf_signing.certificate_loader import get_cert_info

    profile = _resolve_profile(request)
    if not profile:
        return Response([])

    certs = CertificadoDigital.objects.filter(tenant_id=profile.tenant_id)
    result = []
    for cert in certs:
        data = {
            "id": cert.pk,
            "emisor_cn": cert.emisor_cn,
            "numero_serie": cert.numero_serie,
            "fecha_activacion": cert.fecha_activacion.isoformat() if cert.fecha_activacion else None,
            "fecha_vencimiento": cert.fecha_vencimiento.isoformat() if cert.fecha_vencimiento else None,
            "estado": cert.estado,
            "created_at": cert.created_at.isoformat(),
        }
        try:
            from ecf_data.models import decrypt_bytes
            p12_bytes = decrypt_bytes(cert.certificado_cifrado)
            password = cert.get_password()
            info = get_cert_info(p12_bytes, password)
            data.update({
                "thumbprint": info["thumbprint"],
                "subject_cn": info["subject_cn"],
                "issuer_cn": info["issuer_cn"],
                "serial_number": info["serial_number"],
                "is_expired": info["is_expired"],
            })
        except Exception:
            data["thumbprint"] = None
        result.append(data)
    return Response(result)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def dashboard_stats(request):
    profile = _resolve_profile(request)
    if not profile:
        return Response({})

    qs = DocumentoECF.objects.filter(tenant_id=profile.tenant_id)
    now = timezone.now()
    thirty_days_ago = now - timedelta(days=30)

    estado_counts = dict(
        qs.values_list("estado")
        .annotate(count=Count("id"))
        .values_list("estado", "count")
    )

    recent_errors = list(
        qs.filter(estado=EstadoDocumento.RECHAZADO, rechazado_en__gte=thirty_days_ago)
        .order_by("-rechazado_en")[:10]
        .values("id", "encf", "track_id", "rechazado_en", "dgii_response")
    )

    avg_time = None
    accepted = qs.filter(aceptado_en__isnull=False, enviado_en__isnull=False)
    if accepted.exists():
        avg = accepted.annotate(
            processing_time=ExpressionWrapper(
                F("aceptado_en") - F("enviado_en"), output_field=DurationField()
            )
        ).aggregate(avg_time=Avg("processing_time"))
        if avg["avg_time"]:
            avg_time = avg["avg_time"].total_seconds()

    return Response({
        "total": qs.count(),
        "por_estado": estado_counts,
        "ultimos_30_dias": qs.filter(creado_en__gte=thirty_days_ago).count(),
        "errores_recientes": recent_errors,
        "tiempo_promedio_segundos": avg_time,
    })


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def historial_completo(request):
    profile = _resolve_profile(request)
    if not profile:
        return Response([])

    qs = DocumentoECF.objects.filter(tenant_id=profile.tenant_id).select_related("tenant")

    estado = request.query_params.get("estado")
    if estado:
        qs = qs.filter(estado=estado)

    encf = request.query_params.get("encf")
    if encf:
        qs = qs.filter(encf__icontains=encf)

    track_id = request.query_params.get("track_id")
    if track_id:
        qs = qs.filter(track_id__icontains=track_id)

    rnc = request.query_params.get("rnc")
    if rnc:
        qs = qs.filter(tenant__rnc__icontains=rnc)

    fecha_desde = request.query_params.get("fecha_desde")
    if fecha_desde:
        qs = qs.filter(fecha_emision__gte=fecha_desde)

    fecha_hasta = request.query_params.get("fecha_hasta")
    if fecha_hasta:
        qs = qs.filter(fecha_emision__lte=fecha_hasta)

    from rest_framework.pagination import PageNumberPagination
    paginator = PageNumberPagination()
    paginator.page_size = int(request.query_params.get("page_size", 50))
    page = paginator.paginate_queryset(qs, request)

    result = []
    for doc in page:
        result.append({
            "id": doc.pk,
            "encf": doc.encf,
            "tipo_documento": doc.tipo_documento,
            "estado": doc.estado,
            "track_id": doc.track_id,
            "fecha_emision": doc.fecha_emision.isoformat(),
            "creado_en": doc.creado_en.isoformat(),
            "firmado_en": doc.firmado_en.isoformat() if doc.firmado_en else None,
            "enviado_en": doc.enviado_en.isoformat() if doc.enviado_en else None,
            "aceptado_en": doc.aceptado_en.isoformat() if doc.aceptado_en else None,
            "rechazado_en": doc.rechazado_en.isoformat() if doc.rechazado_en else None,
            "observado_en": doc.observado_en.isoformat() if getattr(doc, "observado_en", None) else None,
            "anulado_en": doc.anulado_en.isoformat() if getattr(doc, "anulado_en", None) else None,
            "tenant_rnc": doc.tenant.rnc,
        })

    return paginator.get_paginated_response(result)
