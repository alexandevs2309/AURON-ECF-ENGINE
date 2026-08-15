"""
Tests para Fase 8 — Nuevos endpoints de la API:
- POST /api/recibir/ (receptor de e-CFs)
- GET  /api/catalogos/ y /api/catalogos/{nombre}/
- GET  /api/export/{id}/ (descarga XML)
- GET  /api/export/historial/{tenant_id}/
- CRUD /api/webhooks/
- POST /api/documentos/{id}/rfce/
- POST /api/documentos/{id}/batch-enviar/
"""
import base64
from datetime import date, timedelta
from unittest.mock import Mock, patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from ecf_data.models import (
    DocumentoECF,
    DocumentoECFRecibido,
    EstadoDocumento,
    RolChoices,
    Tenant,
    UserProfile,
    WebhookSubscription,
)
from ecf_api.idempotency import clear_all

SIMPLE_XML = b"""\
<?xml version="1.0" encoding="UTF-8"?>
<ECF xmlns="http://dgii.gov.do/ecf/v1">
  <Encf>B010000000001</Encf>
  <TipoECF>32</TipoECF>
  <RNCEmisor>101234567</RNCEmisor>
  <RazonSocialEmisor>Emisor Test</RazonSocialEmisor>
  <FechaEmision>12-07-2026</FechaEmision>
  <MontoTotal>1180.00</MontoTotal>
  <TotalITBIS>180.00</TotalITBIS>
</ECF>
"""


class RecibirECFTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user("u", password="p")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.tenant = Tenant.objects.create(rnc="101234567", razon_social="Receptor Test")
        UserProfile.objects.create(user=self.user, tenant=self.tenant, rol=RolChoices.EMISOR)

    def test_recibir_ecf_requires_auth(self):
        self.client.force_authenticate(user=None)
        resp = self.client.post("/api/recibir/", {
            "tenant": self.tenant.pk,
            "xml_signed": SIMPLE_XML.decode(),
            "formato": "xml",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_recibir_ecf_xml(self):
        resp = self.client.post("/api/recibir/", {
            "tenant": self.tenant.pk,
            "xml_signed": SIMPLE_XML.decode(),
            "formato": "xml",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data["encf"], "B010000000001")
        self.assertEqual(resp.data["rnc_emisor"], "101234567")
        self.assertEqual(resp.data["estado"], "recibido")

    def test_recibir_ecf_base64(self):
        b64_xml = base64.b64encode(SIMPLE_XML).decode()
        resp = self.client.post("/api/recibir/", {
            "tenant": self.tenant.pk,
            "xml_signed": b64_xml,
            "formato": "base64",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data["encf"], "B010000000001")

    def test_recibir_ecf_duplicate_returns_409(self):
        self.client.post("/api/recibir/", {
            "tenant": self.tenant.pk,
            "xml_signed": SIMPLE_XML.decode(),
            "formato": "xml",
        }, format="json")
        resp = self.client.post("/api/recibir/", {
            "tenant": self.tenant.pk,
            "xml_signed": SIMPLE_XML.decode(),
            "formato": "xml",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_409_CONFLICT)

    def test_recibir_ecf_invalid_tenant(self):
        resp = self.client.post("/api/recibir/", {
            "tenant": 99999,
            "xml_signed": SIMPLE_XML.decode(),
            "formato": "xml",
        }, format="json")
        self.assertIn(resp.status_code, [status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND])

    def test_recibir_ecf_invalid_base64(self):
        resp = self.client.post("/api/recibir/", {
            "tenant": self.tenant.pk,
            "xml_signed": "not-valid-base64!!!",
            "formato": "base64",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_recibir_ecf_invalid_xml(self):
        resp = self.client.post("/api/recibir/", {
            "tenant": self.tenant.pk,
            "xml_signed": "not xml at all",
            "formato": "xml",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_recibir_ecf_stores_data_correctly(self):
        resp = self.client.post("/api/recibir/", {
            "tenant": self.tenant.pk,
            "xml_signed": SIMPLE_XML.decode(),
            "formato": "xml",
        }, format="json")
        recibido = DocumentoECFRecibido.objects.get(pk=resp.data["id"])
        self.assertEqual(recibido.tipo_documento, 32)
        self.assertEqual(recibido.monto_total, 1180.00)
        self.assertEqual(recibido.total_itbis, 180.00)
        self.assertIsNotNone(recibido.xml_signed)


class CatalogoTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user("u", password="p")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.tenant = Tenant.objects.create(rnc="101234567", razon_social="Catalogo Test")
        UserProfile.objects.create(user=self.user, tenant=self.tenant, rol=RolChoices.EMISOR)

    def test_list_catalogos(self):
        resp = self.client.get("/api/catalogos/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("catalogos", resp.data)
        self.assertIn("unidades_medida", resp.data["catalogos"])
        self.assertIn("tipos_pago", resp.data["catalogos"])

    def test_get_catalogo_by_name(self):
        resp = self.client.get("/api/catalogos/unidades_medida/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["nombre"], "unidades_medida")
        self.assertIsInstance(resp.data["items"], list)
        self.assertTrue(len(resp.data["items"]) > 0)

    def test_get_catalogo_tipos_pago(self):
        resp = self.client.get("/api/catalogos/tipos_pago/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        codigos = [item["codigo"] for item in resp.data["items"]]
        self.assertIn(1, codigos)
        self.assertIn(2, codigos)

    def test_get_catalogo_not_found(self):
        resp = self.client.get("/api/catalogos/no_existe/")
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)
        self.assertIn("error", resp.data)

    def test_catalogo_requires_auth(self):
        self.client.force_authenticate(user=None)
        resp = self.client.get("/api/catalogos/")
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)


class ExportDocumentoTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user("u", password="p")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.tenant = Tenant.objects.create(rnc="101234567", razon_social="Export Test")
        UserProfile.objects.create(user=self.user, tenant=self.tenant, rol=RolChoices.EMISOR)
        self.doc = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=31,
            encf="B010000000001", fecha_emision=date.today(),
        )

    def test_export_xml(self):
        xml_bytes = b"<ECF>test</ECF>"
        self.doc.xml_signed = xml_bytes
        self.doc.save(update_fields=["xml_signed"])

        resp = self.client.get(f"/api/export/{self.doc.pk}/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp["Content-Type"], "application/xml")
        self.assertIn("B010000000001.xml", resp["Content-Disposition"])
        self.assertEqual(bytes(resp.content), xml_bytes)

    def test_export_xml_falls_back_to_unsigned(self):
        xml_bytes = b"<ECF>unsigned</ECF>"
        self.doc.xml_unsigned = xml_bytes
        self.doc.save(update_fields=["xml_unsigned"])

        resp = self.client.get(f"/api/export/{self.doc.pk}/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(bytes(resp.content), xml_bytes)

    def test_export_no_xml_returns_404(self):
        resp = self.client.get(f"/api/export/{self.doc.pk}/")
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_export_nonexistent_doc(self):
        resp = self.client.get("/api/export/99999/")
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_export_requires_auth(self):
        self.doc.xml_signed = b"<ECF/>"
        self.doc.save(update_fields=["xml_signed"])
        self.client.force_authenticate(user=None)
        resp = self.client.get(f"/api/export/{self.doc.pk}/")
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)


class ExportHistorialTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user("u", password="p")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.tenant = Tenant.objects.create(rnc="101234567", razon_social="Hist Test")
        UserProfile.objects.create(user=self.user, tenant=self.tenant, rol=RolChoices.EMISOR)

    def test_historial_empty(self):
        resp = self.client.get(f"/api/export/historial/{self.tenant.pk}/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        data = resp.json()
        self.assertEqual(data["total_documentos"], 0)
        self.assertEqual(data["tenant"]["rnc"], "101234567")

    def test_historial_with_documents(self):
        for i in range(3):
            DocumentoECF.objects.create(
                tenant=self.tenant, tipo_documento=31,
                encf=f"B01000000000{i}", fecha_emision=date.today(),
            )
        resp = self.client.get(f"/api/export/historial/{self.tenant.pk}/")
        data = resp.json()
        self.assertEqual(data["total_documentos"], 3)
        encfs = [d["encf"] for d in data["documentos"]]
        self.assertIn("B010000000000", encfs)

    def test_historial_nonexistent_tenant(self):
        resp = self.client.get("/api/export/historial/99999/")
        self.assertIn(resp.status_code, [status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND])

    def test_historial_requires_auth(self):
        self.client.force_authenticate(user=None)
        resp = self.client.get(f"/api/export/historial/{self.tenant.pk}/")
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)


class WebhookCRUDTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user("u", password="p")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.tenant = Tenant.objects.create(rnc="101234567", razon_social="Webhook Test")
        UserProfile.objects.create(user=self.user, tenant=self.tenant, rol=RolChoices.TENANT_ADMIN)
        self.webhook_data = {
            "tenant": self.tenant.pk,
            "url": "https://example.com/webhook",
            "events": ["aceptado", "rechazado"],
            "secret": "my_secret_key",
        }

    def test_create_webhook(self):
        resp = self.client.post("/api/webhooks/", self.webhook_data, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data["url"], "https://example.com/webhook")
        self.assertEqual(resp.data["events"], ["aceptado", "rechazado"])

    def test_list_webhooks(self):
        WebhookSubscription.objects.create(
            tenant=self.tenant, url="https://example.com/hook1",
            events=["aceptado"],
        )
        resp = self.client.get("/api/webhooks/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["count"], 1)

    def test_get_webhook(self):
        wh = WebhookSubscription.objects.create(
            tenant=self.tenant, url="https://example.com/hook1",
            events=["aceptado"],
        )
        resp = self.client.get(f"/api/webhooks/{wh.pk}/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["url"], "https://example.com/hook1")

    def test_update_webhook(self):
        wh = WebhookSubscription.objects.create(
            tenant=self.tenant, url="https://example.com/hook1",
            events=["aceptado"],
        )
        resp = self.client.patch(
            f"/api/webhooks/{wh.pk}/",
            {"events": ["rechazado"]},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        wh.refresh_from_db()
        self.assertEqual(wh.events, ["rechazado"])

    def test_delete_webhook(self):
        wh = WebhookSubscription.objects.create(
            tenant=self.tenant, url="https://example.com/hook1",
            events=["aceptado"],
        )
        resp = self.client.delete(f"/api/webhooks/{wh.pk}/")
        self.assertEqual(resp.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(WebhookSubscription.objects.filter(pk=wh.pk).exists())

    def test_filter_webhooks_by_tenant(self):
        t2 = Tenant.objects.create(rnc="200000001", razon_social="Other")
        WebhookSubscription.objects.create(
            tenant=self.tenant, url="https://example.com/h1", events=["aceptado"],
        )
        WebhookSubscription.objects.create(
            tenant=t2, url="https://example.com/h2", events=["rechazado"],
        )
        resp = self.client.get(f"/api/webhooks/?tenant={self.tenant.pk}")
        self.assertEqual(resp.data["count"], 1)

    def test_webhook_requires_auth(self):
        self.client.force_authenticate(user=None)
        resp = self.client.get("/api/webhooks/")
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)


class RFCEActionTests(APITestCase):
    def setUp(self):
        from ecf_api.idempotency import clear_all
        clear_all()
        self.user = User.objects.create_user("u", password="p")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.tenant = Tenant.objects.create(rnc="101234567", razon_social="RFCE Test")
        UserProfile.objects.create(user=self.user, tenant=self.tenant, rol=RolChoices.EMISOR)

    @patch("ecf_dgii_client.client.submit_rfce")
    @patch("ecf_signing.sign_ecf", return_value=b"<RFCE firmado/>")
    @patch("ecf_builder.rfce_to_xml", return_value=b"<RFCE/>")
    @patch("ecf_builder.resumen_consumo.codigo_seguridad_cf", return_value="AB12CD")
    @patch("ecf_builder.resumen_consumo.resumen_de_ecf32")
    @patch("ecf_api.views.CertificadoDigital")
    def test_rfce_tipo_32(self, mock_cert_model, mock_resumen, mock_codigo, mock_rfce_xml, mock_sign, mock_submit):
        mock_submit.return_value = {"trackId": "TRK-RFCE-001", "estado": "aceptado"}
        mock_resumen.return_value = Mock(monto_total=None)
        mock_cert = Mock()
        mock_cert.get_password.return_value = "pw"
        mock_cert.get_p12_bytes.return_value = b"<p12/>"
        mock_cert_model.objects.filter.return_value.order_by.return_value.first.return_value = mock_cert
        doc = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=32,
            encf="B010000000001", fecha_emision=date.today(),
            xml_signed=b"<ECF>test</ECF>",
            estado=EstadoDocumento.FIRMADO,
        )
        resp = self.client.post(f"/api/documentos/{doc.pk}/rfce/", {
            "token": "dgii-test-token",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(mock_resumen.call_count, 2)
        mock_submit.assert_called_once()
        doc.refresh_from_db()
        self.assertEqual(doc.estado, EstadoDocumento.ENVIADO)

    def test_rfce_rejects_non_tipo32(self):
        doc = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=31,
            encf="B010000000001", fecha_emision=date.today(),
            xml_signed=b"<ECF>test</ECF>",
            estado=EstadoDocumento.FIRMADO,
        )
        resp = self.client.post(f"/api/documentos/{doc.pk}/rfce/", {
            "token": "dgii-test-token",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_rfce_requires_signed_doc(self):
        doc = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=32,
            encf="B010000000001", fecha_emision=date.today(),
        )
        resp = self.client.post(f"/api/documentos/{doc.pk}/rfce/", {
            "token": "dgii-test-token",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)


class BatchEnviarActionTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user("u", password="p")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.tenant = Tenant.objects.create(rnc="101234567", razon_social="Batch Test")
        UserProfile.objects.create(user=self.user, tenant=self.tenant, rol=RolChoices.EMISOR)
        clear_all()

    @patch("ecf_dgii_client.client.submit_ecf")
    def test_batch_enviar(self, mock_submit):
        mock_submit.return_value = {"trackId": "TRK-001", "estado": "aceptado"}
        doc1 = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=31,
            encf="B010000000001", fecha_emision=date.today(),
            xml_signed=b"<ECF>1</ECF>", estado=EstadoDocumento.FIRMADO,
        )
        doc2 = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=31,
            encf="B010000000002", fecha_emision=date.today(),
            xml_signed=b"<ECF>2</ECF>", estado=EstadoDocumento.FIRMADO,
        )
        resp = self.client.post("/api/documentos/batch-enviar/", {
            "documento_ids": [doc1.pk, doc2.pk],
            "token": "dgii-test-token",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_202_ACCEPTED)
        self.assertIn("task_id", resp.data)
        self.assertEqual(resp.data["status"], "processing")
        self.assertEqual(resp.data["total_docs"], 2)

    @patch("ecf_dgii_client.client.submit_ecf")
    def test_batch_enviar_partial_failure(self, mock_submit):
        def side_effect(xml, token):
            if b"1</ECF>" in xml:
                return {"trackId": "TRK-001"}
            raise Exception("DGII connection error")
        mock_submit.side_effect = side_effect

        doc1 = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=31,
            encf="B010000000001", fecha_emision=date.today(),
            xml_signed=b"<ECF>1</ECF>", estado=EstadoDocumento.FIRMADO,
        )
        doc2 = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=31,
            encf="B010000000002", fecha_emision=date.today(),
            xml_signed=b"<ECF>2</ECF>", estado=EstadoDocumento.FIRMADO,
        )
        resp = self.client.post("/api/documentos/batch-enviar/", {
            "documento_ids": [doc1.pk, doc2.pk],
            "token": "dgii-test-token",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_202_ACCEPTED)
        self.assertIn("task_id", resp.data)
        self.assertEqual(resp.data["status"], "processing")

    def test_batch_enviar_skips_non_firmado(self):
        doc = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=31,
            encf="B010000000001", fecha_emision=date.today(),
            estado=EstadoDocumento.BORRADOR,
        )
        resp = self.client.post("/api/documentos/batch-enviar/", {
            "documento_ids": [doc.pk],
            "token": "dgii-test-token",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_202_ACCEPTED)
        self.assertIn("task_id", resp.data)
        self.assertEqual(resp.data["total_docs"], 0)


class WebhookModelTests(TestCase):
    def test_matches_event(self):
        t = Tenant.objects.create(rnc="101", razon_social="T")
        wh = WebhookSubscription.objects.create(
            tenant=t, url="https://example.com/h", events=["aceptado", "rechazado"],
        )
        self.assertTrue(wh.matches_event("aceptado"))
        self.assertTrue(wh.matches_event("rechazado"))
        self.assertFalse(wh.matches_event("enviado"))

    def test_sign_payload(self):
        t = Tenant.objects.create(rnc="101", razon_social="T")
        wh = WebhookSubscription.objects.create(
            tenant=t, url="https://example.com/h",
            events=["aceptado"], secret="super_secret",
        )
        sig = wh.sign_payload(b'{"test": true}')
        self.assertIsInstance(sig, str)
        self.assertEqual(len(sig), 64)

    def test_sign_payload_no_secret(self):
        t = Tenant.objects.create(rnc="101", razon_social="T")
        wh = WebhookSubscription.objects.create(
            tenant=t, url="https://example.com/h",
            events=["aceptado"], secret="",
        )
        self.assertEqual(wh.sign_payload(b"test"), "")

    def test_str(self):
        t = Tenant.objects.create(rnc="101", razon_social="T")
        wh = WebhookSubscription.objects.create(
            tenant=t, url="https://example.com/h",
            events=["aceptado", "rechazado"],
        )
        s = str(wh)
        self.assertIn("example.com", s)
        self.assertIn("aceptado", s)
