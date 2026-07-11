"""
Test de integración: build → sign → validate (sin relajación del XSD).

Flujo completo end-to-end:
1. Construir un e-CF con ecf_builder.
2. Firmar con ecf_signing.sign_ecf().
3. Validar el XML FIRMADO contra el XSD original de la DGII SIN usar
   _relax_signature_slot() — es decir, el XSD con <xs:any minOccurs="1"/>
   (el slot de Signature) intacto.

Si este test pasa, la integración fase 1 + fase 2 está verificada.
"""
import os
import pytest
from datetime import datetime
from lxml import etree

from ecf_builder import ecf31_to_xml, ecf32_to_xml, ecf33_to_xml, ecf34_to_xml
from ecf_builder.models import (
    ECF31, ECF32, ECF33, ECF34,
    IdDoc, IdDoc33, IdDoc34,
    Emisor, Comprador31, Comprador32, Totales, Item,
    InformacionReferencia,
)
from ecf_signing import sign_ecf

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")
TEST_P12 = os.path.join(FIXTURES, "test_certificate.p12")
PASSWORD = "pass123"
XSD_DIR = os.path.join(os.path.dirname(__file__), "..", "xsd")
NS_DSIG = "http://www.w3.org/2000/09/xmldsig#"


def _load_original_schema(tipo: int) -> etree.XMLSchema:
    """Carga el XSD ORIGINAL sin relajaciones — el mismo que usaría la DGII."""
    path = os.path.join(XSD_DIR, f"e-CF {tipo} v.1.0.xsd")
    with open(path, "rb") as f:
        return etree.XMLSchema(etree.parse(f))


def _make_ecf32() -> ECF32:
    return ECF32(
        id_doc=IdDoc(tipo_ecf=32, encf="E320000000001", tipo_ingresos="01", tipo_pago=1),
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


def _make_ecf31() -> ECF31:
    return ECF31(
        id_doc=IdDoc(
            tipo_ecf=31,
            encf="E310000000001",
            tipo_ingresos="01",
            tipo_pago=1,
            fecha_vencimiento_secuencia="31-12-2025",
        ),
        emisor=Emisor(
            rnc_emisor="101234567",
            razon_social_emisor="Restaurante Test SRL",
            direccion_emisor="Av. Principal No. 1, Santo Domingo",
            fecha_emision=datetime.now().strftime("%d-%m-%Y"),
        ),
        comprador=Comprador31(
            rnc_comprador="101234568",
            razon_social_comprador="Empresa Compradora SRL",
        ),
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
                nombre_item="Servicio de catering",
                indicador_bien_o_servicio=2,
                cantidad_item="1",
                precio_unitario_item="500.00",
                monto_item="500.00",
            ),
        ],
        fecha_hora_firma=datetime.now().strftime("%d-%m-%Y %H:%M:%S"),
    )


# ---------------------------------------------------------------------------
# Integration: build → sign → validate against ORIGINAL XSD
# ---------------------------------------------------------------------------

def test_ecf32_build_sign_validate():
    """ECF32: builder → signer → XSD original sin relajación."""
    p12_bytes = open(TEST_P12, "rb").read()

    # 1. Build
    unsigned_xml = ecf32_to_xml(_make_ecf32(), skip_validation=True)

    # 2. Sign
    signed_xml = sign_ecf(unsigned_xml, p12_bytes, PASSWORD)

    # 3. Validate against ORIGINAL XSD (with <xs:any minOccurs="1"/>)
    schema = _load_original_schema(32)
    signed_root = etree.fromstring(signed_xml)

    assert schema.validate(signed_root), (
        f"Signed ECF32 failed original XSD validation:\n"
        + "\n".join(str(e.message) for e in schema.error_log)
    )

    # Structural assertions
    sig = signed_root.find(f"{{{NS_DSIG}}}Signature")
    assert sig is not None, "<Signature> missing from signed XML"
    assert signed_root[-1].tag == f"{{{NS_DSIG}}}Signature", "<Signature> must be last child"
    assert signed_root.find("FechaHoraFirma") is not None


def test_ecf31_build_sign_validate():
    """ECF31: builder → signer → XSD original sin relajación."""
    p12_bytes = open(TEST_P12, "rb").read()

    # 1. Build
    unsigned_xml = ecf31_to_xml(_make_ecf31(), skip_validation=True)

    # 2. Sign
    signed_xml = sign_ecf(unsigned_xml, p12_bytes, PASSWORD)

    # 3. Validate against ORIGINAL XSD
    schema = _load_original_schema(31)
    signed_root = etree.fromstring(signed_xml)

    assert schema.validate(signed_root), (
        f"Signed ECF31 failed original XSD validation:\n"
        + "\n".join(str(e.message) for e in schema.error_log)
    )

    # Structural assertions
    sig = signed_root.find(f"{{{NS_DSIG}}}Signature")
    assert sig is not None, "<Signature> missing from signed XML"
    assert signed_root[-1].tag == f"{{{NS_DSIG}}}Signature", "<Signature> must be last child"
    assert signed_root.find("FechaHoraFirma") is not None
    assert signed_root.find("Encabezado/IdDoc/TipoeCF").text == "31"


# ---------------------------------------------------------------------------
# Factories para tipos 33 y 34
# ---------------------------------------------------------------------------

def _make_ecf33() -> ECF33:
    return ECF33(
        id_doc=IdDoc33(
            encf="E330000000001",
            fecha_vencimiento_secuencia="31-12-2025",
            tipo_ingresos="01",
            tipo_pago=1,
        ),
        emisor=Emisor(
            rnc_emisor="101234567",
            razon_social_emisor="Restaurante Test SRL",
            direccion_emisor="Av. Principal No. 1, Santo Domingo",
            fecha_emision=datetime.now().strftime("%d-%m-%Y"),
        ),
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
                nombre_item="Cargos adicionales",
                indicador_bien_o_servicio=2,
                cantidad_item="1",
                precio_unitario_item="500.00",
                monto_item="500.00",
            ),
        ],
        informacion_referencia=InformacionReferencia(
            ncf_modificado="B0100000001",
            fecha_ncf_modificado=datetime.now().strftime("%d-%m-%Y"),
            codigo_modificacion=3,
        ),
        fecha_hora_firma=datetime.now().strftime("%d-%m-%Y %H:%M:%S"),
    )


def _make_ecf34() -> ECF34:
    return ECF34(
        id_doc=IdDoc34(
            encf="E340000000001",
            indicador_nota_credito=0,
            tipo_ingresos="01",
            tipo_pago=1,
        ),
        emisor=Emisor(
            rnc_emisor="101234567",
            razon_social_emisor="Restaurante Test SRL",
            direccion_emisor="Av. Principal No. 1, Santo Domingo",
            fecha_emision=datetime.now().strftime("%d-%m-%Y"),
        ),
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
                nombre_item="Devolucion",
                indicador_bien_o_servicio=2,
                cantidad_item="1",
                precio_unitario_item="500.00",
                monto_item="500.00",
            ),
        ],
        informacion_referencia=InformacionReferencia(
            ncf_modificado="B0100000001",
            fecha_ncf_modificado=datetime.now().strftime("%d-%m-%Y"),
            codigo_modificacion=3,
        ),
        fecha_hora_firma=datetime.now().strftime("%d-%m-%Y %H:%M:%S"),
    )


# ---------------------------------------------------------------------------
# Integration: build → sign → validate — tipos 33 y 34
# ---------------------------------------------------------------------------

def test_ecf33_build_sign_validate():
    """ECF33: builder → signer → XSD original sin relajación."""
    p12_bytes = open(TEST_P12, "rb").read()

    # 1. Build
    unsigned_xml = ecf33_to_xml(_make_ecf33(), skip_validation=True)

    # 2. Sign
    signed_xml = sign_ecf(unsigned_xml, p12_bytes, PASSWORD, inject_fecha_hora_firma=False)

    # 3. Validate against ORIGINAL XSD
    schema = _load_original_schema(33)
    signed_root = etree.fromstring(signed_xml)

    assert schema.validate(signed_root), (
        f"Signed ECF33 failed original XSD validation:\n"
        + "\n".join(str(e.message) for e in schema.error_log)
    )

    # Structural assertions
    sig = signed_root.find(f"{{{NS_DSIG}}}Signature")
    assert sig is not None, "<Signature> missing from signed XML"
    assert signed_root[-1].tag == f"{{{NS_DSIG}}}Signature", "<Signature> must be last child"
    assert signed_root.find("FechaHoraFirma") is not None
    assert signed_root.find("Encabezado/IdDoc/TipoeCF").text == "33"
    assert signed_root.find("InformacionReferencia/NCFModificado").text == "B0100000001"


def test_ecf34_build_sign_validate():
    """ECF34: builder → signer → XSD original sin relajación."""
    p12_bytes = open(TEST_P12, "rb").read()

    # 1. Build
    unsigned_xml = ecf34_to_xml(_make_ecf34(), skip_validation=True)

    # 2. Sign
    signed_xml = sign_ecf(unsigned_xml, p12_bytes, PASSWORD, inject_fecha_hora_firma=False)

    # 3. Validate against ORIGINAL XSD
    schema = _load_original_schema(34)
    signed_root = etree.fromstring(signed_xml)

    assert schema.validate(signed_root), (
        f"Signed ECF34 failed original XSD validation:\n"
        + "\n".join(str(e.message) for e in schema.error_log)
    )

    # Structural assertions
    sig = signed_root.find(f"{{{NS_DSIG}}}Signature")
    assert sig is not None, "<Signature> missing from signed XML"
    assert signed_root[-1].tag == f"{{{NS_DSIG}}}Signature", "<Signature> must be last child"
    assert signed_root.find("FechaHoraFirma") is not None
    assert signed_root.find("Encabezado/IdDoc/TipoeCF").text == "34"
    assert signed_root.find("Encabezado/IdDoc/IndicadorNotaCredito").text == "0"
