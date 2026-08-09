"""
Test de integración MANUAL contra el ambiente TESTECF real de la DGII.

Flujo completo de punta a punta:
1. Autenticación (get_access_token) contra TESTECF_BASE.
2. Construcción de un e-CF tipo 32 mínimo válido.
3. Firma digital (sign_ecf).
4. Envío a la DGII (submit_ecf) y obtención del TrackId.
5. Consulta de resultado (query_result_by_trackid).
6. Aserción: el estado NO es RECHAZADO.

NO corre en CI automático: se salta por defecto salvo que se definan
ECF_TEST_P12_PATH y ECF_TEST_P12_PASSWORD (certificado real de una PSC
autorizada en el ambiente de pre-certificación).

Run manual:
    export ECF_TEST_P12_PATH=/ruta/al/certificado.p12
    export ECF_TEST_P12_PASSWORD=password_del_p12
    pytest tests/test_integration_ecf_submit.py -v -s

Ver tests/README_INTEGRATION.md para detalles y frecuencia recomendada.
"""
import os
import pytest
from datetime import datetime

from ecf_builder import ecf32_to_xml
from ecf_builder.models import (
    ECF32,
    IdDoc,
    Emisor,
    Comprador32,
    Totales,
    Item,
)
from ecf_signing import sign_ecf
from ecf_dgii_client import (
    get_access_token,
    submit_ecf,
    query_result_by_trackid,
    TESTECF_BASE,
)
from ecf_dgii_client.exceptions import DGIIClientError

AMBIENTE = 1  # AmbienteDGII.TEST = TESTECF

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not (
            os.environ.get("ECF_TEST_P12_PATH")
            and os.environ.get("ECF_TEST_P12_PASSWORD")
        ),
        reason=(
            "ECF_TEST_P12_PATH / ECF_TEST_P12_PASSWORD no definidos — "
            "requiere certificado real de Testecf (PSC autorizada)"
        ),
    ),
]


def _load_p12() -> bytes:
    """Carga el .p12 desde ECF_TEST_P12_PATH."""
    path = os.environ["ECF_TEST_P12_PATH"]
    if not os.path.exists(path):
        pytest.fail(f"ECF_TEST_P12_PATH apunta a un archivo inexistente: {path}")
    with open(path, "rb") as f:
        return f.read()


def _build_ecf32_minimo() -> bytes:
    """Construye y valida un e-CF tipo 32 mínimo (Factura de Consumo)."""
    doc = ECF32(
        id_doc=IdDoc(
            tipo_ecf=32,
            encf="E320000000001",
            tipo_ingresos="01",
            tipo_pago=1,
        ),
        emisor=Emisor(
            rnc_emisor="101234567",
            razon_social_emisor="Restaurante Test SRL",
            direccion_emisor="Av. Principal No. 1, Santo Domingo",
            fecha_emision=datetime.now().strftime("%d-%m-%Y"),
        ),
        comprador=Comprador32(),
        totales=Totales(
            monto_total="590.00",
            monto_gravado_i1="500.00",
            total_itbis="90.00",
            itbis1=18,
        ),
        items=[
            Item(
                numero_linea=1,
                indicador_facturacion=1,
                nombre_item="Pollo al horno",
                indicador_bien_o_servicio=2,
                cantidad_item="1",
                precio_unitario_item="500.00",
                monto_item="500.00",
            ),
        ],
        fecha_hora_firma=datetime.now().strftime("%d-%m-%Y %H:%M:%S"),
    )
    return ecf32_to_xml(doc)


def _fail_con_mensaje_dgii(exc: DGIIClientError) -> None:
    """Imprime el mensaje exacto de la DGII y falla el test con diagnóstico."""
    print(f"\n[DIAGNÓSTICO DGII] {exc}")
    pytest.fail(f"La DGII rechazó el paso: {exc}")


def test_flujo_completo_submit_y_consulta_no_rechazado():
    """Envía un e-CF tipo 32 a Testecf y verifica que NO sea RECHAZADO."""
    p12_bytes = _load_p12()
    password = os.environ["ECF_TEST_P12_PASSWORD"]

    # 1. Autenticación
    try:
        token = get_access_token(p12_bytes, password, ambiente=AMBIENTE)
    except DGIIClientError as exc:
        _fail_con_mensaje_dgii(exc)
    assert token, "get_access_token devolvió un token vacío"
    print(f"\n[OK] Token obtenido de {TESTECF_BASE}")

    # 2. Construir e-CF tipo 32 mínimo válido
    unsigned_xml = _build_ecf32_minimo()

    # 3. Firmar
    signed_xml = sign_ecf(unsigned_xml, p12_bytes, password)

    # 4. Enviar y obtener TrackId
    try:
        resp_submit = submit_ecf(signed_xml, token, ambiente=AMBIENTE)
    except DGIIClientError as exc:
        _fail_con_mensaje_dgii(exc)

    track_id = resp_submit.get("trackId") or resp_submit.get("trackid")
    assert track_id, f"submit_ecf no devolvió trackId: {resp_submit}"
    print(f"\n[OK] e-CF enviado, trackId = {track_id}")

    # 5. Consultar resultado por TrackId
    try:
        resultado = query_result_by_trackid(str(track_id), token, ambiente=AMBIENTE)
    except DGIIClientError as exc:
        _fail_con_mensaje_dgii(exc)

    print(f"\n[RESULTADO DGII] {resultado}")

    # 6. El estado no debe ser RECHAZADO
    estado = (resultado.get("estado") or "").upper()
    assert estado != "RECHAZADO", f"El e-CF fue RECHAZADO por la DGII: {resultado}"
    print(f"\n[ÉXITO] Estado del e-CF: {estado or '—'} (no RECHAZADO)")
