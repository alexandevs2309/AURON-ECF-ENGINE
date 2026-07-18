"""
Tests para las funcionalidades de Anulación (DGII void) y Observado (DGII observed).

Cubre:
- Transiciones de modelo: marcar_observado, marcar_anulado
- Validaciones de estado y motivo
- Endpoints API: anular, observar
- Irreversibilidad de la anulación
"""
from datetime import date
from unittest.mock import patch

from django.contrib.auth.models import User
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from ecf_data.models import (
    DocumentoECF,
    EstadoDocumento,
    RolChoices,
    Tenant,
    UserProfile,
)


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
            tenant=self.tenant, tipo_documento=32, encf="B0100000003",
            estado=EstadoDocumento.ACEPTADO, fecha_emision=date.today(),
        )

    def test_anular_success(self):
        with patch("ecf_dgii_client.client.anular_ecf") as mock_anular:
            mock_anular.return_value = {"codigo": 1, "mensaje": "Anulado"}
            resp = self.client.post(
                f"/api/documentos/{self.doc.pk}/anular/",
                data={"token": "fake-token", "motivo": "Error en factura"},
                format="json",
            )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.doc.refresh_from_db()
        self.assertEqual(self.doc.estado, EstadoDocumento.ANULADO)
        self.assertIsNotNone(self.doc.anulado_en)
        mock_anular.assert_called_once()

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
        with patch("ecf_dgii_client.client.anular_ecf") as mock_anular:
            mock_anular.side_effect = Exception("DGII rechazó la anulación")
            resp = self.client.post(
                f"/api/documentos/{self.doc.pk}/anular/",
                data={"token": "fake-token", "motivo": "Error"},
                format="json",
            )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("error", resp.data)
        self.doc.refresh_from_db()
        self.assertEqual(self.doc.estado, EstadoDocumento.ACEPTADO)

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
