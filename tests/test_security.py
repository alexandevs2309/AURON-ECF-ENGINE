"""
Tests de seguridad — Aislamiento de tenant (IDOR) y exposición de secretos.

CRÍTICO 2: Cross-tenant IDOR — Un usuario del Tenant A no puede acceder
a objetos del Tenant B ni por listado ni por acceso directo a su ID.

CRÍTICO 3: Webhook secret exposure — El campo `secret` NUNCA debe aparecer
en respuestas GET de la API (write_only=True en serializer).
"""
from datetime import date, timedelta

from django.contrib.auth.models import User
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from ecf_data.models import (
    CertificadoDigital,
    DocumentoECF,
    EstadoDocumento,
    SecuenciaNCF,
    Tenant,
    UserProfile,
    WebhookSubscription,
    encrypt_bytes,
    encrypt_text,
)


class CrossTenantIDORDocumentsTests(APITestCase):
    """CRÍTICO 2: Un usuario del Tenant A no puede acceder a documentos del Tenant B."""

    def setUp(self):
        # Tenant A — "nuestro" tenant
        self.tenant_a = Tenant.objects.create(
            rnc="101111111", razon_social="Tenant A",
        )
        self.user_a = User.objects.create_user("user_a", password="pass_a")
        self.profile_a = UserProfile.objects.create(
            user=self.user_a, tenant=self.tenant_a, rol="admin",
        )

        # Tenant B — "otro" tenant
        self.tenant_b = Tenant.objects.create(
            rnc="200222222", razon_social="Tenant B",
        )
        self.user_b = User.objects.create_user("user_b", password="pass_b")
        self.profile_b = UserProfile.objects.create(
            user=self.user_b, tenant=self.tenant_b, rol="admin",
        )

        # Create doc in Tenant B
        self.doc_b = DocumentoECF.objects.create(
            tenant=self.tenant_b, tipo_documento=31,
            encf="B010000000001", fecha_emision=date.today(),
            estado=EstadoDocumento.BORRADOR,
        )

        # Create doc in Tenant A
        self.doc_a = DocumentoECF.objects.create(
            tenant=self.tenant_a, tipo_documento=31,
            encf="B010000000002", fecha_emision=date.today(),
            estado=EstadoDocumento.BORRADOR,
        )

    def test_user_a_cannot_see_tenant_b_documents_in_list(self):
        """Tenant A should NOT see Tenant B's documents in list."""
        self.client = APIClient()
        self.client.force_authenticate(user=self.user_a)
        resp = self.client.get("/api/documentos/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["count"], 1)
        self.assertEqual(resp.data["results"][0]["id"], self.doc_a.pk)

    def test_user_a_cannot_access_tenant_b_doc_by_id(self):
        """Tenant A should get 404 when accessing Tenant B's doc by ID."""
        self.client = APIClient()
        self.client.force_authenticate(user=self.user_a)
        resp = self.client.get(f"/api/documentos/{self.doc_b.pk}/")
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_user_a_cannot_update_tenant_b_doc(self):
        """Tenant A should get 404 when trying to update Tenant B's doc."""
        self.client = APIClient()
        self.client.force_authenticate(user=self.user_a)
        resp = self.client.patch(
            f"/api/documentos/{self.doc_b.pk}/",
            {"encf": "HACKED"},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_user_a_cannot_delete_tenant_b_doc(self):
        """Tenant A should get 404 when trying to delete Tenant B's doc."""
        self.client = APIClient()
        self.client.force_authenticate(user=self.user_a)
        resp = self.client.delete(f"/api/documentos/{self.doc_b.pk}/")
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_user_b_sees_own_documents(self):
        """Tenant B should only see their own documents."""
        self.client = APIClient()
        self.client.force_authenticate(user=self.user_b)
        resp = self.client.get("/api/documentos/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["count"], 1)
        self.assertEqual(resp.data["results"][0]["id"], self.doc_b.pk)


class CrossTenantIDORSecuenciasTests(APITestCase):
    """CRÍTICO 2: Aislamiento de secuencias NCF entre tenants."""

    def setUp(self):
        self.tenant_a = Tenant.objects.create(rnc="101111111", razon_social="Tenant A")
        self.user_a = User.objects.create_user("user_a", password="pass_a")
        UserProfile.objects.create(user=self.user_a, tenant=self.tenant_a, rol="admin")

        self.tenant_b = Tenant.objects.create(rnc="200222222", razon_social="Tenant B")
        self.user_b = User.objects.create_user("user_b", password="pass_b")
        UserProfile.objects.create(user=self.user_b, tenant=self.tenant_b, rol="admin")

        self.secuencia_b = SecuenciaNCF.objects.create(
            tenant=self.tenant_b, tipo_documento=31,
            rango_inicio=1, rango_fin=100, proximo_numero=1,
            fecha_vencimiento=date.today() + timedelta(days=365),
        )
        self.secuencia_a = SecuenciaNCF.objects.create(
            tenant=self.tenant_a, tipo_documento=32,
            rango_inicio=1, rango_fin=50, proximo_numero=1,
            fecha_vencimiento=date.today() + timedelta(days=365),
        )

    def test_user_a_cannot_see_tenant_b_secuencias(self):
        self.client = APIClient()
        self.client.force_authenticate(user=self.user_a)
        resp = self.client.get("/api/secuencias/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["count"], 1)
        self.assertEqual(resp.data["results"][0]["id"], self.secuencia_a.pk)

    def test_user_a_cannot_access_tenant_b_secuencia_by_id(self):
        self.client = APIClient()
        self.client.force_authenticate(user=self.user_a)
        resp = self.client.get(f"/api/secuencias/{self.secuencia_b.pk}/")
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_user_a_cannot_reservar_tenant_b_secuencia(self):
        self.client = APIClient()
        self.client.force_authenticate(user=self.user_a)
        resp = self.client.post(f"/api/secuencias/{self.secuencia_b.pk}/reservar/")
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)


class CrossTenantIDORCertificadosTests(APITestCase):
    """CRÍTICO 2: Aislamiento de certificados entre tenants."""

    def setUp(self):
        self.tenant_a = Tenant.objects.create(rnc="101111111", razon_social="Tenant A")
        self.user_a = User.objects.create_user("user_a", password="pass_a")
        UserProfile.objects.create(user=self.user_a, tenant=self.tenant_a, rol="admin")

        self.tenant_b = Tenant.objects.create(rnc="200222222", razon_social="Tenant B")
        self.user_b = User.objects.create_user("user_b", password="pass_b")
        UserProfile.objects.create(user=self.user_b, tenant=self.tenant_b, rol="admin")

        self.cert_b = CertificadoDigital.objects.create(
            tenant=self.tenant_b,
            certificado_cifrado=encrypt_bytes(b"fake_b"),
            password_cifrado=encrypt_text("pass_b"),
            fecha_activacion=timezone.now(),
            fecha_vencimiento=timezone.now() + timedelta(days=365),
        )

    def test_user_a_cannot_see_tenant_b_certificados(self):
        self.client = APIClient()
        self.client.force_authenticate(user=self.user_a)
        resp = self.client.get("/api/certificados/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["count"], 0)

    def test_user_a_cannot_access_tenant_b_cert_by_id(self):
        self.client = APIClient()
        self.client.force_authenticate(user=self.user_a)
        resp = self.client.get(f"/api/certificados/{self.cert_b.pk}/")
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)


class CrossTenantIDORWebhooksTests(APITestCase):
    """CRÍTICO 2: Aislamiento de webhooks entre tenants."""

    def setUp(self):
        self.tenant_a = Tenant.objects.create(rnc="101111111", razon_social="Tenant A")
        self.user_a = User.objects.create_user("user_a", password="pass_a")
        UserProfile.objects.create(user=self.user_a, tenant=self.tenant_a, rol="admin")

        self.tenant_b = Tenant.objects.create(rnc="200222222", razon_social="Tenant B")
        self.user_b = User.objects.create_user("user_b", password="pass_b")
        UserProfile.objects.create(user=self.user_b, tenant=self.tenant_b, rol="admin")

        self.webhook_b = WebhookSubscription.objects.create(
            tenant=self.tenant_b, url="https://b.example.com/hook",
            events=["enviado"], secret="secret_b",
        )

    def test_user_a_cannot_see_tenant_b_webhooks(self):
        self.client = APIClient()
        self.client.force_authenticate(user=self.user_a)
        resp = self.client.get("/api/webhooks/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["count"], 0)

    def test_user_a_cannot_access_tenant_b_webhook_by_id(self):
        self.client = APIClient()
        self.client.force_authenticate(user=self.user_a)
        resp = self.client.get(f"/api/webhooks/{self.webhook_b.pk}/")
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)


class CrossTenantIDORExportTests(APITestCase):
    """CRÍTICO 2: Aislamiento de export entre tenants."""

    def setUp(self):
        self.tenant_a = Tenant.objects.create(rnc="101111111", razon_social="Tenant A")
        self.user_a = User.objects.create_user("user_a", password="pass_a")
        UserProfile.objects.create(user=self.user_a, tenant=self.tenant_a, rol="admin")

        self.tenant_b = Tenant.objects.create(rnc="200222222", razon_social="Tenant B")
        self.user_b = User.objects.create_user("user_b", password="pass_b")
        UserProfile.objects.create(user=self.user_b, tenant=self.tenant_b, rol="admin")

        self.doc_b = DocumentoECF.objects.create(
            tenant=self.tenant_b, tipo_documento=31,
            encf="B010000000001", fecha_emision=date.today(),
            xml_signed=b"<ECF>test</ECF>",
        )

    def test_user_a_cannot_export_tenant_b_doc(self):
        self.client = APIClient()
        self.client.force_authenticate(user=self.user_a)
        resp = self.client.get(f"/api/export/{self.doc_b.pk}/")
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_user_a_cannot_see_tenant_b_historial(self):
        self.client = APIClient()
        self.client.force_authenticate(user=self.user_a)
        resp = self.client.get(f"/api/export/historial/{self.tenant_b.pk}/")
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)


class SuperuserBypassReadOnlyTests(APITestCase):
    """Superusers bypass tenant isolation for reads only."""

    def setUp(self):
        self.tenant_a = Tenant.objects.create(rnc="101111111", razon_social="Tenant A")
        self.user_a = User.objects.create_user("user_a", password="pass_a")
        UserProfile.objects.create(user=self.user_a, tenant=self.tenant_a, rol="admin")

        self.tenant_b = Tenant.objects.create(rnc="200222222", razon_social="Tenant B")
        self.superuser = User.objects.create_superuser("superadmin", password="superpass")
        UserProfile.objects.create(user=self.superuser, tenant=self.tenant_a, rol="admin")

        self.doc_a = DocumentoECF.objects.create(
            tenant=self.tenant_a, tipo_documento=31,
            encf="B010000000001", fecha_emision=date.today(),
        )
        self.doc_b = DocumentoECF.objects.create(
            tenant=self.tenant_b, tipo_documento=31,
            encf="B010000000002", fecha_emision=date.today(),
        )

    def test_superuser_sees_all_tenants_in_list(self):
        self.client = APIClient()
        self.client.force_authenticate(user=self.superuser)
        resp = self.client.get("/api/documentos/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["count"], 2)

    def test_superuser_can_read_any_doc_by_id(self):
        self.client = APIClient()
        self.client.force_authenticate(user=self.superuser)
        resp = self.client.get(f"/api/documentos/{self.doc_b.pk}/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

    def test_superuser_cannot_write_to_other_tenant(self):
        """Even superusers can't write to another tenant's objects."""
        self.client = APIClient()
        self.client.force_authenticate(user=self.superuser)
        resp = self.client.patch(
            f"/api/documentos/{self.doc_b.pk}/",
            {"encf": "HACKED"},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)


class WebhookSecretExposureTests(APITestCase):
    """CRÍTICO 3: El campo `secret` NUNCA debe aparecer en respuestas GET."""

    def setUp(self):
        self.tenant = Tenant.objects.create(rnc="101234567", razon_social="Test")
        self.user = User.objects.create_user("u", password="p")
        UserProfile.objects.create(user=self.user, tenant=self.tenant, rol="admin")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.webhook = WebhookSubscription.objects.create(
            tenant=self.tenant, url="https://example.com/hook",
            events=["enviado", "aceptado"], secret="my_super_secret_key_123",
        )

    def test_secret_not_in_list_response(self):
        resp = self.client.get("/api/webhooks/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        wh_data = resp.data["results"][0]
        self.assertNotIn("secret", wh_data)

    def test_secret_not_in_detail_response(self):
        resp = self.client.get(f"/api/webhooks/{self.webhook.pk}/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertNotIn("secret", resp.data)

    def test_secret_write_only_on_create(self):
        """Secret is accepted on create but not returned."""
        resp = self.client.post("/api/webhooks/", {
            "tenant": self.tenant.pk,
            "url": "https://new.example.com/hook",
            "events": ["rechazado"],
            "secret": "new_secret_123",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertNotIn("secret", resp.data)
        # Verify it's actually stored
        wh = WebhookSubscription.objects.get(pk=resp.data["id"])
        self.assertEqual(wh.secret, "new_secret_123")

    def test_secret_not_in_update_response(self):
        resp = self.client.patch(
            f"/api/webhooks/{self.webhook.pk}/",
            {"secret": "updated_secret"},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertNotIn("secret", resp.data)


class NoRoleTests(APITestCase):
    """Usuarios sin UserProfile no pueden acceder a la API."""

    def setUp(self):
        self.user = User.objects.create_user("no_profile", password="p")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def test_user_without_profile_gets_403(self):
        resp = self.client.get("/api/documentos/")
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_user_without_profile_on_build_gets_403(self):
        resp = self.client.post("/api/build/32/", {}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)


class ConsultaRoleTests(APITestCase):
    """Rol 'consulta' solo puede leer, no escribir."""

    def setUp(self):
        self.tenant = Tenant.objects.create(rnc="101234567", razon_social="Test")
        self.user = User.objects.create_user("consulta_user", password="p")
        UserProfile.objects.create(user=self.user, tenant=self.tenant, rol="consulta")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def test_consulta_can_list_documentos(self):
        resp = self.client.get("/api/documentos/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

    def test_consulta_cannot_create_documento(self):
        resp = self.client.post("/api/documentos/", {
            "tenant": self.tenant.pk,
            "tipo_documento": 32,
            "encf": "B010000000001",
            "fecha_emision": date.today().isoformat(),
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_consulta_cannot_create_secuencia(self):
        resp = self.client.post("/api/secuencias/", {
            "tenant": self.tenant.pk,
            "tipo_documento": 31,
            "rango_inicio": 1,
            "rango_fin": 100,
            "proximo_numero": 1,
            "fecha_vencimiento": (date.today() + timedelta(days=365)).isoformat(),
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_consulta_cannot_upload_certificado(self):
        resp = self.client.post("/api/certificados/", {
            "tenant": self.tenant.pk,
            "certificado_p12_b64": "dGVzdA==",
            "password": "pass",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)
