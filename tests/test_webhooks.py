"""
Tests para dispatch de webhooks.

Cubre:
- dispatch_webhooks: envío de POST a URLs suscritas con HMAC-SHA256
- Integración con views: dispatch automático tras cambios de estado
- Filtros por evento, webhooks inactivos, secrets
"""
import hashlib
import hmac
import json
from datetime import date
from unittest.mock import MagicMock, patch

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from ecf_api.webhooks import _build_payload, dispatch_webhooks
from ecf_api.idempotency import clear_all
from ecf_data.models import (
    DocumentoECF,
    EstadoDocumento,
    RolChoices,
    Tenant,
    UserProfile,
    WebhookSubscription,
)


def _create_doc(tenant, encf="B010000000001", estado=EstadoDocumento.FIRMADO, xml_signed=b"<ECF/>"):
    return DocumentoECF.objects.create(
        tenant=tenant, tipo_documento=31, encf=encf,
        fecha_emision=date.today(), estado=estado, xml_signed=xml_signed,
    )


class BuildPayloadTests(TestCase):
    def test_payload_structure(self):
        t = Tenant.objects.create(rnc="101234567", razon_social="T")
        doc = _create_doc(t)
        payload = _build_payload(doc, "enviado")
        self.assertEqual(payload["event"], "enviado")
        self.assertEqual(payload["documento"]["encf"], "B010000000001")
        self.assertEqual(payload["documento"]["rnc_emisor"], "101234567")
        self.assertIn("dgii_response", payload)


class DispatchWebhooksTests(TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(rnc="101234567", razon_social="T")

    @patch("ecf_api.webhooks.httpx.Client")
    def test_dispatch_to_matching_subscriber(self, MockClient):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_client = MagicMock()
        mock_client.post.return_value = mock_resp
        mock_client.__enter__ = MagicMock(return_value=mock_client)
        mock_client.__exit__ = MagicMock(return_value=False)
        MockClient.return_value = mock_client

        WebhookSubscription.objects.create(
            tenant=self.tenant, url="https://example.com/hook",
            events=["enviado"], secret="",
        )
        doc = _create_doc(self.tenant)
        results = dispatch_webhooks(doc, "enviado")

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["status"], 200)
        mock_client.post.assert_called_once()
        call_args = mock_client.post.call_args
        self.assertEqual(call_args[0][0], "https://example.com/hook")

    @patch("ecf_api.webhooks.httpx.Client")
    def test_no_dispatch_for_non_matching_event(self, MockClient):
        mock_client = MagicMock()
        mock_client.__enter__ = MagicMock(return_value=mock_client)
        mock_client.__exit__ = MagicMock(return_value=False)
        MockClient.return_value = mock_client

        WebhookSubscription.objects.create(
            tenant=self.tenant, url="https://example.com/hook",
            events=["aceptado"],
        )
        doc = _create_doc(self.tenant)
        results = dispatch_webhooks(doc, "enviado")

        self.assertEqual(len(results), 0)
        mock_client.post.assert_not_called()

    @patch("ecf_api.webhooks.httpx.Client")
    def test_no_dispatch_for_inactive_webhook(self, MockClient):
        mock_client = MagicMock()
        mock_client.__enter__ = MagicMock(return_value=mock_client)
        mock_client.__exit__ = MagicMock(return_value=False)
        MockClient.return_value = mock_client

        WebhookSubscription.objects.create(
            tenant=self.tenant, url="https://example.com/hook",
            events=["enviado"], activo=False,
        )
        doc = _create_doc(self.tenant)
        results = dispatch_webhooks(doc, "enviado")

        self.assertEqual(len(results), 0)

    @patch("ecf_api.webhooks.httpx.Client")
    def test_dispatch_with_secret_sends_hmac_header(self, MockClient):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_client = MagicMock()
        mock_client.post.return_value = mock_resp
        mock_client.__enter__ = MagicMock(return_value=mock_client)
        mock_client.__exit__ = MagicMock(return_value=False)
        MockClient.return_value = mock_client

        secret = "my_secret_key"
        WebhookSubscription.objects.create(
            tenant=self.tenant, url="https://example.com/hook",
            events=["enviado"], secret=secret,
        )
        doc = _create_doc(self.tenant)
        dispatch_webhooks(doc, "enviado")

        call_kwargs = mock_client.post.call_args
        headers = call_kwargs[1]["headers"] if "headers" in call_kwargs[1] else call_kwargs.kwargs.get("headers", {})
        self.assertIn("X-Webhook-Signature", headers)

        payload_bytes = call_kwargs[1].get("content") or call_kwargs.kwargs.get("content")
        expected_sig = hmac.new(secret.encode(), payload_bytes, hashlib.sha256).hexdigest()
        self.assertEqual(headers["X-Webhook-Signature"], expected_sig)

    @patch("ecf_api.webhooks.httpx.Client")
    def test_dispatch_multiple_subscribers(self, MockClient):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_client = MagicMock()
        mock_client.post.return_value = mock_resp
        mock_client.__enter__ = MagicMock(return_value=mock_client)
        mock_client.__exit__ = MagicMock(return_value=False)
        MockClient.return_value = mock_client

        WebhookSubscription.objects.create(
            tenant=self.tenant, url="https://a.com/hook", events=["enviado"],
        )
        WebhookSubscription.objects.create(
            tenant=self.tenant, url="https://b.com/hook", events=["enviado"],
        )
        doc = _create_doc(self.tenant)
        results = dispatch_webhooks(doc, "enviado")

        self.assertEqual(len(results), 2)
        self.assertEqual(mock_client.post.call_count, 2)

    @patch("ecf_api.webhooks.httpx.Client")
    def test_dispatch_timeout_handled(self, MockClient):
        import httpx as httpx_mod
        mock_client = MagicMock()
        mock_client.post.side_effect = httpx_mod.TimeoutException("timeout")
        mock_client.__enter__ = MagicMock(return_value=mock_client)
        mock_client.__exit__ = MagicMock(return_value=False)
        MockClient.return_value = mock_client

        WebhookSubscription.objects.create(
            tenant=self.tenant, url="https://example.com/hook",
            events=["enviado"],
        )
        doc = _create_doc(self.tenant)
        results = dispatch_webhooks(doc, "enviado")

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["error"], "timeout")

    @patch("ecf_api.webhooks.httpx.Client")
    def test_dispatch_exception_handled(self, MockClient):
        mock_client = MagicMock()
        mock_client.post.side_effect = ConnectionError("connection refused")
        mock_client.__enter__ = MagicMock(return_value=mock_client)
        mock_client.__exit__ = MagicMock(return_value=False)
        MockClient.return_value = mock_client

        WebhookSubscription.objects.create(
            tenant=self.tenant, url="https://example.com/hook",
            events=["enviado"],
        )
        doc = _create_doc(self.tenant)
        results = dispatch_webhooks(doc, "enviado")

        self.assertEqual(len(results), 1)
        self.assertIn("connection refused", results[0]["error"])

    @patch("ecf_api.webhooks.httpx.Client")
    def test_dispatch_only_subscribes_to_tenant(self, MockClient):
        mock_client = MagicMock()
        mock_client.__enter__ = MagicMock(return_value=mock_client)
        mock_client.__exit__ = MagicMock(return_value=False)
        MockClient.return_value = mock_client

        t2 = Tenant.objects.create(rnc="200000001", razon_social="Other")
        WebhookSubscription.objects.create(
            tenant=self.tenant, url="https://a.com/hook", events=["enviado"],
        )
        WebhookSubscription.objects.create(
            tenant=t2, url="https://b.com/hook", events=["enviado"],
        )
        doc = _create_doc(self.tenant)
        results = dispatch_webhooks(doc, "enviado")

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["url"], "https://a.com/hook")

    @patch("ecf_api.webhooks.httpx.Client")
    def test_dispatch_http_error_recorded(self, MockClient):
        mock_resp = MagicMock()
        mock_resp.status_code = 500
        mock_client = MagicMock()
        mock_client.post.return_value = mock_resp
        mock_client.__enter__ = MagicMock(return_value=mock_client)
        mock_client.__exit__ = MagicMock(return_value=False)
        MockClient.return_value = mock_client

        WebhookSubscription.objects.create(
            tenant=self.tenant, url="https://example.com/hook",
            events=["enviado"],
        )
        doc = _create_doc(self.tenant)
        results = dispatch_webhooks(doc, "enviado")

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["status"], 500)
        self.assertIn("500", results[0]["error"])


class WebhookIntegrationTests(APITestCase):
    """Tests de integración: dispatch automático al cambiar estado vía API."""

    def setUp(self):
        self.user = User.objects.create_user("u", password="p")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.tenant = Tenant.objects.create(rnc="101234567", razon_social="Test")
        UserProfile.objects.create(user=self.user, tenant=self.tenant, rol=RolChoices.EMISOR)
        clear_all()

    @patch("ecf_api.webhooks.httpx.Client")
    def test_enviar_triggers_webhook(self, MockClient):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_client = MagicMock()
        mock_client.post.return_value = mock_resp
        mock_client.__enter__ = MagicMock(return_value=mock_client)
        mock_client.__exit__ = MagicMock(return_value=False)
        MockClient.return_value = mock_client

        WebhookSubscription.objects.create(
            tenant=self.tenant, url="https://example.com/hook",
            events=["enviado"],
        )
        doc = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=31,
            encf="B010000000001", fecha_emision=date.today(),
            xml_signed=b"<ECF/>", estado=EstadoDocumento.FIRMADO,
        )
        with patch("ecf_dgii_client.client.submit_ecf") as mock_submit:
            mock_submit.return_value = {"trackId": "TRK-001"}
            self.client.post(f"/api/documentos/{doc.pk}/enviar/", {
                "token": "dgii-test",
            }, format="json")

        mock_client.post.assert_called_once()

    @patch("ecf_api.webhooks.httpx.Client")
    def test_aceptar_triggers_webhook(self, MockClient):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_client = MagicMock()
        mock_client.post.return_value = mock_resp
        mock_client.__enter__ = MagicMock(return_value=mock_client)
        mock_client.__exit__ = MagicMock(return_value=False)
        MockClient.return_value = mock_client

        WebhookSubscription.objects.create(
            tenant=self.tenant, url="https://example.com/hook",
            events=["aceptado"],
        )
        doc = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=31,
            encf="B010000000001", fecha_emision=date.today(),
            estado=EstadoDocumento.ENVIADO, track_id="TRK-001",
        )
        self.client.post(f"/api/documentos/{doc.pk}/aceptar/", format="json")

        mock_client.post.assert_called_once()
        call_args = mock_client.post.call_args
        payload = json.loads(call_args[1]["content"])
        self.assertEqual(payload["event"], "aceptado")

    @patch("ecf_api.webhooks.httpx.Client")
    def test_rechazar_triggers_webhook(self, MockClient):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_client = MagicMock()
        mock_client.post.return_value = mock_resp
        mock_client.__enter__ = MagicMock(return_value=mock_client)
        mock_client.__exit__ = MagicMock(return_value=False)
        MockClient.return_value = mock_client

        WebhookSubscription.objects.create(
            tenant=self.tenant, url="https://example.com/hook",
            events=["rechazado"],
        )
        doc = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=31,
            encf="B010000000001", fecha_emision=date.today(),
            estado=EstadoDocumento.ENVIADO, track_id="TRK-001",
        )
        self.client.post(f"/api/documentos/{doc.pk}/rechazar/", format="json")

        mock_client.post.assert_called_once()
        call_args = mock_client.post.call_args
        payload = json.loads(call_args[1]["content"])
        self.assertEqual(payload["event"], "rechazado")
