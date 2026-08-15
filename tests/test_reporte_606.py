"""Tests del reporte fiscal DGII 606 (Compras de Bienes y Servicios)."""
from datetime import date

from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient, APITestCase

from ecf_api.idempotency import clear_all
from ecf_api.reportes_fiscales import (
    PeriodoInvalido,
    generar_reporte_606_txt,
)
from ecf_data.models import (
    DocumentoECF, DocumentoECFRecibido, EstadoDocumento,
    RolChoices, Tenant, UserProfile,
)

XML_41_PROVEEDOR = (
    b'<?xml version="1.0" encoding="UTF-8"?>'
    b'<Encf xmlns="http://dgii.gov.do/ecf/v1">'
    b"<Encabezado><Comprador>"
    b"<RNCComprador>130123456</RNCComprador>"
    b"<RazonSocialComprador>Proveedor Informal</RazonSocialComprador>"
    b"</Comprador><Totales>"
    b"<TotalITBIS>180.00</TotalITBIS><MontoTotal>1180.00</MontoTotal>"
    b"</Totales></Encabezado></Encf>"
)

XML_41_SIN_PROVEEDOR = (
    b'<?xml version="1.0" encoding="UTF-8"?>'
    b'<Encf xmlns="http://dgii.gov.do/ecf/v1">'
    b"<Encabezado><Comprador>"
    b"<RazonSocialComprador>Sin RNC</RazonSocialComprador>"
    b"</Comprador><Totales>"
    b"<TotalITBIS>0.00</TotalITBIS><MontoTotal>500.00</MontoTotal>"
    b"</Totales></Encabezado></Encf>"
)


class Reporte606Tests(TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(rnc="101234567", razon_social="D'Yiya")
        DocumentoECFRecibido.objects.create(
            tenant=self.tenant, tipo_documento=31, encf="E310000000001",
            rnc_emisor="130123456", razon_social_emisor="Proveedor SA",
            monto_total=1000.00, total_itbis=180.00,
            fecha_emision=date(2026, 1, 15), estado="recibido",
            xml_signed=b"<xml/>",
        )

    def test_periodo_invalido(self):
        for periodo in ("2026", "202613", "20260101", "", "26a1", None):
            with self.assertRaises(PeriodoInvalido):
                generar_reporte_606_txt(self.tenant, periodo)

    def test_encabezado_y_longitudes(self):
        txt = generar_reporte_606_txt(self.tenant, "202601")
        lineas = txt.strip().split("\n")
        self.assertEqual(len(lineas), 2)

        encabezado, fila = lineas
        self.assertEqual(len(encabezado), 3 + 11 + 6 + 12 + 16)
        self.assertEqual(len(fila), 11 + 1 + 2 + 19 + 19 + 8 + 8 + 12 + 12 + 12)

        self.assertEqual(encabezado[:3], "606")
        self.assertEqual(encabezado[3:14].strip(), "101234567")
        self.assertEqual(encabezado[14:20], "202601")
        self.assertEqual(encabezado[20:32], "000000000001")

    def test_detalle_contenido(self):
        txt = generar_reporte_606_txt(self.tenant, "202601")
        fila = txt.strip().split("\n")[1]

        self.assertEqual(fila[0:11].strip(), "130123456")
        self.assertEqual(fila[11:12], "1")
        self.assertEqual(fila[14:33].strip(), "E310000000001")
        self.assertEqual(fila[52:60], "20260115")
        self.assertEqual(fila[68:80], "000000180.00")
        self.assertEqual(fila[80:92], "000000000.00")
        self.assertEqual(fila[92:104], "000000820.00")

    def test_total_monto_es_suma_de_base(self):
        DocumentoECFRecibido.objects.create(
            tenant=self.tenant, tipo_documento=31, encf="E310000000002",
            rnc_emisor="130123456", razon_social_emisor="Proveedor SA",
            monto_total=590.00, total_itbis=90.00,
            fecha_emision=date(2026, 1, 20), estado="validado",
            xml_signed=b"<xml/>",
        )
        txt = generar_reporte_606_txt(self.tenant, "202601")
        encabezado = txt.strip().split("\n")[0]
        total = encabezado[32:48]
        self.assertEqual(total, "0000000001320.00")
        self.assertEqual(encabezado[20:32], "000000000002")

    def test_excluye_rechazados_y_otros_meses(self):
        DocumentoECFRecibido.objects.create(
            tenant=self.tenant, tipo_documento=31, encf="E310000000003",
            rnc_emisor="130123456", monto_total=1000.00, total_itbis=180.00,
            fecha_emision=date(2026, 1, 25), estado="rechazado",
            xml_signed=b"<xml/>",
        )
        DocumentoECFRecibido.objects.create(
            tenant=self.tenant, tipo_documento=31, encf="E310000000004",
            rnc_emisor="130123456", monto_total=1000.00, total_itbis=180.00,
            fecha_emision=date(2026, 2, 1), estado="recibido",
            xml_signed=b"<xml/>",
        )
        txt = generar_reporte_606_txt(self.tenant, "202601")
        encabezado = txt.strip().split("\n")[0]
        self.assertEqual(encabezado[20:32], "000000000001")

    def test_autogenerados_tipo_41(self):
        DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=41, encf="E410000000001",
            fecha_emision=date(2026, 1, 10), estado=EstadoDocumento.ACEPTADO,
            xml_signed=XML_41_PROVEEDOR,
        )
        DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=41, encf="E410000000002",
            fecha_emision=date(2026, 1, 11), estado=EstadoDocumento.ACEPTADO,
            xml_signed=XML_41_SIN_PROVEEDOR,
        )
        txt = generar_reporte_606_txt(self.tenant, "202601")
        lineas = txt.strip().split("\n")
        self.assertEqual(len(lineas), 3)
        encabezado = lineas[0]
        self.assertEqual(encabezado[20:32], "000000000002")

        fila_41 = lineas[1]
        self.assertEqual(fila_41[0:11].strip(), "130123456")
        self.assertEqual(fila_41[14:33].strip(), "E410000000001")
        self.assertEqual(fila_41[68:80], "000000180.00")
        self.assertEqual(fila_41[80:92], "000000180.00")
        self.assertEqual(fila_41[92:104], "000001000.00")

    def test_autogenerados_se_pueden_excluir(self):
        DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=41, encf="E410000000001",
            fecha_emision=date(2026, 1, 10), estado=EstadoDocumento.ACEPTADO,
            xml_signed=XML_41_PROVEEDOR,
        )
        txt = generar_reporte_606_txt(
            self.tenant, "202601", incluir_autogenerados=False,
        )
        encabezado = txt.strip().split("\n")[0]
        self.assertEqual(encabezado[20:32], "000000000001")


class Reporte606EndpointTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user("u606", password="p")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.tenant = Tenant.objects.create(rnc="101234567", razon_social="D'Yiya")
        UserProfile.objects.create(user=self.user, tenant=self.tenant, rol=RolChoices.EMISOR)
        clear_all()

    def test_descarga_606(self):
        DocumentoECFRecibido.objects.create(
            tenant=self.tenant, tipo_documento=31, encf="E310000000001",
            rnc_emisor="130123456", monto_total=1000.00, total_itbis=180.00,
            fecha_emision=date(2026, 1, 15), estado="recibido",
            xml_signed=b"<xml/>",
        )
        resp = self.client.get("/api/reportes/fiscales/606/?periodo=202601")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["Content-Disposition"], 'attachment; filename="606_101234567_202601.txt"')
        self.assertIn(b"E310000000001", resp.content)
        self.assertTrue(resp.content.startswith(b"606101234567  202601"))

    def test_periodo_invalido_400(self):
        resp = self.client.get("/api/reportes/fiscales/606/?periodo=202613")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("error", resp.data)
