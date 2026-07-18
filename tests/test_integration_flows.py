"""Integration tests for complete e-CF workflows."""
from datetime import date
from unittest.mock import patch
from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from ecf_api.idempotency import clear_all
from ecf_data.models import (
    DocumentoECF, EstadoDocumento, RolChoices, Tenant, UserProfile,
)


class FullLifecycleTests(TestCase):
    """Test complete document lifecycle via model methods."""

    def test_borrador_to_aceptado(self):
        tenant = Tenant.objects.create(rnc="101234567", razon_social="T")
        doc = DocumentoECF.objects.create(
            tenant=tenant, tipo_documento=31,
            encf="B010000000001", fecha_emision=date.today(),
        )
        doc.marcar_firmado(b"<ECF signed/>")
        self.assertEqual(doc.estado, EstadoDocumento.FIRMADO)
        doc.marcar_enviado("TRK-001")
        self.assertEqual(doc.estado, EstadoDocumento.ENVIADO)
        doc.marcar_aceptado()
        self.assertEqual(doc.estado, EstadoDocumento.ACEPTADO)
        self.assertIsNotNone(doc.aceptado_en)

    def test_rechazado_then_reenviar(self):
        tenant = Tenant.objects.create(rnc="101234567", razon_social="T")
        doc = DocumentoECF.objects.create(
            tenant=tenant, tipo_documento=31,
            encf="B010000000001", fecha_emision=date.today(),
            estado=EstadoDocumento.ENVIADO, track_id="TRK-001",
        )
        doc.marcar_rechazado()
        self.assertEqual(doc.estado, EstadoDocumento.RECHAZADO)
        doc.marcar_para_reenvio()
        self.assertEqual(doc.estado, EstadoDocumento.FIRMADO)
        self.assertEqual(doc.track_id, "")

    def test_anulacion_irreversible(self):
        tenant = Tenant.objects.create(rnc="101234567", razon_social="T")
        doc = DocumentoECF.objects.create(
            tenant=tenant, tipo_documento=31,
            encf="B010000000001", fecha_emision=date.today(),
            estado=EstadoDocumento.ACEPTADO,
        )
        doc.marcar_anulado(motivo="Error")
        self.assertEqual(doc.estado, EstadoDocumento.ANULADO)
        with self.assertRaises(ValueError):
            doc.marcar_firmado(b"<ECF/>")
        with self.assertRaises(ValueError):
            doc.marcar_enviado("X")

    def test_observado_flow(self):
        tenant = Tenant.objects.create(rnc="101234567", razon_social="T")
        doc = DocumentoECF.objects.create(
            tenant=tenant, tipo_documento=31,
            encf="B010000000001", fecha_emision=date.today(),
            estado=EstadoDocumento.ENVIADO, track_id="TRK-001",
        )
        doc.marcar_observado()
        self.assertEqual(doc.estado, EstadoDocumento.OBSERVADO)

    def test_contingencia_flow(self):
        tenant = Tenant.objects.create(rnc="101234567", razon_social="T")
        doc = DocumentoECF.objects.create(
            tenant=tenant, tipo_documento=31,
            encf="B010000000001", fecha_emision=date.today(),
        )
        doc.marcar_contingencia()
        self.assertEqual(doc.estado, EstadoDocumento.EN_CONTINGENCIA)
        doc.marcar_enviado("TRK-CONT-001")
        self.assertEqual(doc.estado, EstadoDocumento.ENVIADO)

    def test_invalid_transitions_from_borrador(self):
        tenant = Tenant.objects.create(rnc="101234567", razon_social="T")
        doc = DocumentoECF.objects.create(
            tenant=tenant, tipo_documento=31,
            encf="B010000000001", fecha_emision=date.today(),
        )
        with self.assertRaises(ValueError):
            doc.marcar_enviado("X")
        with self.assertRaises(ValueError):
            doc.marcar_aceptado()
        with self.assertRaises(ValueError):
            doc.marcar_rechazado()

    def test_anular_requires_motivo(self):
        tenant = Tenant.objects.create(rnc="101234567", razon_social="T")
        doc = DocumentoECF.objects.create(
            tenant=tenant, tipo_documento=31,
            encf="B010000000001", fecha_emision=date.today(),
            estado=EstadoDocumento.ACEPTADO,
        )
        with self.assertRaises(ValueError):
            doc.marcar_anulado(motivo="")

    def test_anular_wrong_state_fails(self):
        tenant = Tenant.objects.create(rnc="101234567", razon_social="T")
        encf_map = {
            EstadoDocumento.BORRADOR: "B010000000001",
            EstadoDocumento.FIRMADO: "B010000000002",
            EstadoDocumento.ENVIADO: "B010000000003",
            EstadoDocumento.RECHAZADO: "B010000000004",
        }
        for state in [EstadoDocumento.BORRADOR, EstadoDocumento.FIRMADO,
                      EstadoDocumento.ENVIADO, EstadoDocumento.RECHAZADO]:
            doc = DocumentoECF.objects.create(
                tenant=tenant, tipo_documento=31,
                encf=encf_map[state], fecha_emision=date.today(),
                estado=state,
            )
            with self.assertRaises(ValueError):
                doc.marcar_anulado(motivo="Test")


class TenantIsolationTests(APITestCase):
    def setUp(self):
        self.u1 = User.objects.create_user("u1", password="p")
        self.u2 = User.objects.create_user("u2", password="p")
        self.t1 = Tenant.objects.create(rnc="101111111", razon_social="A")
        self.t2 = Tenant.objects.create(rnc="102222222", razon_social="B")
        UserProfile.objects.create(user=self.u1, tenant=self.t1, rol=RolChoices.EMISOR)
        UserProfile.objects.create(user=self.u2, tenant=self.t2, rol=RolChoices.EMISOR)

    def test_cannot_see_other_tenant_docs(self):
        DocumentoECF.objects.create(tenant=self.t2, tipo_documento=31, encf="B010000000001", fecha_emision=date.today())
        self.client.force_authenticate(user=self.u1)
        resp = self.client.get("/api/documentos/")
        self.assertEqual(resp.data["count"], 0)

    def test_sees_own_tenant_docs(self):
        DocumentoECF.objects.create(tenant=self.t1, tipo_documento=31, encf="B010000000001", fecha_emision=date.today())
        self.client.force_authenticate(user=self.u1)
        resp = self.client.get("/api/documentos/")
        self.assertEqual(resp.data["count"], 1)


class RBACTests(APITestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(rnc="101234567", razon_social="T")

    def _user(self, role):
        u = User.objects.create_user(f"r_{role}", password="p")
        UserProfile.objects.create(user=u, tenant=self.tenant, rol=role)
        return u

    def test_lector_can_create(self):
        self.client.force_authenticate(user=self._user(RolChoices.LECTOR))
        resp = self.client.post("/api/documentos/", {"tenant": self.tenant.pk, "tipo_documento": 31, "encf": "B010000000001", "fecha_emision": "2026-01-01"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)

    def test_emisor_can_create(self):
        self.client.force_authenticate(user=self._user(RolChoices.EMISOR))
        resp = self.client.post("/api/documentos/", {"tenant": self.tenant.pk, "tipo_documento": 31, "encf": "B010000000002", "fecha_emision": "2026-01-01"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)

    def test_emisor_cannot_create_webhook(self):
        self.client.force_authenticate(user=self._user(RolChoices.EMISOR))
        resp = self.client.post("/api/webhooks/", {"tenant": self.tenant.pk, "url": "https://example.com/hook", "events": ["aceptado"]}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_tenant_admin_can_manage_webhooks(self):
        self.client.force_authenticate(user=self._user(RolChoices.TENANT_ADMIN))
        resp = self.client.get("/api/webhooks/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
