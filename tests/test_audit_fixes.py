"""Tests de los fixes de la auditoría DGII (riesgos de rechazo pre-envío).

Cubre:
1. Catálogo DMS (Municipio/Provincia = códigos de 6 dígitos, no texto libre).
2. Serializers: EmisorSerializer rechaza municipio/provincia en texto libre.
3. tipo_pago ∈ {1,2,3}; tarjetas/cheques vía TablaFormasPago (formas_pago).
4. formas_pago: XML válido contra XSD, máximo 7, forma_pago 1-8.
5. SolicitudAnulacionSerializer (anulación de rangos de e-NCF no usados).
6. Endpoint /api/anulaciones/ registrado y con permisos.
7. anular: si la DGII rechaza la NC tipo 34, la NC persiste como RECHAZADO
   y el e-NCF reservado no se pierde; el original sigue ACEPTADO.
"""
import base64
from datetime import date, timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from ecf_builder.dms_catalog import codigos_dms
from ecf_builder.validators import validar_codigo_dms
from ecf_data.models import (
    CertificadoDigital,
    DocumentoECF,
    EstadoDocumento,
    RolChoices,
    SecuenciaNCF,
    Tenant,
    UserProfile,
    encrypt_bytes,
    encrypt_text,
)

from tests.test_api import _create_test_p12_bytes


class DMSCatalogTests(APITestCase):
    def test_catalogo_dms_no_vacio(self):
        self.assertGreater(len(codigos_dms()), 300)

    def test_codigos_validos_y_texto_libre(self):
        self.assertTrue(validar_codigo_dms("010101"))    # Santo Domingo de Guzmán
        self.assertTrue(validar_codigo_dms("010000"))    # Distrito Nacional
        self.assertTrue(validar_codigo_dms(None))        # opcional
        self.assertTrue(validar_codigo_dms(""))
        self.assertFalse(validar_codigo_dms("Santo Domingo"))
        self.assertFalse(validar_codigo_dms("SD"))
        self.assertFalse(validar_codigo_dms("530001"))   # no existe en el catálogo DGII


class EmisorSerializerDMSTests(APITestCase):
    def _emisor(self, **kwargs):
        from ecf_api.serializers import EmisorSerializer
        data = {
            "rnc_emisor": "101010632",
            "razon_social_emisor": "Test Corp",
            "direccion_emisor": "Calle 1",
            "fecha_emision": "09-08-2026",
        }
        data.update(kwargs)
        return EmisorSerializer(data=data)

    def test_municipio_texto_libre_rechazado(self):
        ser = self._emisor(municipio="Santo Domingo", provincia="SD")
        self.assertFalse(ser.is_valid())
        self.assertIn("municipio", ser.errors)
        self.assertIn("provincia", ser.errors)

    def test_codigos_dms_aceptados(self):
        ser = self._emisor(municipio="010101", provincia="010000")
        self.assertTrue(ser.is_valid(), ser.errors)


class TipoPagoFormasPagoTests(APITestCase):
    def setUp(self):
        self.payload = {
            "encf": "E320000000001",
            "tipo_ingresos": "01",
            "tipo_pago": 1,
            "fecha_emision": "09-08-2026",
            "indicador_monto_gravado": 0,
            "emisor": {
                "rnc_emisor": "101010632",
                "razon_social_emisor": "Test Corp",
                "direccion_emisor": "Calle 1",
                "fecha_emision": "09-08-2026",
                "municipio": "010101",
                "provincia": "010000",
            },
            "comprador": {
                "rnc_comprador": "10433218194",
                "razon_social_comprador": "Consumidor Final",
            },
            "totales": {
                "monto_total": "1180.00",
                "monto_gravado_total": "1000.00",
                "monto_exento": "0.00",
                "total_itbis": "180.00",
                "valor_pagar": "1180.00",
            },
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

    def test_tipo_pago_4_rechazado_con_mensaje_claro(self):
        from ecf_api.serializers import BuildECF31Serializer
        payload = dict(self.payload)
        payload["encf"] = "E310000000001"
        payload["fecha_vencimiento_secuencia"] = "09-08-2026"
        payload["tipo_pago"] = 4
        ser = BuildECF31Serializer(data=payload)
        self.assertFalse(ser.is_valid())
        self.assertIn("tipo_pago", ser.errors)
        self.assertIn("formas_pago", str(ser.errors["tipo_pago"][0]))

    def test_formas_pago_generan_xml_valido_32(self):
        from ecf_api.serializers import BuildECF32Serializer
        from ecf_api.views import _construir_xml
        payload = dict(self.payload)
        payload["formas_pago"] = [
            {"forma_pago": 4, "monto_pago": "1000.00"},   # Tarjeta Débito
            {"forma_pago": 1, "monto_pago": "180.00"},    # Efectivo
        ]
        ser = BuildECF32Serializer(data=payload)
        self.assertTrue(ser.is_valid(), ser.errors)
        xml, _ = _construir_xml(32, dict(ser.validated_data))
        self.assertIn(b"<TablaFormasPago>", xml)
        self.assertIn(b"<FormaPago>4</FormaPago>", xml)
        self.assertIn(b"<FormaPago>1</FormaPago>", xml)

    def test_formas_pago_generan_xml_valido_31(self):
        from ecf_api.serializers import BuildECF31Serializer
        payload = dict(self.payload)
        payload["encf"] = "E310000000001"
        payload["fecha_vencimiento_secuencia"] = "09-08-2026"
        payload["formas_pago"] = [{"forma_pago": 2, "monto_pago": "1180.00"}]
        ser = BuildECF31Serializer(data=payload)
        self.assertTrue(ser.is_valid(), ser.errors)
        from ecf_api.views import _construir_xml
        xml, _ = _construir_xml(31, dict(ser.validated_data))
        self.assertIn(b"<TablaFormasPago>", xml)

    def test_maximo_7_formas_de_pago(self):
        from ecf_api.serializers import BuildECF32Serializer
        payload = dict(self.payload)
        payload["formas_pago"] = [{"forma_pago": 1, "monto_pago": "1.00"}] * 8
        ser = BuildECF32Serializer(data=payload)
        self.assertFalse(ser.is_valid())
        self.assertIn("formas_pago", ser.errors)

    def test_forma_pago_fuera_de_rango(self):
        from ecf_api.serializers import BuildECF32Serializer
        payload = dict(self.payload)
        payload["formas_pago"] = [{"forma_pago": 9, "monto_pago": "1.00"}]
        ser = BuildECF32Serializer(data=payload)
        self.assertFalse(ser.is_valid())
        self.assertIn("formas_pago", ser.errors)


class SolicitudAnulacionSerializerTests(APITestCase):
    def test_rango_valido(self):
        from ecf_api.serializers import SolicitudAnulacionSerializer
        ser = SolicitudAnulacionSerializer(data={"anulaciones": [
            {"tipo_ecf": 31, "secuencia_desde": "E310000000001", "secuencia_hasta": "E310000000005"},
        ]})
        self.assertTrue(ser.is_valid(), ser.errors)

    def test_tipo_no_anulable_rechazado(self):
        from ecf_api.serializers import SolicitudAnulacionSerializer
        ser = SolicitudAnulacionSerializer(data={"anulaciones": [
            {"tipo_ecf": 99, "secuencia_desde": "E310000000001", "secuencia_hasta": "E310000000005"},
        ]})
        self.assertFalse(ser.is_valid())


class AnularSecuenciasEndpointTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user("u", password="p")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.tenant = Tenant.objects.create(rnc="101010632", razon_social="T")
        UserProfile.objects.create(user=self.user, tenant=self.tenant, rol=RolChoices.EMISOR)
        self.p12_data, self.key, self.cert = _create_test_p12_bytes()
        self.cert_rec = CertificadoDigital.objects.create(
            tenant=self.tenant,
            certificado_cifrado=encrypt_bytes(self.p12_data),
            password_cifrado=encrypt_text("pass123"),
            fecha_activacion=timezone.now(),
            fecha_vencimiento=timezone.now() + timedelta(days=365),
            estado="activo",
        )

    def test_requiere_permiso_admin(self):
        """Un emisor (no admin) no puede anular rangos de e-NCF."""
        resp = self.client.post("/api/anulaciones/", {"anulaciones": [
            {"tipo_ecf": 31, "secuencia_desde": "E310000000001", "secuencia_hasta": "E310000000005"},
        ]}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_tenant_admin_aceptado(self):
        UserProfile.objects.filter(user=self.user).update(rol=RolChoices.TENANT_ADMIN)
        with patch("ecf_dgii_client.client.anular_ecf", return_value={"codigo": 0, "mensajes": []}):
            resp = self.client.post("/api/anulaciones/", {
                "token": "t",
                "anulaciones": [
                    {"tipo_ecf": 31, "secuencia_desde": "E310000000001", "secuencia_hasta": "E310000000005"},
                ],
            }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.content)


class AnularRechazoDGIITests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user("u", password="p")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.tenant = Tenant.objects.create(rnc="101010632", razon_social="T")
        UserProfile.objects.create(user=self.user, tenant=self.tenant, rol=RolChoices.SUPER_ADMIN)

        self.p12_data, self.key, self.cert = _create_test_p12_bytes()
        self.cert_rec = CertificadoDigital.objects.create(
            tenant=self.tenant,
            certificado_cifrado=encrypt_bytes(self.p12_data),
            password_cifrado=encrypt_text("pass123"),
            fecha_activacion=timezone.now(),
            fecha_vencimiento=timezone.now() + timedelta(days=365),
            estado="activo",
        )
        SecuenciaNCF.objects.create(
            tenant=self.tenant, tipo_documento=34,
            rango_inicio=1, rango_fin=100, proximo_numero=1,
            fecha_vencimiento=date.today() + timedelta(days=365), activa=True,
        )

        self.xml_unsigned = self._xml31()
        self.doc = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=31,
            encf="E310000000001", fecha_emision=date.today(),
            xml_unsigned=self.xml_unsigned,
            estado=EstadoDocumento.ACEPTADO,
        )

    def _xml31(self) -> bytes:
        from decimal import Decimal
        from ecf_builder import ecf31_to_xml
        from ecf_builder.fiscal import calcular_total_itbis, fmt
        from ecf_builder.models import (
            Comprador31, ECF31, Emisor, IdDoc, Item, Totales,
        )
        emisor = Emisor(
            rnc_emisor="101010632", razon_social_emisor="Test Corp",
            direccion_emisor="Calle 1", municipio="010101", provincia="010000",
            fecha_emision=date.today().strftime("%d-%m-%Y"), correo_emisor="a@b.c",
        )
        item = Item(
            numero_linea=1, indicador_facturacion=1, nombre_item="Servicio",
            indicador_bien_o_servicio=2, cantidad_item="1.00",
            precio_unitario_item="1000.00", monto_item="1000.00",
        )
        grav = Decimal("1000.00")
        itb = calcular_total_itbis(grav, 0)
        tot = Totales(
            monto_gravado_total=fmt(grav), monto_exento="0.00",
            total_itbis=fmt(itb), monto_total=fmt(grav + itb),
            valor_pagar=fmt(grav + itb),
        )
        doc = ECF31(
            id_doc=IdDoc(tipo_ecf=31, encf="E310000000001", tipo_ingresos="01",
                         tipo_pago=1, fecha_vencimiento_secuencia=date.today().strftime("%d-%m-%Y")),
            emisor=emisor, comprador=Comprador31(rnc_comprador="101010632",
                                                 razon_social_comprador="C"),
            totales=tot, items=[item],
            fecha_hora_firma=date.today().strftime("%d-%m-%Y") + " 12:00:00",
        )
        return ecf31_to_xml(doc)

    def test_rechazo_dgii_persiste_nc_como_rechazada(self):
        from ecf_dgii_client.exceptions import ECFRejectionError
        with patch("ecf_dgii_client.client.submit_ecf",
                   side_effect=ECFRejectionError("Rechazo de prueba")):
            resp = self.client.post(
                f"/api/documentos/{self.doc.pk}/anular/",
                {"token": "t", "motivo": "error de facturación"},
                format="json",
            )

        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(resp.data["estado"], EstadoDocumento.RECHAZADO)

        # La NC queda persistida y marcada como rechazada (e-NCF no se pierde).
        nc = DocumentoECF.objects.filter(
            tenant=self.tenant, tipo_documento=34,
        ).order_by("-creado_en").first()
        self.assertIsNotNone(nc)
        self.assertEqual(nc.estado, EstadoDocumento.RECHAZADO)
        self.assertEqual(nc.encf, "E340000000001")

        # El original NO se anula si la NC fue rechazada.
        self.doc.refresh_from_db()
        self.assertEqual(self.doc.estado, EstadoDocumento.ACEPTADO)

    def test_timeout_marca_nc_pendiente_verificar(self):
        from ecf_dgii_client.exceptions import ECFSubmitTimeoutError
        with patch("ecf_dgii_client.client.submit_ecf",
                   side_effect=ECFSubmitTimeoutError("timeout")):
            resp = self.client.post(
                f"/api/documentos/{self.doc.pk}/anular/",
                {"token": "t", "motivo": "error de facturación"},
                format="json",
            )

        self.assertEqual(resp.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        nc = DocumentoECF.objects.filter(
            tenant=self.tenant, tipo_documento=34,
        ).order_by("-creado_en").first()
        self.assertEqual(nc.estado, EstadoDocumento.PENDIENTE_VERIFICAR)
        self.doc.refresh_from_db()
        self.assertEqual(self.doc.estado, EstadoDocumento.ACEPTADO)
