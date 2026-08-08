"""
Servicio de alertas del motor e-CF.

Crea alertas automáticamente cuando se detectan condiciones anómalas.
Las alertas se revisan periódicamente (vía management command o cron).
"""
import logging
from datetime import timedelta

from django.db.models import Count
from django.utils import timezone
from ecf_data.models import (
    Alert, AlertType, AlertSeverity,
    CertificadoDigital, DocumentoECF, EstadoDocumento, EstadoCertificado,
)

logger = logging.getLogger(__name__)

# Plazo DGII para reenviar e-CF emitidos en contingencia por falta de
# conectividad (Art. 40, Decreto 587-24): 72 horas.
PLAZO_CONTINGENCIA_HORAS = 72


def check_contingencia_vencida(tenant=None):
    """Alerta e-CF en contingencia sin enviar dentro del plazo de 72 horas."""
    qs = DocumentoECF.objects.filter(estado=EstadoDocumento.EN_CONTINGENCIA)
    if tenant:
        qs = qs.filter(tenant=tenant)

    now = timezone.now()
    limite = now - timedelta(hours=PLAZO_CONTINGENCIA_HORAS)

    for doc in qs.filter(contingencia_en__lt=limite):
        horas = (now - doc.contingencia_en).total_seconds() / 3600
        _create_if_new(
            tenant=doc.tenant,
            alert_type=AlertType.CONTINGENCIA_VENCIDA,
            severity=AlertSeverity.CRITICAL,
            title=f"e-CF en contingencia vence plazo: {doc.encf}",
            message=(
                f"El e-CF {doc.encf} lleva {horas:.0f} horas en contingencia. "
                "DGII exige reenviarlo en un máximo de 72 horas desde el "
                "restablecimiento de la conexión."
            ),
            resource_type="DocumentoECF",
            resource_id=doc.pk,
        )


def check_certificate_expiry(tenant=None):
    """Check for certificates expiring within 30 days."""
    qs = CertificadoDigital.objects.filter(estado=EstadoCertificado.ACTIVO)
    if tenant:
        qs = qs.filter(tenant=tenant)

    now = timezone.now()
    warning_date = now + timedelta(days=30)

    for cert in qs:
        if cert.fecha_vencimiento <= now:
            _create_if_new(
                tenant=cert.tenant,
                alert_type=AlertType.CERT_EXPIRED,
                severity=AlertSeverity.CRITICAL,
                title=f"Certificado vencido: {cert.emisor_cn}",
                message=f"El certificado {cert.emisor_cn} (serie: {cert.numero_serie}) venció el {cert.fecha_vencimiento.strftime('%d-%m-%Y')}.",
                resource_type="CertificadoDigital",
                resource_id=cert.pk,
            )
        elif cert.fecha_vencimiento <= warning_date:
            days_left = (cert.fecha_vencimiento - now).days
            _create_if_new(
                tenant=cert.tenant,
                alert_type=AlertType.CERT_EXPIRING,
                severity=AlertSeverity.WARNING,
                title=f"Certificado por vencer: {cert.emisor_cn}",
                message=f"El certificado {cert.emisor_cn} vence en {days_left} días ({cert.fecha_vencimiento.strftime('%d-%m-%Y')}).",
                resource_type="CertificadoDigital",
                resource_id=cert.pk,
            )

    CertificadoDigital.objects.filter(
        estado=EstadoCertificado.ACTIVO,
        fecha_vencimiento__lt=now,
    ).update(estado=EstadoCertificado.VENCIDO)


def check_repetitive_errors(tenant=None, threshold=3):
    """Check for repetitive errors (same eNCF rejected multiple times)."""
    qs = DocumentoECF.objects.filter(estado=EstadoDocumento.RECHAZADO)
    if tenant:
        qs = qs.filter(tenant=tenant)

    repetitive = (
        qs.values("tenant", "encf")
        .annotate(rejection_count=Count("id"))
        .filter(rejection_count__gte=threshold)
    )

    for item in repetitive:
        _create_if_new(
            tenant_id=item["tenant"],
            alert_type=AlertType.REPETITIVE_ERRORS,
            severity=AlertSeverity.WARNING,
            title=f"Errores repetitivos: {item['encf']}",
            message=f"El e-CF {item['encf']} ha sido rechazado {item['rejection_count']} veces.",
            resource_type="DocumentoECF",
            resource_id=None,
        )


def acknowledge_alert(alert_id: int) -> bool:
    """Acknowledge an alert."""
    try:
        alert = Alert.objects.get(pk=alert_id)
        alert.acknowledge()
        return True
    except Alert.DoesNotExist:
        return False


def get_active_alerts(tenant_id: int):
    """Get all unacknowledged alerts for a tenant."""
    return Alert.objects.filter(tenant_id=tenant_id, acknowledged=False).order_by("-created_at")


def _create_if_new(tenant, alert_type, severity, title, message, resource_type="", resource_id=None):
    """Create alert only if a similar unacknowledged one doesn't exist."""
    tenant_pk = tenant.pk if hasattr(tenant, 'pk') else tenant
    existing = Alert.objects.filter(
        tenant_id=tenant_pk,
        alert_type=alert_type,
        resource_type=resource_type,
        resource_id=resource_id,
        acknowledged=False,
    ).exists()

    if not existing:
        Alert.objects.create(
            tenant_id=tenant_pk,
            alert_type=alert_type,
            severity=severity,
            title=title,
            message=message,
            resource_type=resource_type,
            resource_id=resource_id,
        )
        logger.warning("Alert created: [%s] %s", severity, title)
