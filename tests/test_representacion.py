"""
Tests de la Representación Impresa (PDF) de e-CF.

Cubre:
- Generación de PDF válido desde un XML tipo 32 (con Propina Legal).
- Extracción de datos del XML (emisor, comprador, totales, items, referencia).
- Endpoint API `/api/export/{id}/representacion/` (descarga de la RI).
- Casos límite: sin XML, documento de otro tenant, documento no encontrado.
"""
from datetime import date

from django.contrib.auth.models import User
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from ecf_data.models import (
    DocumentoECF,
    EstadoDocumento,
    RolChoices,
    Tenant,
    UserProfile,
)

from tests.test_anulacion_observado import _build_32_unsigned


def _build_32_unsigned_con_propina() -> bytes:
    """XML tipo 32 con Propina Legal (ImpuestoAdicional 001 al 10%)."""
    from ecf_builder import ecf32_to_xml
    from ecf_builder.models import (
        Comprador32, ECF32, Emisor, IdDoc, ImpuestoAdicional, Item, Totales,
    )
    doc = ECF32(
        id_doc=IdDoc(tipo_ecf=32, encf="E320000000009", tipo_ingresos="01", tipo_pago=1),
        emisor=Emisor(
            rnc_emisor="10100000003", razon_social_emisor="D'Yiya SRL",
            nombre_comercial="D'Yiya",
            direccion_emisor="Av. Principal 12",
            fecha_emision="07-08-2026",
            correo_emisor="caja@dyiya.com",
        ),
        comprador=Comprador32(razon_social_comprador="Cliente Mostrador"),
        totales=Totales(
            monto_total="649.00", monto_gravado_total="500.00",
            total_itbis="90.00", itbis1=18,
            monto_impuesto_adicional="59.00",
            impuestos_adicionales=[ImpuestoAdicional(
                tipo_impuesto="001", tasa_impuesto_adicional="10.00",
            )],
        ),
        items=[
            Item(
                numero_linea=1, indicador_facturacion=1, nombre_item="Filete Mignon",
                descripcion_item="250g, a la parrilla",
                indicador_bien_o_servicio=2, cantidad_item="1",
                precio_unitario_item="500.00", monto_item="500.00",
            ),
            Item(
                numero_linea=2, indicador_facturacion=1, nombre_item="Ensalada",
                indicador_bien_o_servicio=2, cantidad_item="2",
                precio_unitario_item="0.00", monto_item="0.00",
            ),
        ],
        fecha_hora_firma="07-08-2026 20:15:00",
    )
    return ecf32_to_xml(doc)


def _build_32_contingencia() -> bytes:
    """XML tipo 32 con IndicadorEnvioDiferido=1 (emitido en contingencia)."""
    from ecf_builder import ecf32_to_xml
    from ecf_builder.models import (
        Comprador32, ECF32, Emisor, IdDoc, Item, Totales,
    )
    doc = ECF32(
        id_doc=IdDoc(
            tipo_ecf=32, encf="E320000000013", tipo_ingresos="01",
            tipo_pago=1, indicador_envio_diferido=1,
        ),
        emisor=Emisor(
            rnc_emisor="10100000003", razon_social_emisor="D'Yiya SRL",
            nombre_comercial="D'Yiya",
            direccion_emisor="Av. Principal 12",
            fecha_emision="07-08-2026",
            correo_emisor="caja@dyiya.com",
        ),
        comprador=Comprador32(razon_social_comprador="Cliente Mostrador"),
        totales=Totales(
            monto_total="590.00", monto_gravado_total="500.00",
            total_itbis="90.00", itbis1=18,
        ),
        items=[Item(
            numero_linea=1, indicador_facturacion=1, nombre_item="Filete Mignon",
            indicador_bien_o_servicio=2, cantidad_item="1",
            precio_unitario_item="500.00", monto_item="500.00",
        )],
        fecha_hora_firma="07-08-2026 20:15:00",
    )
    return ecf32_to_xml(doc)


def _build_34_unsigned() -> bytes:
    from ecf_builder import ecf34_to_xml
    from ecf_builder.models import (
        Comprador32, ECF34, Emisor, IdDoc34, InformacionReferencia, Item, Totales,
    )
    doc = ECF34(
        id_doc=IdDoc34(encf="E340000000001", indicador_nota_credito=0,
                       tipo_ingresos="01", tipo_pago=1),
        emisor=Emisor(
            rnc_emisor="10100000003", razon_social_emisor="D'Yiya SRL",
            direccion_emisor="Av. Principal 12", fecha_emision="07-08-2026",
        ),
        comprador=Comprador32(razon_social_comprador="Cliente Mostrador"),
        totales=Totales(
            monto_total="590.00", monto_gravado_total="500.00",
            total_itbis="90.00", itbis1=18,
        ),
        items=[Item(
            numero_linea=1, indicador_facturacion=1, nombre_item="Filete Mignon",
            indicador_bien_o_servicio=2, cantidad_item="1",
            precio_unitario_item="500.00", monto_item="500.00",
        )],
        informacion_referencia=InformacionReferencia(
            ncf_modificado="E320000000003",
            fecha_ncf_modificado="01-08-2026",
            codigo_modificacion=1,
            razon_modificacion="Error en factura",
        ),
        fecha_hora_firma="07-08-2026 21:00:00",
    )
    return ecf34_to_xml(doc)


class RepresentacionPDFTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user("u", password="p")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.tenant = Tenant.objects.create(rnc="10100000003", razon_social="D'Yiya SRL")
        UserProfile.objects.create(user=self.user, tenant=self.tenant, rol=RolChoices.EMISOR)
        self.doc = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=32, encf="E320000000009",
            estado=EstadoDocumento.ACEPTADO, fecha_emision=date(2026, 8, 7),
            xml_unsigned=_build_32_unsigned_con_propina(),
            track_id="TRK-123",
        )

    def test_genera_pdf_valido(self):
        from ecf_api.representacion import generar_representacion_impresa
        pdf = generar_representacion_impresa(self.doc)
        self.assertTrue(pdf.startswith(b"%PDF"))
        self.assertGreater(len(pdf), 1000)

    def test_extrae_datos_del_xml(self):
        from ecf_api.representacion import _parsear_documento
        data = _parsear_documento(self.doc)
        self.assertEqual(data["tipo_ecf"], 32)
        self.assertEqual(data["encf"], "E320000000009")
        self.assertEqual(data["emisor"]["razon_social"], "D'Yiya SRL")
        self.assertEqual(data["totales"]["total_itbis"], "90.00")
        self.assertEqual(data["totales"]["monto_gravado_total"], "500.00")
        self.assertEqual(data["totales"]["monto_impuesto_adicional"], "59.00")
        self.assertEqual(data["totales"]["impuestos"][0]["tipo_impuesto"], "001")
        self.assertEqual(len(data["items"]), 2)
        self.assertEqual(data["items"][0]["nombre"], "Filete Mignon")
        self.assertEqual(data["items"][0]["descripcion"], "250g, a la parrilla")
        self.assertEqual(data["estado"], "Aceptado")
        self.assertEqual(data["track_id"], "TRK-123")

    def test_nota_credito_con_referencia(self):
        from ecf_api.representacion import _parsear_documento
        doc34 = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=34, encf="E340000000001",
            estado=EstadoDocumento.ENVIADO, fecha_emision=date(2026, 8, 7),
            xml_unsigned=_build_34_unsigned(),
        )
        data = _parsear_documento(doc34)
        self.assertEqual(data["tipo_ecf"], 34)
        self.assertEqual(data["referencia"]["ncf_modificado"], "E320000000003")
        self.assertEqual(data["referencia"]["codigo"], 1)

    def test_detectar_envio_diferido_en_ri(self):
        from ecf_api.representacion import _parsear_documento, generar_representacion_impresa
        doc = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=32, encf="E320000000013",
            estado=EstadoDocumento.EN_CONTINGENCIA, fecha_emision=date(2026, 8, 7),
            xml_unsigned=_build_32_contingencia(),
        )
        data = _parsear_documento(doc)
        self.assertEqual(data["indicador_envio_diferido"], 1)
        self.assertTrue(data["en_contingencia"])
        pdf = generar_representacion_impresa(doc)
        self.assertTrue(pdf.startswith(b"%PDF"))

    def test_ri_sin_contingencia_estado_normal(self):
        from ecf_api.representacion import _parsear_documento
        data = _parsear_documento(self.doc)
        self.assertFalse(data["en_contingencia"])

    def test_sin_xml_lanza_error(self):
        from ecf_api.representacion import generar_representacion_impresa
        doc_sin_xml = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=32, encf="E320000000010",
            estado=EstadoDocumento.BORRADOR, fecha_emision=date(2026, 8, 7),
        )
        with self.assertRaises(ValueError):
            generar_representacion_impresa(doc_sin_xml)


class RepresentacionAPITests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user("u", password="p")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.tenant = Tenant.objects.create(rnc="10100000003", razon_social="D'Yiya SRL")
        UserProfile.objects.create(user=self.user, tenant=self.tenant, rol=RolChoices.EMISOR)
        self.doc = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=32, encf="E320000000009",
            estado=EstadoDocumento.ACEPTADO, fecha_emision=date(2026, 8, 7),
            xml_unsigned=_build_32_unsigned_con_propina(),
        )

    def test_descarga_ri_pdf(self):
        resp = self.client.get(f"/api/export/{self.doc.pk}/representacion/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp["Content-Type"], "application/pdf")
        self.assertIn(".pdf", resp["Content-Disposition"])
        self.assertTrue(resp.content.startswith(b"%PDF"))

    def test_doc_otro_tenant_404(self):
        otro = Tenant.objects.create(rnc="99999999999", razon_social="Otra SRL")
        doc_otro = DocumentoECF.objects.create(
            tenant=otro, tipo_documento=32, encf="E320000000011",
            estado=EstadoDocumento.ACEPTADO, fecha_emision=date(2026, 8, 7),
            xml_unsigned=_build_32_unsigned(),
        )
        resp = self.client.get(f"/api/export/{doc_otro.pk}/representacion/")
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_doc_sin_xml_404(self):
        doc_sin_xml = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=32, encf="E320000000012",
            estado=EstadoDocumento.BORRADOR, fecha_emision=date(2026, 8, 7),
        )
        resp = self.client.get(f"/api/export/{doc_sin_xml.pk}/representacion/")
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_doc_inexistente_404(self):
        resp = self.client.get("/api/export/99999/representacion/")
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_requiere_autenticacion(self):
        anon = APIClient()
        resp = anon.get(f"/api/export/{self.doc.pk}/representacion/")
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)
