"""Tests for reenvío inteligente (smart re-send)."""
from datetime import date
from unittest.mock import patch

from django.contrib.auth.models import User
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from ecf_api.idempotency import clear_all
from ecf_data.models import (
    DocumentoECF,
    EstadoDocumento,
    RolChoices,
    Tenant,
    UserProfile,
)


class MarcarParaReenvioModelTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user("u", password="p")
        self.tenant = Tenant.objects.create(rnc="101234567", razon_social="Test")
        UserProfile.objects.create(user=self.user, tenant=self.tenant, rol=RolChoices.EMISOR)
        clear_all()

    def test_rechazado_to_firmado(self):
        doc = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=31,
            encf="B010000000001", fecha_emision=date.today(),
            estado=EstadoDocumento.RECHAZADO, xml_signed=b"<ECF/>",
            track_id="TRK-OLD-001",
        )
        doc.marcar_para_reenvio()
        doc.refresh_from_db()
        self.assertEqual(doc.estado, EstadoDocumento.FIRMADO)
        self.assertEqual(doc.track_id, "")
        self.assertIsNone(doc.dgii_response)
        self.assertIsNone(doc.rechazado_en)
        self.assertIsNone(doc.enviado_en)

    def test_only_rechazado_allowed(self):
        doc = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=31,
            encf="B010000000001", fecha_emision=date.today(),
            estado=EstadoDocumento.ACEPTADO,
        )
        with self.assertRaises(ValueError):
            doc.marcar_para_reenvio()

    def test_borrador_not_allowed(self):
        doc = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=31,
            encf="B010000000001", fecha_emision=date.today(),
            estado=EstadoDocumento.BORRADOR,
        )
        with self.assertRaises(ValueError):
            doc.marcar_para_reenvio()


class ReenviarAPITests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user("u", password="p")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.tenant = Tenant.objects.create(rnc="101234567", razon_social="Test")
        UserProfile.objects.create(user=self.user, tenant=self.tenant, rol=RolChoices.EMISOR)
        clear_all()

    def test_reenviar_rechazado_to_firmado(self):
        doc = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=31,
            encf="B010000000001", fecha_emision=date.today(),
            estado=EstadoDocumento.RECHAZADO, xml_signed=b"<ECF/>",
        )
        resp = self.client.post(f"/api/documentos/{doc.pk}/reenviar/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["estado"], EstadoDocumento.FIRMADO)
        doc.refresh_from_db()
        self.assertEqual(doc.estado, EstadoDocumento.FIRMADO)
        self.assertEqual(doc.track_id, "")

    def test_reenviar_only_rechazado(self):
        doc = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=31,
            encf="B010000000001", fecha_emision=date.today(),
            estado=EstadoDocumento.ACEPTADO,
        )
        resp = self.client.post(f"/api/documentos/{doc.pk}/reenviar/")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("error", resp.data)

    def test_reenviar_clears_previous_tracking(self):
        doc = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=31,
            encf="B010000000001", fecha_emision=date.today(),
            estado=EstadoDocumento.RECHAZADO,
            xml_signed=b"<ECF/>",
            track_id="TRK-OLD-001",
            dgii_response={"error": "rechazado"},
        )
        resp = self.client.post(f"/api/documentos/{doc.pk}/reenviar/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        doc.refresh_from_db()
        self.assertEqual(doc.track_id, "")
        self.assertIsNone(doc.dgii_response)

    def test_reenviar_requires_auth(self):
        self.client.force_authenticate(user=None)
        resp = self.client.post("/api/documentos/1/reenviar/")
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_reenviar_404_nonexistent(self):
        resp = self.client.post("/api/documentos/99999/reenviar/")
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)


class ReenviarDirectoAPITests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user("u", password="p")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.tenant = Tenant.objects.create(rnc="101234567", razon_social="Test")
        UserProfile.objects.create(user=self.user, tenant=self.tenant, rol=RolChoices.EMISOR)
        clear_all()

    def test_reenviar_directo_success(self):
        doc = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=31,
            encf="B010000000001", fecha_emision=date.today(),
            estado=EstadoDocumento.RECHAZADO, xml_signed=b"<ECF/>",
        )
        mock_result = {"trackId": "TRK-RE-001"}
        with patch("ecf_dgii_client.client.submit_ecf", return_value=mock_result):
            resp = self.client.post(f"/api/documentos/{doc.pk}/reenviar-directo/", {
                "token": "test-token",
            }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        doc.refresh_from_db()
        self.assertEqual(doc.estado, EstadoDocumento.ENVIADO)
        self.assertEqual(doc.track_id, "TRK-RE-001")

    def test_reenviar_directo_wrong_state(self):
        doc = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=31,
            encf="B010000000001", fecha_emision=date.today(),
            estado=EstadoDocumento.ACEPTADO, xml_signed=b"<ECF/>",
        )
        resp = self.client.post(f"/api/documentos/{doc.pk}/reenviar-directo/", {
            "token": "test-token",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_reenviar_directo_no_xml_signed(self):
        doc = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=31,
            encf="B010000000001", fecha_emision=date.today(),
            estado=EstadoDocumento.RECHAZADO,
        )
        resp = self.client.post(f"/api/documentos/{doc.pk}/reenviar-directo/", {
            "token": "test-token",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("XML firmado", resp.data["error"])

    def test_reenviar_directo_dgii_error(self):
        doc = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=31,
            encf="B010000000001", fecha_emision=date.today(),
            estado=EstadoDocumento.RECHAZADO, xml_signed=b"<ECF/>",
        )
        with patch("ecf_dgii_client.client.submit_ecf", side_effect=Exception("DGII timeout")):
            resp = self.client.post(f"/api/documentos/{doc.pk}/reenviar-directo/", {
                "token": "test-token",
            }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("DGII", resp.data["error"])

    def test_reenviar_directo_idempotency(self):
        doc = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=31,
            encf="B010000000001", fecha_emision=date.today(),
            estado=EstadoDocumento.RECHAZADO, xml_signed=b"<ECF/>",
        )
        from ecf_api.idempotency import mark_submitted
        mark_submitted(doc.pk, doc.tenant_id, "TRK-CACHED-001")

        resp = self.client.post(f"/api/documentos/{doc.pk}/reenviar-directo/", {
            "token": "test-token",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        # Doc stays in RECHAZADO because idempotency returned early
        doc.refresh_from_db()
        self.assertEqual(doc.estado, EstadoDocumento.RECHAZADO)

    def test_reenviar_directo_requires_auth(self):
        self.client.force_authenticate(user=None)
        resp = self.client.post("/api/documentos/1/reenviar-directo/", {
            "token": "test-token",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_reenviar_directo_full_flow(self):
        doc = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=31,
            encf="B010000000001", fecha_emision=date.today(),
            estado=EstadoDocumento.RECHAZADO,
            xml_signed=b"<ECF/>",
            track_id="TRK-REJECTED",
            dgii_response={"error": "rechazado"},
        )
        mock_result = {"trackId": "TRK-NEW-001"}
        with patch("ecf_dgii_client.client.submit_ecf", return_value=mock_result):
            resp = self.client.post(f"/api/documentos/{doc.pk}/reenviar-directo/", {
                "token": "test-token",
            }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        doc.refresh_from_db()
        self.assertEqual(doc.estado, EstadoDocumento.ENVIADO)
        self.assertEqual(doc.track_id, "TRK-NEW-001")
        self.assertIsNotNone(doc.enviado_en)
        self.assertIsNotNone(doc.dgii_response)


class TenantIsolationReenvioTests(APITestCase):
    """Verifica que un usuario de Tenant A no puede acceder a documentos de Tenant B."""

    def setUp(self):
        self.tenant_a = Tenant.objects.create(rnc="101111111", razon_social="Tenant A")
        self.tenant_b = Tenant.objects.create(rnc="202222222", razon_social="Tenant B")

        self.user_a = User.objects.create_user("user_a", password="p")
        UserProfile.objects.create(user=self.user_a, tenant=self.tenant_a, rol=RolChoices.EMISOR)

        self.doc_b = DocumentoECF.objects.create(
            tenant=self.tenant_b, tipo_documento=31,
            encf="B010000000001", fecha_emision=date.today(),
            estado=EstadoDocumento.RECHAZADO, xml_signed=b"<ECF/>",
            track_id="TRK-TENANT-B",
        )

        self.client = APIClient()
        self.client.force_authenticate(user=self.user_a)
        clear_all()

    def test_reenviar_blocked_cross_tenant(self):
        resp = self.client.post(f"/api/documentos/{self.doc_b.pk}/reenviar/")
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_reenviar_directo_blocked_cross_tenant(self):
        resp = self.client.post(f"/api/documentos/{self.doc_b.pk}/reenviar-directo/", {
            "token": "test-token",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)
