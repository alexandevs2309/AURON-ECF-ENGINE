"""Tests for reports and observability endpoints."""
from datetime import date
from django.contrib.auth.models import User
from django.test import TestCase, RequestFactory
from rest_framework.test import APIClient, APITestCase

from ecf_api.idempotency import clear_all
from ecf_data.models import (
    CertificadoDigital, DocumentoECF, EstadoDocumento,
    RolChoices, Tenant, UserProfile,
)


class HealthCheckTests(TestCase):
    def test_health_check(self):
        from ecf_api.health import health_check
        factory = RequestFactory()
        resp = health_check(factory.get("/api/health/"))
        self.assertEqual(resp.status_code, 200)

    def test_readiness_check(self):
        from ecf_api.health import readiness_check
        factory = RequestFactory()
        resp = readiness_check(factory.get("/api/health/ready/"))
        self.assertEqual(resp.status_code, 200)

    def test_liveness_check(self):
        from ecf_api.health import liveness_check
        factory = RequestFactory()
        resp = liveness_check(factory.get("/api/health/live/"))
        self.assertEqual(resp.status_code, 200)


class MetricsTests(TestCase):
    def test_prometheus_metrics(self):
        from ecf_api.health import metrics_prometheus
        factory = RequestFactory()
        resp = metrics_prometheus(factory.get("/api/metrics/"))
        self.assertEqual(resp.status_code, 200)
        content = resp.content.decode()
        self.assertIn("auron_ecf_requests_total", content)
        self.assertIn("auron_ecf_uptime_seconds", content)


class ReportExportTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user("u", password="p")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.tenant = Tenant.objects.create(rnc="101234567", razon_social="Test")
        UserProfile.objects.create(user=self.user, tenant=self.tenant, rol=RolChoices.EMISOR)
        clear_all()

    def test_export_csv(self):
        DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=31,
            encf="B010000000001", fecha_emision=date.today(),
            estado=EstadoDocumento.ACEPTADO,
        )
        resp = self.client.get("/api/reportes/documentos/csv/")
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"B010000000001", resp.content)

    def test_export_xlsx(self):
        DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=31,
            encf="B010000000001", fecha_emision=date.today(),
            estado=EstadoDocumento.ACEPTADO,
        )
        resp = self.client.get("/api/reportes/documentos/xlsx/")
        self.assertEqual(resp.status_code, 200)

    def test_export_errors_csv(self):
        DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=31,
            encf="B010000000001", fecha_emision=date.today(),
            estado=EstadoDocumento.RECHAZADO,
        )
        resp = self.client.get("/api/reportes/errores/csv/")
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"B010000000001", resp.content)

    def test_report_stats(self):
        resp = self.client.get("/api/reportes/stats/")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("total", resp.data)
