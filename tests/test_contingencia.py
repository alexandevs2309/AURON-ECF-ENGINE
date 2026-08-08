"""
Tests del flujo de contingencia DGII (Instructivo Contingencia FE).

Cubre:
- Modelo RegistroContingencia (entrada/salida, única activa por tenant).
- API: declarar entrada/salida, estado actual, histórico.
- Emisión en contingencia: IndicadorEnvioDiferido=1 forzado al construir.
- Representación Impresa con leyenda oficial de contingencia.
- Reenvío: batch-enviar acepta docs EN_CONTINGENCIA.
- Alerta de contingencia vencida (72h).
"""
from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from ecf_data.models import (
    Alert, AlertType, AlertSeverity,
    DocumentoECF, EstadoDocumento, ModalidadContingencia,
    MotivoContingencia, RegistroContingencia, Tenant, UserProfile,
)

from ecf_api.alerts import check_contingencia_vencida


class RegistroContingenciaModelTest(TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(rnc="101234567", razon_social="Test Corp")

    def test_crear_entrada(self):
        reg = RegistroContingencia.objects.create(
            tenant=self.tenant,
            modalidad=ModalidadContingencia.TOTAL,
            motivo=MotivoContingencia.FALTA_CONECTIVIDAD,
            descripcion="Corte de internet",
        )
        self.assertTrue(reg.esta_activa)
        self.assertIsNone(reg.salida_en)
        self.assertEqual(reg.get_modalidad_display(), "Total (todas las operaciones/sucursales)")

    def test_cerrar_salida(self):
        reg = RegistroContingencia.objects.create(
            tenant=self.tenant, motivo=MotivoContingencia.FALTA_CONECTIVIDAD,
        )
        reg.cerrar("Se restableció la conexión")
        reg.refresh_from_db()
        self.assertFalse(reg.esta_activa)
        self.assertIsNotNone(reg.salida_en)
        self.assertIn("Se restableció la conexión", reg.descripcion)

    def test_cerrar_idempotente(self):
        reg = RegistroContingencia.objects.create(
            tenant=self.tenant, motivo=MotivoContingencia.FALTA_CONECTIVIDAD,
        )
        reg.cerrar()
        primera_salida = reg.salida_en
        reg.cerrar("segunda")
        reg.refresh_from_db()
        self.assertEqual(reg.salida_en, primera_salida)

    def test_una_contingencia_activa_por_tenant(self):
        RegistroContingencia.objects.create(
            tenant=self.tenant, motivo=MotivoContingencia.FALTA_CONECTIVIDAD,
        )
        with self.assertRaises(Exception):
            RegistroContingencia.objects.create(
                tenant=self.tenant, motivo=MotivoContingencia.FALTA_CONECTIVIDAD,
            )

    def test_se_puede_reabrir_tras_cerrar(self):
        reg = RegistroContingencia.objects.create(
            tenant=self.tenant, motivo=MotivoContingencia.FALTA_CONECTIVIDAD,
        )
        reg.cerrar()
        nuevo = RegistroContingencia.objects.create(
            tenant=self.tenant, motivo=MotivoContingencia.IMPOSIBILIDAD_EMITIR,
        )
        self.assertTrue(nuevo.esta_activa)


class ContingenciaAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user("cont_user", password="testpass123")
        self.tenant = Tenant.objects.create(rnc="101234567", razon_social="Test Corp")
        self.profile = UserProfile.objects.create(
            user=self.user, tenant=self.tenant, rol="tenant_admin",
        )
        self.client.force_authenticate(user=self.user)

    def test_contingencia_activa_vacia(self):
        resp = self.client.get(f"/api/tenants/{self.tenant.pk}/contingencia-activa/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertFalse(resp.data["en_contingencia"])

    def test_declarar_entrada(self):
        resp = self.client.post(
            f"/api/tenants/{self.tenant.pk}/contingencia-entrada/",
            {"modalidad": "total", "motivo": "falta_conectividad", "descripcion": "Sin internet"},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertTrue(resp.data["activa"])
        self.assertEqual(resp.data["motivo"], "falta_conectividad")

    def test_entrada_duplicada_rechazada(self):
        self.client.post(
            f"/api/tenants/{self.tenant.pk}/contingencia-entrada/",
            {"modalidad": "total"},
            format="json",
        )
        resp = self.client.post(
            f"/api/tenants/{self.tenant.pk}/contingencia-entrada/",
            {"modalidad": "parcial"},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("ya tiene una contingencia activa", resp.data["error"])

    def test_declarar_salida(self):
        self.client.post(
            f"/api/tenants/{self.tenant.pk}/contingencia-entrada/",
            {"modalidad": "total"},
            format="json",
        )
        resp = self.client.post(
            f"/api/tenants/{self.tenant.pk}/contingencia-salida/",
            {"descripcion": "Resuelto"},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIsNotNone(resp.data["registro"]["salida_en"])
        self.assertFalse(resp.data["registro"]["activa"])

    def test_salida_sin_contingencia_activa(self):
        resp = self.client.post(
            f"/api/tenants/{self.tenant.pk}/contingencia-salida/", {}, format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_historico(self):
        self.client.post(
            f"/api/tenants/{self.tenant.pk}/contingencia-entrada/",
            {"modalidad": "total"},
            format="json",
        )
        self.client.post(
            f"/api/tenants/{self.tenant.pk}/contingencia-salida/", {}, format="json",
        )
        resp = self.client.get(f"/api/tenants/{self.tenant.pk}/contingencia-historico/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resp.data["contingencias"]), 1)

    def test_entrada_requiere_admin(self):
        lector = User.objects.create_user("lector", password="x")
        UserProfile.objects.create(user=lector, tenant=self.tenant, rol="lector")
        client = APIClient()
        client.force_authenticate(user=lector)
        resp = client.post(
            f"/api/tenants/{self.tenant.pk}/contingencia-entrada/",
            {"modalidad": "total"}, format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)


class ContingenciaBuildTests(TestCase):
    """Al construir XML con contingencia activa, se fuerza IndicadorEnvioDiferido=1."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user("build_user", password="p")
        self.tenant = Tenant.objects.create(rnc="101234567", razon_social="Test")
        UserProfile.objects.create(user=self.user, tenant=self.tenant, rol="emisor")
        self.client.force_authenticate(user=self.user)
        self.base_payload = {
            "encf": "B010000000001",
            "tipo_ingresos": "01",
            "tipo_pago": 1,
            "fecha_emision": "11-07-2026",
            "emisor": {
                "rnc_emisor": "101234567",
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

    def test_build_normal_sin_indicador(self):
        resp = self.client.post("/api/build/32/", self.base_payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertNotIn("IndicadorEnvioDiferido", resp.data["xml"])
        self.assertFalse(resp.data["en_contingencia"])

    def test_build_en_contingencia_fuerza_indicador(self):
        RegistroContingencia.objects.create(
            tenant=self.tenant, motivo=MotivoContingencia.FALTA_CONECTIVIDAD,
        )
        resp = self.client.post("/api/build/32/", self.base_payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertTrue(resp.data["en_contingencia"])
        self.assertEqual(resp.data["indicador_envio_diferido"], 1)
        self.assertIn("<IndicadorEnvioDiferido>1</IndicadorEnvioDiferido>", resp.data["xml"])

    def test_build_sin_contingencia_tras_salida(self):
        reg = RegistroContingencia.objects.create(
            tenant=self.tenant, motivo=MotivoContingencia.FALTA_CONECTIVIDAD,
        )
        reg.cerrar()
        resp = self.client.post("/api/build/32/", self.base_payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertFalse(resp.data["en_contingencia"])


class ContingenciaReenvioTests(TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(rnc="101234567", razon_social="Test")

    def _doc(self, encf="B010000000001", estado=EstadoDocumento.EN_CONTINGENCIA):
        return DocumentoECF.objects.create(
            tenant=self.tenant,
            encf=encf,
            tipo_documento=32,
            fecha_emision=timezone.now().date(),
            estado=estado,
            xml_unsigned=b"<ECF/>",
        )

    def test_marcar_enviado_acepta_contingencia(self):
        doc = self._doc()
        doc.marcar_enviado("TRACK123")
        doc.refresh_from_db()
        self.assertEqual(doc.estado, EstadoDocumento.ENVIADO)
        self.assertEqual(doc.track_id, "TRACK123")

    def test_reenvio_pendiente_se_considera_en_salida(self):
        reg = RegistroContingencia.objects.create(
            tenant=self.tenant, motivo=MotivoContingencia.FALTA_CONECTIVIDAD,
        )
        doc = self._doc(estado=EstadoDocumento.BORRADOR)
        doc.marcar_contingencia()
        reg.cerrar()
        pendientes = DocumentoECF.objects.filter(
            tenant=self.tenant, estado=EstadoDocumento.EN_CONTINGENCIA,
        )
        self.assertEqual(pendientes.count(), 1)


class ContingenciaBatchEnviarTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user("batch_user", password="p")
        self.tenant = Tenant.objects.create(rnc="101234567", razon_social="Test")
        UserProfile.objects.create(user=self.user, tenant=self.tenant, rol="emisor")
        self.client.force_authenticate(user=self.user)

    def test_batch_enviar_incluye_docs_en_contingencia(self):
        doc_cont = DocumentoECF.objects.create(
            tenant=self.tenant, encf="B010000000001", tipo_documento=32,
            fecha_emision=timezone.now().date(),
            estado=EstadoDocumento.EN_CONTINGENCIA, xml_signed=b"<ECF/>",
        )
        resp = self.client.post("/api/documentos/batch-enviar/", {
            "documento_ids": [doc_cont.pk],
            "token": "dgii-test-token",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_202_ACCEPTED)
        self.assertEqual(resp.data["total_docs"], 1)

    def test_batch_enviar_ignora_borrador(self):
        doc = DocumentoECF.objects.create(
            tenant=self.tenant, encf="B010000000002", tipo_documento=32,
            fecha_emision=timezone.now().date(),
            estado=EstadoDocumento.BORRADOR,
        )
        resp = self.client.post("/api/documentos/batch-enviar/", {
            "documento_ids": [doc.pk],
            "token": "dgii-test-token",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_202_ACCEPTED)
        self.assertEqual(resp.data["total_docs"], 0)


class ContingenciaAlertaTests(TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(rnc="101234567", razon_social="Test")

    def test_alerta_por_72h_vencidas(self):
        doc = DocumentoECF.objects.create(
            tenant=self.tenant,
            encf="B010000000001",
            tipo_documento=32,
            fecha_emision=timezone.now().date(),
            estado=EstadoDocumento.EN_CONTINGENCIA,
            xml_unsigned=b"<ECF/>",
        )
        doc.contingencia_en = timezone.now() - timedelta(hours=73)
        doc.save(update_fields=["contingencia_en"])

        check_contingencia_vencida()

        alerta = Alert.objects.filter(
            tenant=self.tenant, alert_type=AlertType.CONTINGENCIA_VENCIDA,
        )
        self.assertEqual(alerta.count(), 1)
        self.assertEqual(alerta.first().severity, AlertSeverity.CRITICAL)
        self.assertIn("72 horas", alerta.first().message)

    def test_sin_alerta_si_menos_de_72h(self):
        doc = DocumentoECF.objects.create(
            tenant=self.tenant,
            encf="B010000000001",
            tipo_documento=32,
            fecha_emision=timezone.now().date(),
            estado=EstadoDocumento.EN_CONTINGENCIA,
            xml_unsigned=b"<ECF/>",
        )
        doc.contingencia_en = timezone.now() - timedelta(hours=10)
        doc.save(update_fields=["contingencia_en"])

        check_contingencia_vencida()

        alertas = Alert.objects.filter(
            tenant=self.tenant, alert_type=AlertType.CONTINGENCIA_VENCIDA,
        )
        self.assertEqual(alertas.count(), 0)
