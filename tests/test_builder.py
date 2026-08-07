"""
Tests de ecf_builder — tipos 31, 32, 33 y 34.
No requieren fixtures externos ni variables de entorno.
"""
import pytest
from datetime import datetime
from lxml import etree

from ecf_builder import ecf31_to_xml, ecf32_to_xml, ecf33_to_xml, ecf34_to_xml, ECFValidationError, ECFMissingFieldError
from ecf_builder.models import (
    ECF31, ECF32, ECF33, ECF34,
    IdDoc, IdDoc33, IdDoc34,
    Emisor, Comprador31, Comprador32, Totales, Item,
    InformacionReferencia,
)

NOW = datetime.now().strftime("%d-%m-%Y %H:%M:%S")
TODAY = datetime.now().strftime("%d-%m-%Y")


# ---------------------------------------------------------------------------
# Fixtures de datos mínimos válidos
# ---------------------------------------------------------------------------

def _id_doc_31():
    return IdDoc(
        tipo_ecf=31,
        encf="E310000000001",
        tipo_ingresos="01",
        tipo_pago=1,
        fecha_vencimiento_secuencia="31-12-2025",
    )


def _id_doc_32():
    return IdDoc(
        tipo_ecf=32,
        encf="E320000000001",
        tipo_ingresos="01",
        tipo_pago=1,
    )


def _emisor():
    return Emisor(
        rnc_emisor="101234567",
        razon_social_emisor="Restaurante Ejemplo SRL",
        direccion_emisor="Av. Principal No. 1, Santo Domingo",
        fecha_emision=TODAY,
    )


def _item():
    return Item(
        numero_linea=1,
        indicador_facturacion=1,
        nombre_item="Pollo al horno",
        indicador_bien_o_servicio=2,
        cantidad_item="1",
        precio_unitario_item="500.00",
        monto_item="500.00",
    )


def _totales():
    return Totales(
        monto_total="590.00",
        monto_gravado_i1="500.00",
        total_itbis="90.00",
        itbis1=18,
    )


# ---------------------------------------------------------------------------
# Tipo 31 — casos exitosos
# ---------------------------------------------------------------------------

def test_ecf31_builds_and_validates():
    doc = ECF31(
        id_doc=_id_doc_31(),
        emisor=_emisor(),
        comprador=Comprador31(
            rnc_comprador="101234568",
            razon_social_comprador="Empresa Compradora SRL",
        ),
        totales=_totales(),
        items=[_item()],
        fecha_hora_firma=NOW,
    )
    xml = ecf31_to_xml(doc)
    assert xml
    root = etree.fromstring(xml)
    assert root.tag == "ECF"
    assert root.find("Encabezado/IdDoc/TipoeCF").text == "31"
    assert root.find("Encabezado/IdDoc/eNCF").text == "E310000000001"
    assert root.find("FechaHoraFirma") is not None
    assert root.find("DetallesItems/Item/NombreItem").text == "Pollo al horno"


def test_ecf31_xml_passes_xsd():
    """El XML generado debe pasar la validación XSD sin errores."""
    doc = ECF31(
        id_doc=_id_doc_31(),
        emisor=_emisor(),
        comprador=Comprador31(
            rnc_comprador="101234568",
            razon_social_comprador="Empresa Compradora SRL",
        ),
        totales=_totales(),
        items=[_item()],
        fecha_hora_firma=NOW,
    )
    # Si lanza ECFValidationError el test falla con el mensaje del XSD
    ecf31_to_xml(doc)


# ---------------------------------------------------------------------------
# Tipo 32 — casos exitosos
# ---------------------------------------------------------------------------

def test_ecf32_builds_and_validates():
    doc = ECF32(
        id_doc=_id_doc_32(),
        emisor=_emisor(),
        comprador=Comprador32(),   # comprador completamente vacío es válido en 32
        totales=_totales(),
        items=[_item()],
        fecha_hora_firma=NOW,
    )
    xml = ecf32_to_xml(doc)
    root = etree.fromstring(xml)
    assert root.find("Encabezado/IdDoc/TipoeCF").text == "32"
    # FechaVencimientoSecuencia NO debe aparecer en tipo 32
    assert root.find("Encabezado/IdDoc/FechaVencimientoSecuencia") is None


def test_ecf32_with_comprador_data():
    doc = ECF32(
        id_doc=_id_doc_32(),
        emisor=_emisor(),
        comprador=Comprador32(
            rnc_comprador="10102368413",
            razon_social_comprador="Cliente Final",
        ),
        totales=_totales(),
        items=[_item()],
        fecha_hora_firma=NOW,
    )
    xml = ecf32_to_xml(doc)
    root = etree.fromstring(xml)
    assert root.find("Encabezado/Comprador/RNCComprador").text == "10102368413"


def test_ecf32_with_propina_legal():
    """Propina Legal (ImpuestoAdicional 001) debe emitirse según XSD."""
    from ecf_builder.models import ImpuestoAdicional
    totales = Totales(
        monto_total="590.00",
        monto_gravado_i1="500.00",
        total_itbis="90.00",
        itbis1=18,
        monto_impuesto_adicional="50.00",
        impuestos_adicionales=[
            ImpuestoAdicional(
                tipo_impuesto="001",
                tasa_impuesto_adicional="10.00",
                otros_impuestos_adicionales="50.00",
            ),
        ],
    )
    doc = ECF32(
        id_doc=_id_doc_32(),
        emisor=_emisor(),
        comprador=Comprador32(),
        totales=totales,
        items=[_item()],
        fecha_hora_firma=NOW,
    )
    xml = ecf32_to_xml(doc)
    root = etree.fromstring(xml)
    assert root.find("Encabezado/Totales/MontoImpuestoAdicional").text == "50.00"
    imp = root.find("Encabezado/Totales/ImpuestosAdicionales/ImpuestoAdicional")
    assert imp is not None
    assert imp.find("TipoImpuesto").text == "001"
    assert imp.find("TasaImpuestoAdicional").text == "10.00"
    assert imp.find("OtrosImpuestosAdicionales").text == "50.00"
    assert root.find("Encabezado/Totales/MontoTotal").text == "590.00"


def test_ecf32_propina_legal_passes_xsd():
    """Un e-CF 32 de restaurante con propina debe pasar el XSD oficial."""
    from ecf_builder.models import ImpuestoAdicional
    totales = Totales(
        monto_total="590.00",
        monto_gravado_i1="500.00",
        total_itbis="90.00",
        itbis1=18,
        monto_impuesto_adicional="50.00",
        impuestos_adicionales=[
            ImpuestoAdicional(
                tipo_impuesto="001",
                tasa_impuesto_adicional="10.00",
                otros_impuestos_adicionales="50.00",
            ),
        ],
    )
    doc = ECF32(
        id_doc=_id_doc_32(),
        emisor=_emisor(),
        comprador=Comprador32(),
        totales=totales,
        items=[_item()],
        fecha_hora_firma=NOW,
    )
    ecf32_to_xml(doc)



# ---------------------------------------------------------------------------
# Casos de error
# ---------------------------------------------------------------------------

def test_ecf31_missing_fecha_vencimiento_raises():
    id_doc = _id_doc_31()
    id_doc.fecha_vencimiento_secuencia = None
    doc = ECF31(
        id_doc=id_doc,
        emisor=_emisor(),
        comprador=Comprador31(
            rnc_comprador="101234568",
            razon_social_comprador="Empresa SRL",
        ),
        totales=_totales(),
        items=[_item()],
        fecha_hora_firma=NOW,
    )
    with pytest.raises(ECFMissingFieldError):
        ecf31_to_xml(doc)


def test_ecf31_invalid_encf_fails_xsd():
    """eNCF debe tener exactamente 13 caracteres — uno más debe fallar XSD."""
    id_doc = _id_doc_31()
    id_doc.encf = "E3100000000001"  # 14 chars
    doc = ECF31(
        id_doc=id_doc,
        emisor=_emisor(),
        comprador=Comprador31(
            rnc_comprador="101234568",
            razon_social_comprador="Empresa SRL",
        ),
        totales=_totales(),
        items=[_item()],
        fecha_hora_firma=NOW,
    )
    with pytest.raises(ECFValidationError):
        ecf31_to_xml(doc)


def test_ecf32_invalid_tipo_ecf_fails_xsd():
    """TipoeCF=99 no existe en el XSD."""
    id_doc = _id_doc_32()
    id_doc.tipo_ecf = 99
    doc = ECF32(
        id_doc=id_doc,
        emisor=_emisor(),
        comprador=Comprador32(),
        totales=_totales(),
        items=[_item()],
        fecha_hora_firma=NOW,
    )
    with pytest.raises(ECFValidationError):
        ecf32_to_xml(doc)


# ---------------------------------------------------------------------------
# Fixtures para tipos 33 y 34
# ---------------------------------------------------------------------------

def _informacion_referencia():
    return InformacionReferencia(
        ncf_modificado="B0100000001",
        fecha_ncf_modificado=TODAY,
        codigo_modificacion=3,   # Corrige montos
        rnc_otro_contribuyente="101234567",
        razon_modificacion="Correccion de montos en la factura original",
    )


def _id_doc_33():
    return IdDoc33(
        encf="E330000000001",
        fecha_vencimiento_secuencia="31-12-2025",
        tipo_ingresos="01",
        tipo_pago=1,
    )


def _id_doc_34():
    return IdDoc34(
        encf="E340000000001",
        indicador_nota_credito=0,
        tipo_ingresos="01",
        tipo_pago=1,
    )


# ---------------------------------------------------------------------------
# Tipo 33 — Nota de Débito — casos exitosos
# ---------------------------------------------------------------------------

def test_ecf33_builds_and_validates():
    doc = ECF33(
        id_doc=_id_doc_33(),
        emisor=_emisor(),
        totales=_totales(),
        items=[_item()],
        informacion_referencia=_informacion_referencia(),
        fecha_hora_firma=NOW,
    )
    xml = ecf33_to_xml(doc)
    assert xml
    root = etree.fromstring(xml)
    assert root.tag == "ECF"
    assert root.find("Encabezado/IdDoc/TipoeCF").text == "33"
    assert root.find("Encabezado/IdDoc/eNCF").text == "E330000000001"
    assert root.find("Encabezado/IdDoc/FechaVencimientoSecuencia") is not None
    assert root.find("FechaHoraFirma") is not None
    ir = root.find("InformacionReferencia")
    assert ir is not None
    assert ir.find("NCFModificado").text == "B0100000001"
    assert ir.find("CodigoModificacion").text == "3"


def test_ecf33_with_comprador():
    doc = ECF33(
        id_doc=_id_doc_33(),
        emisor=_emisor(),
        comprador=Comprador32(rnc_comprador="101234568", razon_social_comprador="Cliente SRL"),
        totales=_totales(),
        items=[_item()],
        informacion_referencia=_informacion_referencia(),
        fecha_hora_firma=NOW,
    )
    xml = ecf33_to_xml(doc)
    root = etree.fromstring(xml)
    assert root.find("Encabezado/Comprador/RNCComprador").text == "101234568"


# ---------------------------------------------------------------------------
# Tipo 34 — Nota de Crédito — casos exitosos
# ---------------------------------------------------------------------------

def test_ecf34_builds_and_validates():
    doc = ECF34(
        id_doc=_id_doc_34(),
        emisor=_emisor(),
        totales=_totales(),
        items=[_item()],
        informacion_referencia=_informacion_referencia(),
        fecha_hora_firma=NOW,
    )
    xml = ecf34_to_xml(doc)
    assert xml
    root = etree.fromstring(xml)
    assert root.tag == "ECF"
    assert root.find("Encabezado/IdDoc/TipoeCF").text == "34"
    assert root.find("Encabezado/IdDoc/eNCF").text == "E340000000001"
    assert root.find("Encabezado/IdDoc/IndicadorNotaCredito").text == "0"
    # type 34 NO tiene TerminoPago
    assert root.find("Encabezado/IdDoc/TerminoPago") is None
    assert root.find("FechaHoraFirma") is not None
    ir = root.find("InformacionReferencia")
    assert ir is not None
    assert ir.find("NCFModificado").text == "B0100000001"


def test_ecf34_with_comprador():
    doc = ECF34(
        id_doc=_id_doc_34(),
        emisor=_emisor(),
        comprador=Comprador32(rnc_comprador="101234568", razon_social_comprador="Cliente SRL"),
        totales=_totales(),
        items=[_item()],
        informacion_referencia=_informacion_referencia(),
        fecha_hora_firma=NOW,
    )
    xml = ecf34_to_xml(doc)
    root = etree.fromstring(xml)
    assert root.find("Encabezado/Comprador/RNCComprador").text == "101234568"


# ---------------------------------------------------------------------------
# Tipo 33 y 34 — casos de error
# ---------------------------------------------------------------------------

def test_ecf33_missing_fecha_vencimiento_raises():
    id_doc = _id_doc_33()
    id_doc.fecha_vencimiento_secuencia = ""
    doc = ECF33(
        id_doc=id_doc,
        emisor=_emisor(),
        totales=_totales(),
        items=[_item()],
        informacion_referencia=_informacion_referencia(),
        fecha_hora_firma=NOW,
    )
    with pytest.raises(ECFMissingFieldError):
        ecf33_to_xml(doc)


def test_ecf34_missing_encf_raises():
    id_doc = _id_doc_34()
    id_doc.encf = ""
    doc = ECF34(
        id_doc=id_doc,
        emisor=_emisor(),
        totales=_totales(),
        items=[_item()],
        informacion_referencia=_informacion_referencia(),
        fecha_hora_firma=NOW,
    )
    with pytest.raises(ECFMissingFieldError):
        ecf34_to_xml(doc)


def test_ecf33_invalid_encf_fails_xsd():
    """eNCF debe tener exactamente 13 caracteres."""
    id_doc = _id_doc_33()
    id_doc.encf = "E3300000000001"  # 14 chars
    doc = ECF33(
        id_doc=id_doc,
        emisor=_emisor(),
        totales=_totales(),
        items=[_item()],
        informacion_referencia=_informacion_referencia(),
        fecha_hora_firma=NOW,
    )
    with pytest.raises(ECFValidationError):
        ecf33_to_xml(doc)


def test_ecf34_invalid_encf_fails_xsd():
    """eNCF debe tener exactamente 13 caracteres."""
    id_doc = _id_doc_34()
    id_doc.encf = "E3400000000001"  # 14 chars
    doc = ECF34(
        id_doc=id_doc,
        emisor=_emisor(),
        totales=_totales(),
        items=[_item()],
        informacion_referencia=_informacion_referencia(),
        fecha_hora_firma=NOW,
    )
    with pytest.raises(ECFValidationError):
        ecf34_to_xml(doc)
