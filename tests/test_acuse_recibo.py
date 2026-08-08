"""
Tests del Acuse de Recibo (ARECF) — DGII.

Cubre:
- Builder: estructura del XML (DetalleAcusedeRecibo), Estado 0/1,
  CodigoMotivoNoRecibido condicional, FechaHoraAcuseRecibo, validaciones.
- Modelo: marcar_acuse_enviado / marcar_acuse_error.
- API: POST /api/recibir/{id}/acuse/ (firma con el certificado del tenant,
  envía mock, responde 404/403/400 en casos de error).
"""
import base64
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.utils import timezone
from lxml import etree
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from ecf_builder import AcuseRecibo, ECFMissingFieldError, acuse_recibo_xml
from ecf_builder.acuse import (
    ACUSE_ROOT_ELEMENT,
    ESTADO_NO_RECIBIDO,
    ESTADO_RECIBIDO,
    MOTIVOS_NO_RECIBIDO,
    build_acuse_xml,
)
from ecf_data.models import (
    CertificadoDigital,
    DocumentoECFRecibido,
    RolChoices,
    Tenant,
    UserProfile,
    encrypt_bytes,
    encrypt_text,
)

NOW = timezone.now().strftime("%d-%m-%Y %H:%M:%S")


def _p12():
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives.serialization import pkcs12
    from cryptography.x509.oid import NameOID

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, "Receptor Corp"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Test"),
    ])
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(timezone.now() - timedelta(days=1))
        .not_valid_after(timezone.now() + timedelta(days=365))
        .sign(key, hashes.SHA256())
    )
    p12_data = pkcs12.serialize_key_and_certificates(
        b"test", key, cert, None,
        serialization.BestAvailableEncryption(b"pass123"),
    )
    return p12_data, key, cert


def _acuse(estado=ESTADO_RECIBIDO, motivo=None):
    return AcuseRecibo(
        rnc_emisor="131880600",
        rnc_comprador="132880600",
        encf="E310000000001",
        estado=estado,
        motivo_no_recibido=motivo,
        fecha_hora_acuse=NOW,
    )


# ── Builder ─────────────────────────────────────────────────────────


def test_estructura_recibido():
    root = build_acuse_xml(_acuse())
    assert root.tag == ACUSE_ROOT_ELEMENT
    detalle = root.find("DetalleAcusedeRecibo")
    assert detalle is not None
    assert detalle.find("Version").text == "1.0"
    assert detalle.find("RNCEmisor").text == "131880600"
    assert detalle.find("RNCComprador").text == "132880600"
    assert detalle.find("eNCF").text == "E310000000001"
    assert detalle.find("Estado").text == "0"
    assert detalle.find("FechaHoraAcuseRecibo").text == NOW
    assert detalle.find("CodigoMotivoNoRecibido") is None


def test_estructura_no_recibido_con_motivo():
    root = build_acuse_xml(_acuse(estado=ESTADO_NO_RECIBIDO, motivo=2))
    detalle = root.find("DetalleAcusedeRecibo")
    assert detalle.find("Estado").text == "1"
    assert detalle.find("CodigoMotivoNoRecibido").text == "2"


def test_serializado_xml():
    xml = acuse_recibo_xml(_acuse())
    root = etree.fromstring(xml)
    assert root.tag == ACUSE_ROOT_ELEMENT


def test_motivos_catalogo():
    assert MOTIVOS_NO_RECIBIDO[1] == "Error de especificación"
    assert MOTIVOS_NO_RECIBIDO[2] == "Error de Firma Digital"
    assert MOTIVOS_NO_RECIBIDO[3] == "Envío duplicado"
    assert MOTIVOS_NO_RECIBIDO[4] == "RNC Comprador no corresponde"


def test_validacion_motivo_obligatorio_si_no_recibido():
    try:
        build_acuse_xml(_acuse(estado=ESTADO_NO_RECIBIDO, motivo=None))
    except ECFMissingFieldError as e:
        assert "CodigoMotivoNoRecibido" in str(e)
    else:
        raise AssertionError("Debía exigir CodigoMotivoNoRecibido con Estado=1")


def test_validacion_motivo_invalido():
    try:
        build_acuse_xml(_acuse(estado=ESTADO_NO_RECIBIDO, motivo=99))
    except ECFMissingFieldError as e:
        assert "Motivo" in str(e)
    else:
        raise AssertionError("Debía rechazar motivo inválido")


def test_validacion_encf_invalido():
    try:
        build_acuse_xml(_acuse().__class__(
            rnc_emisor="1", rnc_comprador="2", encf="BAD", fecha_hora_acuse=NOW,
        ))
    except ECFMissingFieldError:
        pass
    else:
        raise AssertionError("Debía rechazar e-NCF inválido")


def test_validacion_estado_invalido():
    try:
        build_acuse_xml(_acuse().__class__(
            rnc_emisor="1", rnc_comprador="2", encf="E310000000001",
            estado="9", fecha_hora_acuse=NOW,
        ))
    except ECFMissingFieldError:
        pass
    else:
        raise AssertionError("Debía rechazar estado inválido")


# ── API ─────────────────────────────────────────────────────────────


class EnviarAcuseAPITests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user("receptor", password="p")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.tenant = Tenant.objects.create(
            rnc="132880600", razon_social="Receptor", ambiente=1,
        )
        UserProfile.objects.create(
            user=self.user, tenant=self.tenant, rol=RolChoices.EMISOR,
        )
        p12_data, key, cert = _p12()
        self.cert_obj = CertificadoDigital.objects.create(
            tenant=self.tenant,
            certificado_cifrado=encrypt_bytes(p12_data),
            password_cifrado=encrypt_text("pass123"),
            emisor_cn="Receptor Corp",
            fecha_activacion=cert.not_valid_before_utc,
            fecha_vencimiento=cert.not_valid_after_utc,
        )
        self.recibido = DocumentoECFRecibido.objects.create(
            tenant=self.tenant,
            tipo_documento=31,
            encf="E310000000001",
            rnc_emisor="131880600",
            razon_social_emisor="Emisor",
            monto_total="1180.00",
            total_itbis="180.00",
            xml_signed=b"<xml/>",
        )

    def test_acuse_requiere_autenticacion(self):
        self.client.force_authenticate(user=None)
        resp = self.client.post(f"/api/recibir/{self.recibido.pk}/acuse/", {}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_acuse_404_si_no_existe(self):
        resp = self.client.post("/api/recibir/999999/acuse/", {}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_acuse_404_si_otro_tenant(self):
        otro = Tenant.objects.create(rnc="101234567", razon_social="Otro")
        otro_user = User.objects.create_user("otro", password="p")
        UserProfile.objects.create(user=otro_user, tenant=otro, rol=RolChoices.EMISOR)
        self.client.force_authenticate(user=otro_user)
        resp = self.client.post(f"/api/recibir/{self.recibido.pk}/acuse/", {}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_acuse_sin_certificado_activo(self):
        self.cert_obj.delete()
        resp = self.client.post(f"/api/recibir/{self.recibido.pk}/acuse/", {}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    @patch("ecf_api.views._obtener_token_dgii", return_value="fake-token")
    @patch("ecf_dgii_client.client.submit_arecf")
    def test_acuse_recibido_enviado(self, mock_submit, mock_token):
        mock_submit.return_value = {"estado": "ok", "mensaje": "Acuse recibido"}
        resp = self.client.post(f"/api/recibir/{self.recibido.pk}/acuse/", {}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["acuse_estado"], "enviado")
        self.assertEqual(resp.data["encf"], "E310000000001")
        mock_submit.assert_called_once()

        self.recibido.refresh_from_db()
        self.assertEqual(self.recibido.acuse_estado, "enviado")
        self.assertIsNotNone(self.recibido.acuse_enviado_en)
        self.assertIsNotNone(self.recibido.acuse_xml)

        # Verificar que el XML guardado es un ARECF firmado (tiene <ARECF> + <Signature>)
        xml = bytes(self.recibido.acuse_xml)
        root = etree.fromstring(xml)
        self.assertEqual(root.tag, ACUSE_ROOT_ELEMENT)
        self.assertIsNotNone(root.find("{http://www.w3.org/2000/09/xmldsig#}Signature"))

    @patch("ecf_api.views._obtener_token_dgii", return_value="fake-token")
    @patch("ecf_dgii_client.client.submit_arecf")
    def test_acuse_no_recibido_con_motivo(self, mock_submit, mock_token):
        mock_submit.return_value = {"estado": "ok"}
        resp = self.client.post(f"/api/recibir/{self.recibido.pk}/acuse/", {
            "estado": "1", "motivo_no_recibido": 2,
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["acuse_estado"], "enviado")

    def test_acuse_no_recibido_sin_motivo_rechazado(self):
        resp = self.client.post(f"/api/recibir/{self.recibido.pk}/acuse/", {
            "estado": "1",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    @patch("ecf_dgii_client.client.submit_arecf")
    def test_acuse_generado_sin_enviar(self, mock_submit):
        resp = self.client.post(f"/api/recibir/{self.recibido.pk}/acuse/", {
            "enviar": False,
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["acuse_estado"], "pendiente")
        self.assertIn("acuse_xml_b64", resp.data)
        mock_submit.assert_not_called()

        # El XML b64 decodificado es un ARECF firmado
        xml = base64.b64decode(resp.data["acuse_xml_b64"])
        root = etree.fromstring(xml)
        self.assertEqual(root.tag, ACUSE_ROOT_ELEMENT)

    @patch("ecf_dgii_client.client.submit_arecf")
    def test_acuse_error_en_envio(self, mock_submit):
        from ecf_dgii_client.exceptions import ECFSubmitError
        mock_submit.side_effect = ECFSubmitError("red caida")
        resp = self.client.post(f"/api/recibir/{self.recibido.pk}/acuse/", {}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.recibido.refresh_from_db()
        self.assertEqual(self.recibido.acuse_estado, "error")

    @patch("ecf_api.views._obtener_token_dgii", return_value="fake-token")
    @patch("ecf_dgii_client.client.submit_arecf")
    def test_acuse_envia_con_rnc_receptor(self, mock_submit, mock_token):
        mock_submit.return_value = {"estado": "ok"}
        self.client.post(f"/api/recibir/{self.recibido.pk}/acuse/", {}, format="json")
        self.recibido.refresh_from_db()
        xml = bytes(self.recibido.acuse_xml)
        root = etree.fromstring(xml)
        detalle = root.find("DetalleAcusedeRecibo")
        self.assertEqual(detalle.find("RNCComprador").text, "132880600")
        self.assertEqual(detalle.find("RNCEmisor").text, "131880600")
        self.assertEqual(detalle.find("eNCF").text, "E310000000001")


class ModeloAcuseTests(APITestCase):
    def test_marcar_acuse_enviado(self):
        tenant = Tenant.objects.create(rnc="132880600", razon_social="Receptor")
        r = DocumentoECFRecibido.objects.create(
            tenant=tenant, tipo_documento=31, encf="E310000000001",
            rnc_emisor="131880600", xml_signed=b"<xml/>",
        )
        self.assertEqual(r.acuse_estado, "pendiente")
        r.marcar_acuse_enviado(b"<ARECF/>", {"estado": "ok"})
        r.refresh_from_db()
        self.assertEqual(r.acuse_estado, "enviado")
        self.assertIsNotNone(r.acuse_enviado_en)
        self.assertEqual(bytes(r.acuse_xml), b"<ARECF/>")
        self.assertEqual(r.acuse_respuesta, {"estado": "ok"})

    def test_marcar_acuse_error(self):
        tenant = Tenant.objects.create(rnc="132880600", razon_social="Receptor")
        r = DocumentoECFRecibido.objects.create(
            tenant=tenant, tipo_documento=31, encf="E310000000001",
            rnc_emisor="131880600", xml_signed=b"<xml/>",
        )
        r.marcar_acuse_error({"error": "boom"})
        r.refresh_from_db()
        self.assertEqual(r.acuse_estado, "error")
        self.assertEqual(r.acuse_respuesta, {"error": "boom"})
