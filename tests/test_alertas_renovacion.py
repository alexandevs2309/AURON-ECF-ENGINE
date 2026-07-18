"""
Tests for the Alert System and Certificate Renewal Assistant.
"""
import os
from datetime import timedelta
from unittest.mock import patch, MagicMock

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from ecf_data.models import (
    Alert, AlertType, AlertSeverity,
    CertificadoDigital, DocumentoECF, EstadoCertificado, EstadoDocumento,
    Tenant, UserProfile,
)


class AlertModelTest(TestCase):
    """Tests for the Alert model."""

    def setUp(self):
        self.tenant = Tenant.objects.create(
            rnc="123456789",
            razon_social="Test Corp",
        )

    def test_create_alert(self):
        alert = Alert.objects.create(
            tenant=self.tenant,
            alert_type=AlertType.CERT_EXPIRED,
            severity=AlertSeverity.CRITICAL,
            title="Cert expired",
            message="Certificate expired on 2025-01-01.",
            resource_type="CertificadoDigital",
            resource_id=1,
        )
        self.assertEqual(alert.tenant, self.tenant)
        self.assertEqual(alert.alert_type, AlertType.CERT_EXPIRED)
        self.assertEqual(alert.severity, AlertSeverity.CRITICAL)
        self.assertEqual(alert.title, "Cert expired")
        self.assertFalse(alert.acknowledged)
        self.assertIsNone(alert.acknowledged_at)

    def test_acknowledge_alert(self):
        alert = Alert.objects.create(
            tenant=self.tenant,
            alert_type=AlertType.CERT_EXPIRING,
            severity=AlertSeverity.WARNING,
            title="Expiring soon",
            message="Will expire in 10 days.",
        )
        self.assertFalse(alert.acknowledged)
        alert.acknowledge()
        alert.refresh_from_db()
        self.assertTrue(alert.acknowledged)
        self.assertIsNotNone(alert.acknowledged_at)

    def test_str(self):
        alert = Alert.objects.create(
            tenant=self.tenant,
            alert_type=AlertType.DGII_DOWN,
            severity=AlertSeverity.CRITICAL,
            title="DGII Down",
            message="Service unavailable.",
        )
        self.assertIn("critical", str(alert))
        self.assertIn("DGII Down", str(alert))


class AlertServiceTest(TestCase):
    """Tests for alert service functions."""

    def setUp(self):
        self.tenant = Tenant.objects.create(
            rnc="123456789",
            razon_social="Test Corp",
        )

    def test_check_certificate_expiry_expired(self):
        """Alert created for expired active certificate."""
        from ecf_api.alerts import check_certificate_expiry

        now = timezone.now()
        cert = CertificadoDigital.objects.create(
            tenant=self.tenant,
            certificado_cifrado=b"fake",
            password_cifrado=b"fake",
            emisor_cn="Test Issuer",
            numero_serie="SN001",
            fecha_activacion=now - timedelta(days=365),
            fecha_vencimiento=now - timedelta(days=1),
            estado=EstadoCertificado.ACTIVO,
        )

        check_certificate_expiry(tenant=self.tenant)

        alert = Alert.objects.filter(
            tenant=self.tenant,
            alert_type=AlertType.CERT_EXPIRED,
            resource_id=cert.pk,
        ).first()
        self.assertIsNotNone(alert)
        self.assertEqual(alert.severity, AlertSeverity.CRITICAL)

        cert.refresh_from_db()
        self.assertEqual(cert.estado, EstadoCertificado.VENCIDO)

    def test_check_certificate_expiry_expiring_soon(self):
        """Alert created for certificate expiring within 30 days."""
        from ecf_api.alerts import check_certificate_expiry

        now = timezone.now()
        cert = CertificadoDigital.objects.create(
            tenant=self.tenant,
            certificado_cifrado=b"fake",
            password_cifrado=b"fake",
            emisor_cn="Test Issuer",
            numero_serie="SN002",
            fecha_activacion=now - timedelta(days=350),
            fecha_vencimiento=now + timedelta(days=15),
            estado=EstadoCertificado.ACTIVO,
        )

        check_certificate_expiry(tenant=self.tenant)

        alert = Alert.objects.filter(
            tenant=self.tenant,
            alert_type=AlertType.CERT_EXPIRING,
            resource_id=cert.pk,
        ).first()
        self.assertIsNotNone(alert)
        self.assertEqual(alert.severity, AlertSeverity.WARNING)

    def test_no_duplicate_alerts(self):
        """No duplicate alerts for same resource."""
        from ecf_api.alerts import check_certificate_expiry

        now = timezone.now()
        cert = CertificadoDigital.objects.create(
            tenant=self.tenant,
            certificado_cifrado=b"fake",
            password_cifrado=b"fake",
            emisor_cn="Test Issuer",
            numero_serie="SN003",
            fecha_activacion=now - timedelta(days=365),
            fecha_vencimiento=now - timedelta(days=1),
            estado=EstadoCertificado.ACTIVO,
        )

        check_certificate_expiry(tenant=self.tenant)
        count_first = Alert.objects.filter(
            tenant=self.tenant,
            alert_type=AlertType.CERT_EXPIRED,
            resource_id=cert.pk,
        ).count()

        check_certificate_expiry(tenant=self.tenant)
        count_second = Alert.objects.filter(
            tenant=self.tenant,
            alert_type=AlertType.CERT_EXPIRED,
            resource_id=cert.pk,
        ).count()

        self.assertEqual(count_first, count_second)

    def test_acknowledge_alert_service(self):
        """acknowledge_alert returns True on success."""
        from ecf_api.alerts import acknowledge_alert

        alert = Alert.objects.create(
            tenant=self.tenant,
            alert_type=AlertType.CERT_EXPIRED,
            severity=AlertSeverity.CRITICAL,
            title="Test",
            message="Test message",
        )
        self.assertTrue(acknowledge_alert(alert.pk))
        alert.refresh_from_db()
        self.assertTrue(alert.acknowledged)

    def test_acknowledge_alert_not_found(self):
        """acknowledge_alert returns False for nonexistent alert."""
        from ecf_api.alerts import acknowledge_alert
        self.assertFalse(acknowledge_alert(99999))

    def test_get_active_alerts(self):
        """get_active_alerts returns only unacknowledged alerts."""
        from ecf_api.alerts import get_active_alerts

        Alert.objects.create(
            tenant=self.tenant,
            alert_type=AlertType.CERT_EXPIRED,
            severity=AlertSeverity.CRITICAL,
            title="Active",
            message="Active alert",
        )
        alert2 = Alert.objects.create(
            tenant=self.tenant,
            alert_type=AlertType.CERT_EXPIRED,
            severity=AlertSeverity.CRITICAL,
            title="Acknowledged",
            message="Acknowledged alert",
        )
        alert2.acknowledge()

        alerts = get_active_alerts(self.tenant.pk)
        self.assertEqual(alerts.count(), 1)
        self.assertEqual(alerts.first().title, "Active")

    def test_check_repetitive_errors_no_duplicates(self):
        """No alerts when no single encf has enough rejections."""
        from ecf_api.alerts import check_repetitive_errors

        for i in range(3):
            DocumentoECF.objects.create(
                tenant=self.tenant,
                tipo_documento=32,
                encf=f"ENC{i:010d}",
                estado=EstadoDocumento.RECHAZADO,
                fecha_emision=timezone.now().date(),
            )

        check_repetitive_errors(tenant=self.tenant)

        alert = Alert.objects.filter(
            tenant=self.tenant,
            alert_type=AlertType.REPETITIVE_ERRORS,
        ).first()
        self.assertIsNone(alert)


class AlertAPITest(TestCase):
    """Tests for alert API endpoints."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            username="alert_user",
            password="testpass123",
        )
        self.tenant = Tenant.objects.create(
            rnc="123456789",
            razon_social="Test Corp",
        )
        self.profile = UserProfile.objects.create(
            user=self.user,
            tenant=self.tenant,
            rol="tenant_admin",
        )
        self.client.force_authenticate(user=self.user)

    def test_alertas_activas(self):
        Alert.objects.create(
            tenant=self.tenant,
            alert_type=AlertType.CERT_EXPIRED,
            severity=AlertSeverity.CRITICAL,
            title="Test Alert",
            message="Test message",
        )
        resp = self.client.get("/api/alertas/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resp.data), 1)
        self.assertEqual(resp.data[0]["title"], "Test Alert")

    def test_alertas_activas_excludes_acknowledged(self):
        alert = Alert.objects.create(
            tenant=self.tenant,
            alert_type=AlertType.CERT_EXPIRED,
            severity=AlertSeverity.CRITICAL,
            title="Acknowledged",
            message="Test",
        )
        alert.acknowledge()

        resp = self.client.get("/api/alertas/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resp.data), 0)

    def test_acknowledge_alert_view(self):
        alert = Alert.objects.create(
            tenant=self.tenant,
            alert_type=AlertType.CERT_EXPIRED,
            severity=AlertSeverity.CRITICAL,
            title="To Ack",
            message="Test",
        )
        resp = self.client.post(f"/api/alertas/{alert.pk}/acknowledge/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["status"], "acknowledged")

    def test_acknowledge_alert_not_found(self):
        resp = self.client.post("/api/alertas/99999/acknowledge/")
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_run_alert_checks(self):
        resp = self.client.post("/api/alertas/check/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["status"], "checks_completed")


class RenewalAPITest(TestCase):
    """Tests for renewal API endpoints."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            username="renewal_user",
            password="testpass123",
        )
        self.tenant = Tenant.objects.create(
            rnc="123456789",
            razon_social="Test Corp",
        )
        self.profile = UserProfile.objects.create(
            user=self.user,
            tenant=self.tenant,
            rol="tenant_admin",
        )
        self.client.force_authenticate(user=self.user)

    def test_validate_renewal_no_file(self):
        resp = self.client.post("/api/renovacion/validate/")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("error", resp.data)

    def test_validate_renewal_invalid_p12(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        fake_p12 = SimpleUploadedFile("test.p12", b"not a real p12")
        resp = self.client.post(
            "/api/renovacion/validate/",
            {"certificado_p12": fake_p12, "password": "wrong"},
            format="multipart",
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(resp.data["valid"])

    def test_activate_renewal_no_cert_id(self):
        resp = self.client.post("/api/renovacion/activate/", {})
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_activate_renewal_nonexistent_cert(self):
        resp = self.client.post(
            "/api/renovacion/activate/",
            {"certificado_id": 99999},
        )
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_activate_renewal(self):
        now = timezone.now()
        old_cert = CertificadoDigital.objects.create(
            tenant=self.tenant,
            certificado_cifrado=b"old",
            password_cifrado=b"old",
            emisor_cn="Old Cert",
            numero_serie="SN001",
            fecha_activacion=now - timedelta(days=365),
            fecha_vencimiento=now + timedelta(days=30),
            estado=EstadoCertificado.ACTIVO,
        )
        new_cert = CertificadoDigital.objects.create(
            tenant=self.tenant,
            certificado_cifrado=b"new",
            password_cifrado=b"new",
            emisor_cn="New Cert",
            numero_serie="SN002",
            fecha_activacion=now,
            fecha_vencimiento=now + timedelta(days=365),
            estado=EstadoCertificado.VENCIDO,
        )

        resp = self.client.post(
            "/api/renovacion/activate/",
            {"certificado_id": new_cert.pk},
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["status"], "activated")

        old_cert.refresh_from_db()
        new_cert.refresh_from_db()
        self.assertEqual(old_cert.estado, EstadoCertificado.VENCIDO)
        self.assertEqual(new_cert.estado, EstadoCertificado.ACTIVO)

    def test_certificate_history(self):
        now = timezone.now()
        CertificadoDigital.objects.create(
            tenant=self.tenant,
            certificado_cifrado=b"fake",
            password_cifrado=b"fake",
            emisor_cn="Cert 1",
            numero_serie="SN001",
            fecha_activacion=now - timedelta(days=365),
            fecha_vencimiento=now,
            estado=EstadoCertificado.VENCIDO,
        )
        CertificadoDigital.objects.create(
            tenant=self.tenant,
            certificado_cifrado=b"fake2",
            password_cifrado=b"fake2",
            emisor_cn="Cert 2",
            numero_serie="SN002",
            fecha_activacion=now,
            fecha_vencimiento=now + timedelta(days=365),
            estado=EstadoCertificado.ACTIVO,
        )

        resp = self.client.get("/api/renovacion/history/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resp.data), 2)

    def test_certificate_history_empty(self):
        resp = self.client.get("/api/renovacion/history/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resp.data), 0)
