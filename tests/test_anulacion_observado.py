"""
Tests para las funcionalidades de Anulación (NC tipo 34) y Observado (DGII observed).

Cubre:
- Transiciones de modelo: marcar_observado, marcar_anulado
- Validaciones de estado y motivo
- Endpoints API: anular (emite NC tipo 34), observar
- Irreversibilidad de la anulación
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
    RolChoices,
    SecuenciaNCF,
    Tenant,
    UserProfile,
    encrypt_bytes,
    encrypt_text,
)

from tests.test_api import _create_test_p12_bytes


def _build_32_unsigned() -> bytes:
    """Construye el XML unsigned de un e-CF tipo 32 mínimo válido."""
    from ecf_builder import ecf32_to_xml
    from ecf_builder.models import (
        Comprador32, ECF32, Emisor, IdDoc, Item, Totales,
    )
    doc = ECF32(
        id_doc=IdDoc(tipo_ecf=32, encf="E320000000003", tipo_ingresos="01", tipo_pago=1),
        emisor=Emisor(
            rnc_emisor="10100000003", razon_social_emisor="Test",
            direccion_emisor="Calle 1", fecha_emision="11-07-2026",
        ),
        comprador=Comprador32(),
        totales=Totales(
            monto_total="590.00", monto_gravado_i1="500.00",
            total_itbis="90.00", itbis1=18,
        ),
        items=[Item(
            numero_linea=1, indicador_facturacion=1, nombre_item="Item",
            indicador_bien_o_servicio=1, cantidad_item="1",
            precio_unitario_item="500.00", monto_item="500.00",
        )],
        fecha_hora_firma="11-07-2026 12:00:00",
    )
    return ecf32_to_xml(doc)


class MarcarObservadoTests(APITestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(rnc="10100000001", razon_social="Test")
        self.doc = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=32, encf="B0100000001",
            estado=EstadoDocumento.ENVIADO, fecha_emision=date.today(),
        )

    def test_transition_enviado_to_observado(self):
        dgii_resp = {"estado": "Observado", "mensaje": "En observación"}
        self.doc.marcar_observado(dgii_response=dgii_resp)
        self.doc.refresh_from_db()
        self.assertEqual(self.doc.estado, EstadoDocumento.OBSERVADO)
        self.assertEqual(self.doc.dgii_response, dgii_resp)
        self.assertIsNotNone(self.doc.observado_en)

    def test_sets_timestamp(self):
        before = timezone.now()
        self.doc.marcar_observado()
        after = timezone.now()
        self.doc.refresh_from_db()
        self.assertGreaterEqual(self.doc.observado_en, before)
        self.assertLessEqual(self.doc.observado_en, after)

    def test_fails_from_borrador(self):
        self.doc.estado = EstadoDocumento.BORRADOR
        self.doc.save(update_fields=["estado"])
        with self.assertRaises(ValueError):
            self.doc.marcar_observado()

    def test_fails_from_firmado(self):
        self.doc.estado = EstadoDocumento.FIRMADO
        self.doc.save(update_fields=["estado"])
        with self.assertRaises(ValueError):
            self.doc.marcar_observado()

    def test_fails_from_aceptado(self):
        self.doc.estado = EstadoDocumento.ACEPTADO
        self.doc.save(update_fields=["estado"])
        with self.assertRaises(ValueError):
            self.doc.marcar_observado()

    def test_fails_from_rechazado(self):
        self.doc.estado = EstadoDocumento.RECHAZADO
        self.doc.save(update_fields=["estado"])
        with self.assertRaises(ValueError):
            self.doc.marcar_observado()

    def test_fails_from_observado(self):
        self.doc.marcar_observado()
        with self.assertRaises(ValueError):
            self.doc.marcar_observado()

    def test_fails_from_anulado(self):
        self.doc.estado = EstadoDocumento.ANULADO
        self.doc.save(update_fields=["estado"])
        with self.assertRaises(ValueError):
            self.doc.marcar_observado()


class MarcarAnuladoTests(APITestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(rnc="10100000002", razon_social="Test")
        self.doc = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=32, encf="B0100000002",
            estado=EstadoDocumento.ACEPTADO, fecha_emision=date.today(),
        )

    def test_transition_aceptado_to_anulado(self):
        dgii_resp = {"anulacion": {"codigo": 1}}
        self.doc.marcar_anulado(motivo="Error en montos", dgii_response=dgii_resp)
        self.doc.refresh_from_db()
        self.assertEqual(self.doc.estado, EstadoDocumento.ANULADO)
        self.assertEqual(self.doc.dgii_response, dgii_resp)
        self.assertIsNotNone(self.doc.anulado_en)

    def test_sets_timestamp(self):
        before = timezone.now()
        self.doc.marcar_anulado(motivo="Test")
        after = timezone.now()
        self.doc.refresh_from_db()
        self.assertGreaterEqual(self.doc.anulado_en, before)
        self.assertLessEqual(self.doc.anulado_en, after)

    def test_default_dgii_response(self):
        self.doc.marcar_anulado(motivo="Motivo de prueba")
        self.doc.refresh_from_db()
        self.assertEqual(
            self.doc.dgii_response,
            {"anulacion": {"motivo": "Motivo de prueba"}},
        )

    def test_requires_motivo(self):
        with self.assertRaises(ValueError):
            self.doc.marcar_anulado(motivo="")
        with self.assertRaises(ValueError):
            self.doc.marcar_anulado(motivo=None)

    def test_motivo_not_persisted_when_empty(self):
        with self.assertRaises(ValueError):
            self.doc.marcar_anulado(motivo="")
        self.doc.refresh_from_db()
        self.assertEqual(self.doc.estado, EstadoDocumento.ACEPTADO)

    def test_fails_from_borrador(self):
        self.doc.estado = EstadoDocumento.BORRADOR
        self.doc.save(update_fields=["estado"])
        with self.assertRaises(ValueError):
            self.doc.marcar_anulado(motivo="Test")

    def test_fails_from_firmado(self):
        self.doc.estado = EstadoDocumento.FIRMADO
        self.doc.save(update_fields=["estado"])
        with self.assertRaises(ValueError):
            self.doc.marcar_anulado(motivo="Test")

    def test_fails_from_enviado(self):
        self.doc.estado = EstadoDocumento.ENVIADO
        self.doc.save(update_fields=["estado"])
        with self.assertRaises(ValueError):
            self.doc.marcar_anulado(motivo="Test")

    def test_fails_from_rechazado(self):
        self.doc.estado = EstadoDocumento.RECHAZADO
        self.doc.save(update_fields=["estado"])
        with self.assertRaises(ValueError):
            self.doc.marcar_anulado(motivo="Test")

    def test_fails_from_observado(self):
        self.doc.estado = EstadoDocumento.OBSERVADO
        self.doc.save(update_fields=["estado"])
        with self.assertRaises(ValueError):
            self.doc.marcar_anulado(motivo="Test")

    def test_irreversible(self):
        self.doc.marcar_anulado(motivo="Irreversible")
        self.doc.refresh_from_db()
        self.assertEqual(self.doc.estado, EstadoDocumento.ANULADO)

        with self.assertRaises(ValueError):
            self.doc.marcar_aceptado()
        with self.assertRaises(ValueError):
            self.doc.marcar_rechazado()
        with self.assertRaises(ValueError):
            self.doc.marcar_observado()
        with self.assertRaises(ValueError):
            self.doc.marcar_anulado(motivo="Otra vez")


class AnularAPITests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user("u", password="p")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.tenant = Tenant.objects.create(rnc="10100000003", razon_social="Test")
        UserProfile.objects.create(user=self.user, tenant=self.tenant, rol=RolChoices.EMISOR)
        self.doc = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=32, encf="E320000000003",
            estado=EstadoDocumento.ACEPTADO, fecha_emision=date.today(),
            xml_unsigned=_build_32_unsigned(),
        )
        SecuenciaNCF.objects.create(
            tenant=self.tenant, tipo_documento=34,
            rango_inicio=1, rango_fin=1000, proximo_numero=1,
            fecha_vencimiento=date.today() + timedelta(days=365), activa=True,
        )
        p12_data, key, cert = _create_test_p12_bytes()
        CertificadoDigital.objects.create(
            tenant=self.tenant,
            certificado_cifrado=encrypt_bytes(p12_data),
            password_cifrado=encrypt_text("pass123"),
            emisor_cn="Test Corp",
            estado="activo",
            fecha_activacion=cert.not_valid_before_utc,
            fecha_vencimiento=cert.not_valid_after_utc,
        )

    def test_anular_emite_nota_credito_y_anula(self):
        with patch("ecf_dgii_client.client.submit_ecf") as mock_submit:
            mock_submit.return_value = {"trackId": "TRK-NC", "codigo": 1}
            resp = self.client.post(
                f"/api/documentos/{self.doc.pk}/anular/",
                data={"token": "fake-token", "motivo": "Error en factura"},
                format="json",
            )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.doc.refresh_from_db()
        self.assertEqual(self.doc.estado, EstadoDocumento.ANULADO)
        self.assertIsNotNone(self.doc.anulado_en)
        mock_submit.assert_called_once()

        nc = DocumentoECF.objects.get(tipo_documento=34)
        self.assertEqual(nc.estado, EstadoDocumento.ENVIADO)
        self.assertEqual(nc.track_id, "TRK-NC")
        self.assertNotEqual(nc.encf, self.doc.encf)
        self.assertIn("nota_credito", resp.data)
        self.assertEqual(resp.data["nota_credito"]["encf"], nc.encf)

    def test_nota_credito_referencia_al_original(self):
        from lxml import etree

        with patch("ecf_dgii_client.client.submit_ecf") as mock_submit:
            mock_submit.return_value = {"trackId": "TRK-NC", "codigo": 1}
            resp = self.client.post(
                f"/api/documentos/{self.doc.pk}/anular/",
                data={"token": "fake-token", "motivo": "Error en factura"},
                format="json",
            )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        nc = DocumentoECF.objects.get(tipo_documento=34)
        root = etree.fromstring(nc.xml_unsigned)
        ref = root.find("InformacionReferencia")
        self.assertEqual(ref.find("NCFModificado").text, "E320000000003")
        self.assertEqual(ref.find("CodigoModificacion").text, "1")
        self.assertEqual(ref.find("RazonModificacion").text, "Error en factura")
        self.assertEqual(
            root.find("Encabezado/IdDoc/IndicadorNotaCredito").text, "0",
        )

    def test_anular_wrong_estado(self):
        self.doc.estado = EstadoDocumento.ENVIADO
        self.doc.save(update_fields=["estado"])
        resp = self.client.post(
            f"/api/documentos/{self.doc.pk}/anular/",
            data={"token": "fake-token", "motivo": "Error"},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("anular", resp.data["error"].lower())

    def test_anular_missing_motivo(self):
        resp = self.client.post(
            f"/api/documentos/{self.doc.pk}/anular/",
            data={"token": "fake-token"},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_anular_dgii_error(self):
        """Error inesperado al enviar: 400, original intacto y la NC queda
        persistida en FIRMADO (el e-NCF reservado no se pierde)."""
        with patch("ecf_dgii_client.client.submit_ecf") as mock_submit:
            mock_submit.side_effect = Exception("DGII rechazó la Nota de Crédito")
            resp = self.client.post(
                f"/api/documentos/{self.doc.pk}/anular/",
                data={"token": "fake-token", "motivo": "Error"},
                format="json",
            )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("error", resp.data)
        self.doc.refresh_from_db()
        self.assertEqual(self.doc.estado, EstadoDocumento.ACEPTADO)
        nc = DocumentoECF.objects.get(tipo_documento=34)
        self.assertEqual(nc.estado, EstadoDocumento.FIRMADO)

    def test_anular_sin_secuencia_34(self):
        SecuenciaNCF.objects.filter(tenant=self.tenant, tipo_documento=34).delete()
        resp = self.client.post(
            f"/api/documentos/{self.doc.pk}/anular/",
            data={"token": "fake-token", "motivo": "Error"},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Nota de Crédito", resp.data["error"])

    def test_anular_from_borrador(self):
        self.doc.estado = EstadoDocumento.BORRADOR
        self.doc.save(update_fields=["estado"])
        resp = self.client.post(
            f"/api/documentos/{self.doc.pk}/anular/",
            data={"token": "fake-token", "motivo": "Error"},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)


class ObservarAPITests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user("u", password="p")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.tenant = Tenant.objects.create(rnc="10100000004", razon_social="Test")
        UserProfile.objects.create(user=self.user, tenant=self.tenant, rol=RolChoices.EMISOR)
        self.doc = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=32, encf="B0100000004",
            estado=EstadoDocumento.ENVIADO, fecha_emision=date.today(),
        )

    def test_observar_success(self):
        resp = self.client.post(
            f"/api/documentos/{self.doc.pk}/observar/",
            data={"dgii_response": {"estado": "Observado"}},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.doc.refresh_from_db()
        self.assertEqual(self.doc.estado, EstadoDocumento.OBSERVADO)
        self.assertIsNotNone(self.doc.observado_en)

    def test_observar_wrong_estado(self):
        self.doc.estado = EstadoDocumento.ACEPTADO
        self.doc.save(update_fields=["estado"])
        resp = self.client.post(
            f"/api/documentos/{self.doc.pk}/observar/",
            data={},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_observar_from_anulado(self):
        self.doc.estado = EstadoDocumento.ANULADO
        self.doc.save(update_fields=["estado"])
        resp = self.client.post(
            f"/api/documentos/{self.doc.pk}/observar/",
            data={},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
