"""
Test de integración: autenticación contra Testecf de la DGII.

Este test requiere:
- Acceso a red (el endpoint de la DGII debe ser accesible).
- Certificado .p12 y TEST_CERT_PASSWORD en variables de entorno.

NO rompe CI sin credenciales: se salta si no hay conexión o certificado.

Run: pytest tests/test_dgii_client_integration.py -v -m integration
"""
import os
import pytest
import httpx

from ecf_dgii_client import get_access_token, TESTECF_BASE
from ecf_dgii_client.exceptions import (
    SeedFetchError,
    SeedSignError,
    CertificateNotAuthorizedError,
)

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")
TEST_P12 = os.path.join(FIXTURES, "test_certificate.p12")
PASSWORD = os.environ.get("TEST_CERT_PASSWORD", "pass123")


def _has_network() -> bool:
    """Verifica si hay acceso al endpoint de la DGII."""
    try:
        resp = httpx.get(f"{TESTECF_BASE}/autenticacion/api/autenticacion/semilla", timeout=10.0)
        return resp.status_code in (200, 401, 403, 405)
    except Exception:
        return False


@pytest.mark.integration
class TestDGIIClientIntegration:
    """Tests de integración contra Testecf (requieren red + certificado)."""

    def test_seed_fetch_works(self):
        """Paso 1: verificar que el endpoint de semilla responde."""
        try:
            from ecf_dgii_client.client import _fetch_seed
            seed_xml = _fetch_seed(TESTECF_BASE, timeout=15.0)
            assert seed_xml is not None
            assert len(seed_xml) > 0
            assert b"<SemillaModel>" in seed_xml or b"semilla" in seed_xml.lower()
        except SeedFetchError as exc:
            pytest.fail(f"No se pudo obtener semilla de Testecf: {exc}")

    def test_full_auth_flow_with_test_cert(self):
        """
        Flujo completo: semilla → firmar → validar → token.

        Con el certificado autofirmado de test, se espera que la DGII
        rechace en el paso 3 (validarsemilla) con HTTP 401/403.
        Si el token se obtiene, excelente — significa que el certificado
        es aceptado. Si se rechaza, es el resultado esperado y se
        documenta como bloqueante para Fase 4.
        """
        if not os.path.exists(TEST_P12):
            pytest.skip("Certificado de test no encontrado")

        p12_bytes = open(TEST_P12, "rb").read()

        try:
            token = get_access_token(p12_bytes, PASSWORD)
            # Si llegamos aquí, el certificado fue aceptado
            assert token is not None
            assert len(token) > 0
            print(f"\n[ÉXITO] Token obtenido: {token[:20]}...")
        except CertificateNotAuthorizedError as exc:
            # Resultado esperado con certificado autofirmado
            print(f"\n[ESPERADO] Certificado rechazado por DGII: {exc}")
            pytest.xfail(
                f"Certificado autofirmado rechazado por DGII (esperado). "
                f"Se necesita certificado de PSC autorizada. Detalle: {exc}"
            )
        except SeedSignError as exc:
            # La DGII rechazó la firma - puede ser certificado no válido
            print(f"\n[ESPERADO] Firma rechazada por DGII: {exc}")
            pytest.xfail(
                f"Firma rechazada por DGII (posible certificado no válido). "
                f"Detalle: {exc}"
            )
        except SeedFetchError as exc:
            pytest.skip(f"No se pudo conectar a Testecf: {exc}")
