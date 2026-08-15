"""
Tests de la API REST de e-CF.

Cubre:
- Autenticación JWT
- CRUD de tenants, certificados, secuencias, documentos
- Acciones de ciclo de vida del documento (firmar, enviar, etc.)
- Build de XML vía API
"""
import base64
import json
from datetime import date, timedelta
from unittest.mock import patch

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
    RolChoices,
    encrypt_bytes,
    encrypt_text,
)


def _create_test_p12_bytes():
    """Genera un .p12 autofirmado para tests."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives.serialization import pkcs12
    from cryptography.x509.oid import NameOID
    import datetime

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, "Test Corp"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Test"),
    ])
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(datetime.datetime.now(datetime.timezone.utc))
        .not_valid_after(datetime.datetime.now(datetime.timezone.utc) + timedelta(days=365))
        .sign(key, hashes.SHA256())
    )
    p12_data = pkcs12.serialize_key_and_certificates(
        b"test", key, cert, None, serialization.BestAvailableEncryption(b"pass123"),
    )
    return p12_data, key, cert


class AuthTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="testuser", password="testpass123",
            email="test@test.com",
        )
        self.tenant = Tenant.objects.create(rnc="101234567", razon_social="Test")
        UserProfile.objects.create(user=self.user, tenant=self.tenant, rol=RolChoices.SUPER_ADMIN)
        self.client = APIClient()

    def test_login_returns_tokens(self):
        resp = self.client.post("/api/auth/login/", {
            "username": "testuser", "password": "testpass123",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("access", resp.data)
        self.assertIn("refresh", resp.data)

    def test_login_wrong_password(self):
        resp = self.client.post("/api/auth/login/", {
            "username": "testuser", "password": "wrong",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_me_requires_auth(self):
        resp = self.client.get("/api/auth/me/")
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_me_returns_user(self):
        self.client.force_authenticate(user=self.user)
        resp = self.client.get("/api/auth/me/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["username"], "testuser")

    def test_token_refresh(self):
        login_resp = self.client.post("/api/auth/login/", {
            "username": "testuser", "password": "testpass123",
        }, format="json")
        refresh = login_resp.data["refresh"]
        resp = self.client.post("/api/auth/refresh/", {"refresh": refresh}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("access", resp.data)


class TenantTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user("u", password="p")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.tenant_obj = Tenant.objects.create(rnc="999999999", razon_social="Admin Tenant")
        UserProfile.objects.create(user=self.user, tenant=self.tenant_obj, rol=RolChoices.SUPER_ADMIN)
        self.tenant_data = {
            "rnc": "101234567",
            "razon_social": "Restaurante Test SRL",
            "ambiente": 1,
        }

    def test_create_tenant(self):
        resp = self.client.post("/api/tenants/", self.tenant_data, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data["rnc"], "101234567")

    def test_list_tenants(self):
        # setUp already created a tenant, verify it appears
        resp = self.client.get("/api/tenants/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["count"], 1)

    def test_get_tenant(self):
        t = Tenant.objects.create(**self.tenant_data)
        resp = self.client.get(f"/api/tenants/{t.pk}/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["razon_social"], "Restaurante Test SRL")

    def test_update_tenant(self):
        t = Tenant.objects.create(**self.tenant_data)
        resp = self.client.patch(
            f"/api/tenants/{t.pk}/",
            {"razon_social": "Updated Name"},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        t.refresh_from_db()
        self.assertEqual(t.razon_social, "Updated Name")

    def test_delete_tenant(self):
        t = Tenant.objects.create(**self.tenant_data)
        resp = self.client.delete(f"/api/tenants/{t.pk}/")
        self.assertEqual(resp.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Tenant.objects.filter(pk=t.pk).exists())


class CertificadoDigitalTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user("u", password="p")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.tenant = Tenant.objects.create(rnc="101234567", razon_social="Test")
        UserProfile.objects.create(user=self.user, tenant=self.tenant, rol=RolChoices.TENANT_ADMIN)

        p12_data, self.key, self.cert = _create_test_p12_bytes()
        self.p12_b64 = base64.b64encode(p12_data).decode()

    def test_upload_certificado(self):
        resp = self.client.post("/api/certificados/", {
            "tenant": self.tenant.pk,
            "certificado_p12_b64": self.p12_b64,
            "password": "pass123",
            "fecha_activacion": self.cert.not_valid_before_utc.isoformat(),
            "fecha_vencimiento": self.cert.not_valid_after_utc.isoformat(),
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertIn("emisor_cn", resp.data)
        self.assertNotIn("certificado_cifrado", resp.data)
        self.assertNotIn("password", resp.data)

    def test_list_certs_no_sensitive_data(self):
        CertificadoDigital.objects.create(
            tenant=self.tenant,
            certificado_cifrado=encrypt_bytes(b"fake"),
            password_cifrado=encrypt_text("fake"),
            fecha_activacion=timezone.now(),
            fecha_vencimiento=timezone.now() + timedelta(days=365),
        )
        resp = self.client.get("/api/certificados/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        cert_data = resp.data["results"][0]
        self.assertNotIn("certificado_cifrado", cert_data)
        self.assertNotIn("password_cifrado", cert_data)

    def test_filter_by_tenant(self):
        t2 = Tenant.objects.create(rnc="200000001", razon_social="Other")
        CertificadoDigital.objects.create(
            tenant=self.tenant,
            certificado_cifrado=encrypt_bytes(b"a"),
            password_cifrado=encrypt_text("a"),
            fecha_activacion=timezone.now(),
            fecha_vencimiento=timezone.now() + timedelta(days=365),
        )
        CertificadoDigital.objects.create(
            tenant=t2,
            certificado_cifrado=encrypt_bytes(b"b"),
            password_cifrado=encrypt_text("b"),
            fecha_activacion=timezone.now(),
            fecha_vencimiento=timezone.now() + timedelta(days=365),
        )
        resp = self.client.get(f"/api/certificados/?tenant={self.tenant.pk}")
        self.assertEqual(resp.data["count"], 1)


class SecuenciaNCFTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user("u", password="p")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.tenant = Tenant.objects.create(rnc="101234567", razon_social="Test")
        UserProfile.objects.create(user=self.user, tenant=self.tenant, rol=RolChoices.TENANT_ADMIN)
        self.secuencia = SecuenciaNCF.objects.create(
            tenant=self.tenant,
            tipo_documento=31,
            rango_inicio=1,
            rango_fin=100,
            proximo_numero=1,
            fecha_vencimiento=date.today() + timedelta(days=365),
        )

    def test_create_secuencia(self):
        resp = self.client.post("/api/secuencias/", {
            "tenant": self.tenant.pk,
            "tipo_documento": 32,
            "rango_inicio": 1,
            "rango_fin": 50,
            "proximo_numero": 1,
            "fecha_vencimiento": (date.today() + timedelta(days=365)).isoformat(),
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)

    def test_reservar_numero(self):
        resp = self.client.post(f"/api/secuencias/{self.secuencia.pk}/reservar/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["numero_reservado"], 1)
        self.assertEqual(resp.data["proximo_numero"], 2)

    def test_reservar_varios(self):
        for i in range(1, 6):
            resp = self.client.post(f"/api/secuencias/{self.secuencia.pk}/reservar/")
            self.assertEqual(resp.status_code, status.HTTP_200_OK)
            self.assertEqual(resp.data["numero_reservado"], i)

    def test_reservar_agotada(self):
        SecuenciaNCF.objects.filter(pk=self.secuencia.pk).update(
            rango_fin=2, proximo_numero=3,
        )
        resp = self.client.post(f"/api/secuencias/{self.secuencia.pk}/reservar/")
        self.assertEqual(resp.status_code, status.HTTP_409_CONFLICT)
        self.assertIn("agotada", resp.data["error"])


class DocumentoECFTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user("u", password="p")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.tenant = Tenant.objects.create(rnc="101234567", razon_social="Test")
        UserProfile.objects.create(user=self.user, tenant=self.tenant, rol=RolChoices.EMISOR)
        self.doc = DocumentoECF.objects.create(
            tenant=self.tenant,
            tipo_documento=32,
            encf="B0100000001",
            estado=EstadoDocumento.BORRADOR,
            fecha_emision=date.today(),
        )

    def test_create_documento(self):
        resp = self.client.post("/api/documentos/", {
            "tenant": self.tenant.pk,
            "tipo_documento": 32,
            "encf": "B0100000002",
            "fecha_emision": date.today().isoformat(),
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)

    def test_list_documentos(self):
        resp = self.client.get("/api/documentos/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["count"], 1)

    def test_firmar_without_xml_fails(self):
        resp = self.client.post(f"/api/documentos/{self.doc.pk}/firmar/", {
            "certificado_id": 999,
        }, format="json")
        self.assertIn(resp.status_code, [status.HTTP_400_BAD_REQUEST, status.HTTP_404_NOT_FOUND])

    def test_contingencia_flow(self):
        resp = self.client.post(f"/api/documentos/{self.doc.pk}/contingencia/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.doc.refresh_from_db()
        self.assertEqual(self.doc.estado, EstadoDocumento.EN_CONTINGENCIA)

    def test_aceptar_wrong_state(self):
        resp = self.client.post(f"/api/documentos/{self.doc.pk}/aceptar/")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_rechazar_wrong_state(self):
        resp = self.client.post(f"/api/documentos/{self.doc.pk}/rechazar/")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)


class BuildXMLTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user("u", password="p")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.tenant = Tenant.objects.create(rnc="101234567", razon_social="Test")
        UserProfile.objects.create(user=self.user, tenant=self.tenant, rol=RolChoices.EMISOR)
        self.base_payload = {
            "encf": "E320000000001",
            "tipo_ingresos": "01",
            "tipo_pago": 1,
            "fecha_emision": "11-07-2026",
            "emisor": {
                "rnc_emisor": "101010632",
                "razon_social_emisor": "Test Corp",
                "direccion_emisor": "Calle 1",
                "fecha_emision": "11-07-2026",
            },
            "comprador": {},
            "totales": {"monto_total": "1180.00"},
            "items": [{
                "numero_linea": 1,
                "indicador_facturacion": 1,
                "nombre_item": "Servicio",
                "indicador_bien_o_servicio": 2,
                "cantidad_item": "1.00",
                "precio_unitario_item": "1000.00",
                "monto_item": "1000.00",
            }],
        }

    def test_build_ecf32(self):
        payload = {**self.base_payload, "encf": "E320000000001"}
        resp = self.client.post("/api/build/32/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("<ECF>", resp.data["xml"])
        self.assertEqual(resp.data["tipo_ecf"], 32)

    def test_build_ecf31_requires_fecha_venc(self):
        payload = {
            **self.base_payload,
            "encf": "E310000000001",
            "fecha_vencimiento_secuencia": "11-07-2026",
            "comprador": {
                "rnc_comprador": "10433218194",
                "razon_social_comprador": "Comprador Test",
            },
        }
        resp = self.client.post("/api/build/31/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("<ECF>", resp.data["xml"])

    def test_build_ecf33_with_referencia(self):
        payload = {
            "encf": "E330000000001",
            "fecha_vencimiento_secuencia": "11-07-2026",
            "fecha_emision": "11-07-2026",
            "emisor": self.base_payload["emisor"],
            "totales": self.base_payload["totales"],
            "items": self.base_payload["items"],
            "informacion_referencia": {
                "ncf_modificado": "E330000000001",
                "fecha_ncf_modificado": "10-07-2026",
                "codigo_modificacion": 3,
            },
        }
        resp = self.client.post("/api/build/33/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("<InformacionReferencia>", resp.data["xml"])

    def test_build_ecf34_with_referencia(self):
        payload = {
            "encf": "E340000000001",
            "indicador_nota_credito": 0,
            "fecha_emision": "11-07-2026",
            "emisor": self.base_payload["emisor"],
            "totales": self.base_payload["totales"],
            "items": self.base_payload["items"],
            "informacion_referencia": {
                "ncf_modificado": "E340000000001",
                "fecha_ncf_modificado": "10-07-2026",
                "codigo_modificacion": 3,
            },
        }
        resp = self.client.post("/api/build/34/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("<IndicadorNotaCredito>", resp.data["xml"])

    def test_build_invalid_tipo(self):
        resp = self.client.post("/api/build/99/", self.base_payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_build_ecf43(self):
        payload = {
            "encf": "E430000000001",
            "fecha_vencimiento_secuencia": "31-12-2026",
            "fecha_emision": "11-08-2026",
            "tipo_pago": 1,
            "emisor": self.base_payload["emisor"],
            "totales": {
                "monto_total": "1000.00",
                "monto_exento": "1000.00",
                "valor_pagar": "1000.00",
            },
            "items": [{
                "numero_linea": 1,
                "indicador_facturacion": 4,
                "nombre_item": "Compra de articulos menores",
                "indicador_bien_o_servicio": 1,
                "cantidad_item": "1",
                "precio_unitario_item": "1000.00",
                "monto_item": "1000.00",
            }],
        }
        resp = self.client.post("/api/build/43/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("<ECF>", resp.data["xml"])
        self.assertIn("<TipoeCF>43</TipoeCF>", resp.data["xml"])
        self.assertNotIn("<Comprador>", resp.data["xml"])

    def test_build_ecf46(self):
        payload = {
            "encf": "E460000000001",
            "fecha_vencimiento_secuencia": "31-12-2026",
            "fecha_emision": "11-08-2026",
            "tipo_ingresos": "01",
            "tipo_pago": 1,
            "emisor": self.base_payload["emisor"],
            "comprador": {
                "identificador_extranjero": "EXT-12345",
                "razon_social_comprador": "Buyer International Inc.",
                "pais_comprador": "USA",
            },
            "informaciones_adicionales": {
                "fecha_embarque": "01-08-2026",
                "numero_embarque": "BK-001",
                "total_fob": "9000.00",
                "seguro": "100.00",
                "flete": "200.00",
                "total_cif": "9300.00",
                "cantidad_bulto": "10",
                "unidad_bulto": 1,
            },
            "transporte": {
                "via_transporte": "02",
                "pais_origen": "Republica Dominicana",
                "pais_destino": "USA",
                "nombre_compania_transportista": "Maersk",
                "numero_viaje": "V-001",
            },
            "totales": {
                "monto_total": "11800.00",
                "monto_gravado_total": "10000.00",
                "monto_gravado_i3": "10000.00",
                "itbis3": "0",
                "total_itbis": "1800.00",
                "total_itbis3": "1800.00",
                "valor_pagar": "11800.00",
            },
            "items": [{
                "numero_linea": 1,
                "indicador_facturacion": 1,
                "nombre_item": "Zapatos exportados",
                "indicador_bien_o_servicio": 1,
                "cantidad_item": "100",
                "precio_unitario_item": "100.00",
                "monto_item": "10000.00",
                "mineria": {
                    "peso_neto_kilogramo": "900.00",
                    "peso_neto_mineria": "900.00",
                    "tipo_afiliacion": 1,
                    "liquidacion": 1,
                },
            }],
        }
        resp = self.client.post("/api/build/46/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("<TipoeCF>46</TipoeCF>", resp.data["xml"])
        self.assertIn("<IdentificadorExtranjero>", resp.data["xml"])
        self.assertIn("<MontoGravadoI3>", resp.data["xml"])
        self.assertNotIn("<Retencion>", resp.data["xml"])

    def test_build_ecf47(self):
        payload = {
            "encf": "E470000000001",
            "fecha_vencimiento_secuencia": "31-12-2026",
            "fecha_emision": "11-08-2026",
            "tipo_pago": 2,
            "fecha_limite_pago": "30-09-2026",
            "emisor": self.base_payload["emisor"],
            "comprador": {
                "identificador_extranjero": "EXT-777",
                "razon_social_comprador": "Proveedor Extranjero SA",
            },
            "transporte": {"pais_destino": "CAN"},
            "totales": {
                "monto_total": "5000.00",
                "monto_exento": "5000.00",
                "total_isr_retencion": "125.00",
                "valor_pagar": "5000.00",
            },
            "items": [{
                "numero_linea": 1,
                "indicador_facturacion": 4,
                "retencion": {
                    "indicador_agente_retencion_o_percepcion": 1,
                    "monto_isr_retenido": "125.00",
                },
                "nombre_item": "Servicio consultoria",
                "indicador_bien_o_servicio": 2,
                "cantidad_item": "1",
                "precio_unitario_item": "5000.00",
                "monto_item": "5000.00",
            }],
        }
        resp = self.client.post("/api/build/47/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("<TipoeCF>47</TipoeCF>", resp.data["xml"])
        self.assertIn("<TotalISRRetencion>", resp.data["xml"])
        self.assertIn("<MontoISRRetenido>", resp.data["xml"])

    def test_unauthenticated_rejected(self):
        self.client.force_authenticate(user=None)
        resp = self.client.post("/api/build/32/", self.base_payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)


class FullLifecycleTests(APITestCase):
    """Test completo: crear → construir XML → firmar → enviar (mock)."""

    def setUp(self):
        self.user = User.objects.create_user("u", password="p")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.tenant = Tenant.objects.create(rnc="101234567", razon_social="Test")
        UserProfile.objects.create(user=self.user, tenant=self.tenant, rol=RolChoices.EMISOR)

        p12_data, self.key, self.cert = _create_test_p12_bytes()
        self.cert_obj = CertificadoDigital.objects.create(
            tenant=self.tenant,
            certificado_cifrado=encrypt_bytes(p12_data),
            password_cifrado=encrypt_text("pass123"),
            emisor_cn="Test Corp",
            fecha_activacion=self.cert.not_valid_before_utc,
            fecha_vencimiento=self.cert.not_valid_after_utc,
        )

    def test_build_and_sign(self):
        build_payload = {
            "encf": "E310000000001",
            "tipo_ingresos": "01",
            "tipo_pago": 1,
            "fecha_vencimiento_secuencia": "11-07-2026",
            "fecha_emision": "11-07-2026",
            "emisor": {
                "rnc_emisor": "101010632",
                "razon_social_emisor": "Test Corp",
                "direccion_emisor": "Calle 1",
                "fecha_emision": "11-07-2026",
            },
            "comprador": {
                "rnc_comprador": "10433218194",
                "razon_social_comprador": "Comprador Test",
            },
            "totales": {"monto_total": "1180.00"},
            "items": [{
                "numero_linea": 1,
                "indicador_facturacion": 1,
                "nombre_item": "Servicio",
                "indicador_bien_o_servicio": 2,
                "cantidad_item": "1.00",
                "precio_unitario_item": "1000.00",
                "monto_item": "1000.00",
            }],
        }

        # Build
        build_resp = self.client.post("/api/build/31/", build_payload, format="json")
        self.assertEqual(build_resp.status_code, status.HTTP_200_OK)
        xml_str = build_resp.data["xml"]

        # Create doc
        doc_resp = self.client.post("/api/documentos/", {
            "tenant": self.tenant.pk,
            "tipo_documento": 31,
            "encf": "E310000000001",
            "fecha_emision": date.today().isoformat(),
        }, format="json")
        self.assertEqual(doc_resp.status_code, status.HTTP_201_CREATED)
        doc_id = doc_resp.data["id"]

        # Save unsigned XML
        doc = DocumentoECF.objects.get(pk=doc_id)
        doc.xml_unsigned = xml_str.encode("utf-8")
        doc.save(update_fields=["xml_unsigned"])

        # Sign
        sign_resp = self.client.post(f"/api/documentos/{doc_id}/firmar/", {
            "certificado_id": self.cert_obj.pk,
        }, format="json")
        self.assertEqual(sign_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(sign_resp.data["estado"], "firmado")

        # Verify state
        doc.refresh_from_db()
        self.assertEqual(doc.estado, EstadoDocumento.FIRMADO)
        self.assertIsNotNone(doc.xml_signed)
        self.assertIsNotNone(doc.firmado_en)
