"""
Tests de la acción POST /api/documentos/build/ y del auto-token DGII.

Cubre:
- build con asignación automática de e-NCF desde SecuenciaNCF.
- build con encf provisto por el cliente.
- build sin campo tipo → 400.
- enviar/consultar-estado sin token → el motor obtiene el token DGII
  con el certificado del tenant y lo cachea en Tenant.
"""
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

from tests.test_api import _create_test_p12_bytes


def _build_32_payload():
    return {
        "tipo_ingresos": "01",
        "tipo_pago": 1,
        "fecha_emision": "11-07-2026",
        "emisor": {
            "rnc_emisor": "101010632",
            "razon_social_emisor": "Test Corp",
            "direccion_emisor": "Calle 1",
            "fecha_emision": "11-07-2026",
        },
        "comprador": {
            "rnc_comprador": "10433218194",
            "razon_social_comprador": "Consumidor Final",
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


def _build_41_payload():
    return {
        "fecha_vencimiento_secuencia": "31-12-2026",
        "fecha_emision": "11-08-2026",
        "indicador_monto_gravado": 1,
        "tipo_pago": 1,
        "emisor": {
            "rnc_emisor": "101234563",
            "razon_social_emisor": "Comprador SRL",
            "direccion_emisor": "Av. Principal 1, Santo Domingo",
            "fecha_emision": "11-08-2026",
            "municipio": "010101",
            "provincia": "010000",
        },
        "comprador": {
            "rnc_comprador": "00100000009",
            "razon_social_comprador": "Proveedor Informal",
            "direccion_comprador": "Calle 5, Barrio",
        },
        "totales": {
            "monto_total": "1000.00",
            "monto_gravado_total": "847.46",
            "total_itbis": "152.54",
            "total_itbis_retenido": "152.54",
            "valor_pagar": "1000.00",
        },
        "items": [{
            "numero_linea": 1,
            "indicador_facturacion": 1,
            "retencion": {
                "indicador_agente_retencion_o_percepcion": 1,
                "monto_itbis_retenido": "152.54",
            },
            "nombre_item": "Servicio de instalacion",
            "indicador_bien_o_servicio": 2,
            "cantidad_item": "1",
            "precio_unitario_item": "1000.00",
            "monto_item": "1000.00",
        }],
    }


def _build_43_payload():
    return {
        "fecha_vencimiento_secuencia": "31-12-2026",
        "fecha_emision": "11-08-2026",
        "tipo_pago": 1,
        "emisor": {
            "rnc_emisor": "101234563",
            "razon_social_emisor": "Gastos Menores SRL",
            "direccion_emisor": "Av. Principal 1, Santo Domingo",
            "fecha_emision": "11-08-2026",
        },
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


class BuildDocumentoActionTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user("u", password="p")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.tenant = Tenant.objects.create(rnc="101234567", razon_social="Build Test")
        UserProfile.objects.create(user=self.user, tenant=self.tenant, rol=RolChoices.EMISOR)

    def test_build_auto_asigna_encf_desde_secuencia(self):
        SecuenciaNCF.objects.create(
            tenant=self.tenant, tipo_documento=32,
            rango_inicio=1, rango_fin=1000, proximo_numero=5,
            fecha_vencimiento=date.today() + timedelta(days=365), activa=True,
        )
        payload = _build_32_payload()
        payload["tipo"] = 32

        resp = self.client.post("/api/documentos/build/", payload, format="json")

        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data["encf"], "E320000000005")
        self.assertEqual(resp.data["tipo_documento"], 32)
        self.assertEqual(resp.data["estado"], "borrador")

        doc = DocumentoECF.objects.get(pk=resp.data["id"])
        self.assertIsNotNone(doc.xml_unsigned)
        self.assertEqual(doc.encf, "E320000000005")
        self.assertEqual(doc.fecha_emision, date(2026, 7, 11))

        seq = SecuenciaNCF.objects.get(pk=doc.tenant.secuencias_ncf.first().pk)
        self.assertEqual(seq.proximo_numero, 6)

    def test_build_sin_secuencia_activa_devuelve_400(self):
        payload = _build_32_payload()
        payload["tipo"] = 32

        resp = self.client.post("/api/documentos/build/", payload, format="json")

        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_build_usa_encf_provisto(self):
        payload = _build_32_payload()
        payload["tipo"] = 32
        payload["encf"] = "E329999999999"

        resp = self.client.post("/api/documentos/build/", payload, format="json")

        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data["encf"], "E329999999999")
        self.assertFalse(
            SecuenciaNCF.objects.filter(tenant=self.tenant).exists(),
            "No debe reservar número si el encf viene del cliente.",
        )

    def test_build_requiere_tipo(self):
        payload = _build_32_payload()

        resp = self.client.post("/api/documentos/build/", payload, format="json")

        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_build_tipo_no_soportado(self):
        payload = _build_32_payload()
        payload["tipo"] = 99

        resp = self.client.post("/api/documentos/build/", payload, format="json")

        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_build_con_propina_legal_emite_impuestos_adicionales(self):
        from lxml import etree

        payload = _build_32_payload()
        payload["tipo"] = 32
        payload["encf"] = "E329999999998"
        payload["totales"]["monto_impuesto_adicional"] = "100.00"
        payload["totales"]["impuestos_adicionales"] = [{
            "tipo_impuesto": "001",
            "tasa_impuesto_adicional": "10.00",
            "otros_impuestos_adicionales": "100.00",
        }]

        resp = self.client.post("/api/documentos/build/", payload, format="json")

        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        doc = DocumentoECF.objects.get(pk=resp.data["id"])
        root = etree.fromstring(doc.xml_unsigned)
        self.assertEqual(
            root.find("Encabezado/Totales/MontoImpuestoAdicional").text, "100.00",
        )
        imp = root.find("Encabezado/Totales/ImpuestosAdicionales/ImpuestoAdicional")
        self.assertIsNotNone(imp)
        self.assertEqual(imp.find("TipoImpuesto").text, "001")
        self.assertEqual(imp.find("OtrosImpuestosAdicionales").text, "100.00")

    def test_build_ecf41_crea_documento_con_xml(self):
        from lxml import etree

        payload = _build_41_payload()
        payload["tipo"] = 41
        payload["encf"] = "E410000000001"

        resp = self.client.post("/api/documentos/build/", payload, format="json")

        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data["tipo_documento"], 41)
        self.assertEqual(resp.data["encf"], "E410000000001")
        self.assertEqual(resp.data["estado"], "borrador")

        doc = DocumentoECF.objects.get(pk=resp.data["id"])
        self.assertIsNotNone(doc.xml_unsigned)
        root = etree.fromstring(doc.xml_unsigned)
        self.assertEqual(root.find("Encabezado/IdDoc/TipoeCF").text, "41")
        self.assertEqual(
            root.find("Encabezado/Comprador/RNCComprador").text, "00100000009",
        )
        self.assertEqual(
            root.find("DetallesItems/Item/Retencion/MontoITBISRetenido").text,
            "152.54",
        )

    def test_build_ecf41_sin_comprador_devuelve_400(self):
        payload = _build_41_payload()
        payload["tipo"] = 41
        payload["encf"] = "E410000000002"
        del payload["comprador"]

        resp = self.client.post("/api/documentos/build/", payload, format="json")

        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("comprador", str(resp.data))

    def test_build_ecf43_crea_documento_con_xml(self):
        from lxml import etree

        payload = _build_43_payload()
        payload["tipo"] = 43
        payload["encf"] = "E430000000001"

        resp = self.client.post("/api/documentos/build/", payload, format="json")

        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data["tipo_documento"], 43)
        self.assertEqual(resp.data["encf"], "E430000000001")
        self.assertEqual(resp.data["estado"], "borrador")

        doc = DocumentoECF.objects.get(pk=resp.data["id"])
        self.assertIsNotNone(doc.xml_unsigned)
        root = etree.fromstring(doc.xml_unsigned)
        self.assertEqual(root.find("Encabezado/IdDoc/TipoeCF").text, "43")
        self.assertIsNone(root.find("Encabezado/Comprador"))
        self.assertEqual(
            root.find("DetallesItems/Item/IndicadorFacturacion").text, "4",
        )
        self.assertEqual(root.find("Encabezado/Totales/MontoExento").text, "1000.00")
        self.assertEqual(root.find("Encabezado/Totales/MontoTotal").text, "1000.00")

    def test_build_ecf43_sin_fecha_vencimiento_secuencia_devuelve_400(self):
        payload = _build_43_payload()
        payload["tipo"] = 43
        payload["encf"] = "E430000000002"
        del payload["fecha_vencimiento_secuencia"]

        resp = self.client.post("/api/documentos/build/", payload, format="json")

        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_build_ecf43_indicador_facturacion_distinto_de_4_devuelve_400(self):
        payload = _build_43_payload()
        payload["tipo"] = 43
        payload["encf"] = "E430000000003"
        payload["items"][0]["indicador_facturacion"] = 1

        resp = self.client.post("/api/documentos/build/", payload, format="json")

        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("indicador_facturacion", str(resp.data))

    def test_build_ecf43_totales_inconsistentes_devuelve_400(self):
        payload = _build_43_payload()
        payload["tipo"] = 43
        payload["encf"] = "E430000000004"
        payload["totales"]["monto_total"] = "1050.00"

        resp = self.client.post("/api/documentos/build/", payload, format="json")

        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("MontoTotal", str(resp.data))


class AutoTokenDGIIActionTests(APITestCase):
    def setUp(self):
        from ecf_api.idempotency import clear_all
        clear_all()
        self.user = User.objects.create_user("u", password="p")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.tenant = Tenant.objects.create(rnc="101234567", razon_social="Token Test")
        UserProfile.objects.create(user=self.user, tenant=self.tenant, rol=RolChoices.EMISOR)

        p12_data, key, cert = _create_test_p12_bytes()
        self.cert_obj = CertificadoDigital.objects.create(
            tenant=self.tenant,
            certificado_cifrado=encrypt_bytes(p12_data),
            password_cifrado=encrypt_text("pass123"),
            emisor_cn="Test Corp",
            estado="activo",
            fecha_activacion=cert.not_valid_before_utc,
            fecha_vencimiento=cert.not_valid_after_utc,
        )

    @patch("ecf_dgii_client.client.get_access_token_with_expiry")
    @patch("ecf_dgii_client.client.submit_ecf")
    def test_enviar_sin_token_auto_obtiene_y_cachea(self, mock_submit, mock_token):
        mock_token.return_value = ("auto-token-123", None)
        mock_submit.return_value = {"trackId": "TRK-001"}
        doc = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=32,
            encf="E320000000001", fecha_emision=date.today(),
            xml_signed=b"<ECF>test</ECF>",
            estado=EstadoDocumento.FIRMADO,
        )

        resp = self.client.post(f"/api/documentos/{doc.pk}/enviar/", {}, format="json")

        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        mock_token.assert_called_once()
        mock_submit.assert_called_once_with(
            b"<ECF>test</ECF>", "auto-token-123", ambiente=1,
        )
        doc.refresh_from_db()
        self.assertEqual(doc.estado, EstadoDocumento.ENVIADO)
        self.assertEqual(doc.track_id, "TRK-001")
        self.tenant.refresh_from_db()
        self.assertEqual(self.tenant.dgii_token, "auto-token-123")
        self.assertIsNotNone(self.tenant.dgii_token_expira_en)

    @patch("ecf_dgii_client.client.query_result_by_trackid")
    @patch("ecf_dgii_client.client.get_access_token_with_expiry")
    @patch("ecf_dgii_client.client.submit_ecf")
    def test_consultar_estado_sin_token_auto_obtiene(self, mock_submit, mock_token, mock_query):
        mock_token.return_value = ("auto-token-123", None)
        mock_submit.return_value = {"trackId": "TRK-002"}
        mock_query.return_value = {"estado": "Aceptado"}
        doc = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=32,
            encf="E320000000001", fecha_emision=date.today(),
            xml_signed=b"<ECF>test</ECF>",
            estado=EstadoDocumento.FIRMADO,
        )
        resp = self.client.post(f"/api/documentos/{doc.pk}/enviar/", {}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        resp2 = self.client.post(
            f"/api/documentos/{doc.pk}/consultar-estado/", {}, format="json",
        )
        self.assertEqual(resp2.status_code, status.HTTP_200_OK)
        self.assertEqual(resp2.data["estado"], "aceptado")
        mock_query.assert_called_once()
        doc.refresh_from_db()
        self.assertEqual(doc.estado, EstadoDocumento.ACEPTADO)

    def test_enviar_sin_certificado_activo_devuelve_400(self):
        self.tenant.certificados.all().delete()
        doc = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=32,
            encf="E320000000001", fecha_emision=date.today(),
            xml_signed=b"<ECF>test</ECF>",
            estado=EstadoDocumento.FIRMADO,
        )

        resp = self.client.post(f"/api/documentos/{doc.pk}/enviar/", {}, format="json")

        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
