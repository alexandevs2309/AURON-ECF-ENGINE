"""Tests for error scenarios and edge cases."""
from datetime import date
from django.contrib.auth.models import User
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from ecf_api.idempotency import clear_all
from ecf_data.models import (
    DocumentoECF, EstadoDocumento, RolChoices, Tenant, UserProfile,
)


class EdgeCaseTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user("u", password="p")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.tenant = Tenant.objects.create(rnc="101234567", razon_social="T")
        UserProfile.objects.create(user=self.user, tenant=self.tenant, rol=RolChoices.EMISOR)
        clear_all()

    def test_unauthenticated_denied(self):
        c = APIClient()
        resp = c.get("/api/documentos/")
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_send_unsigned_fails(self):
        doc = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=31,
            encf="B010000000001", fecha_emision=date.today(),
            estado=EstadoDocumento.FIRMADO,
        )
        resp = self.client.post(f"/api/documentos/{doc.pk}/enviar/", {"token": "t"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_accept_borrador_fails(self):
        doc = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=31,
            encf="B010000000001", fecha_emision=date.today(),
        )
        resp = self.client.post(f"/api/documentos/{doc.pk}/aceptar/")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_anular_enviado_fails(self):
        doc = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=31,
            encf="B010000000001", fecha_emision=date.today(),
            estado=EstadoDocumento.ENVIADO,
        )
        resp = self.client.post(f"/api/documentos/{doc.pk}/anular/", {"token": "t", "motivo": "x"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_rfce_wrong_type_fails(self):
        doc = DocumentoECF.objects.create(
            tenant=self.tenant, tipo_documento=31,
            encf="B010000000001", fecha_emision=date.today(),
            estado=EstadoDocumento.ENVIADO, xml_signed=b"<ECF/>",
        )
        resp = self.client.post(f"/api/documentos/{doc.pk}/rfce/", {"token": "t"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
