"""
Tests del builder de Solicitud de Anulación de Rangos (DGII anulacionrangos).

Cubre:
- Estructura del XML (Encabezado + DetalleAnulacion) con ortografía DGII.
- Formato de e-NCF (E + tipo(2) + secuencia(10)).
- CantidadeNCFAnulados total y por rango.
- Validaciones: tipos no anulables, rangos invertidos, cantidad inconsistente,
  más de 10 anulaciones, solicitud vacía.
- Que el XML resultante se puede firmar con sign_ecf (inject_fecha_hora_firma=False).
"""
from datetime import datetime

import pytest
from lxml import etree

from ecf_builder import (
    ECFMissingFieldError,
    RangoAnulacion,
    SolicitudAnulacion,
    solicitud_anulacion_xml,
)
from ecf_builder.anulacion import (
    ANULACION_ROOT_ELEMENT,
    build_solicitud_anulacion_xml,
)

NOW = datetime.now().strftime("%d-%m-%Y %H:%M:%S")


def _rango(no_linea=1, tipo_ecf=31, desde="E310000000001",
           hasta="E310000000005", cantidad=None):
    return RangoAnulacion(
        no_linea=no_linea,
        tipo_ecf=tipo_ecf,
        secuencia_desde=desde,
        secuencia_hasta=hasta,
        cantidad=cantidad,
    )


def _solicitud(rangos=None):
    return SolicitudAnulacion(
        rnc_emisor="101234567",
        fecha_hora_anulacion=NOW,
        anulaciones=rangos or [_rango()],
    )


# ---------------------------------------------------------------------------
# Estructura
# ---------------------------------------------------------------------------

def test_raiz_y_encabezado():
    xml = solicitud_anulacion_xml(_solicitud())
    root = etree.fromstring(xml)
    assert root.tag == ANULACION_ROOT_ELEMENT
    enc = root.find("Encabezado")
    assert enc is not None
    assert enc.find("Version").text == "1.0"
    assert enc.find("RncEmisor").text == "101234567"
    assert enc.find("CantidadeNCFAnulados").text == "5"
    assert enc.find("FechaHoraAnulacioneNCF").text == NOW


def test_detalle_anulacion_estructura():
    root = build_solicitud_anulacion_xml(_solicitud())
    anul = root.find("DetalleAnulacion/Anulacion")
    assert anul is not None
    assert anul.find("NoLinea").text == "1"
    assert anul.find("TipoeCF").text == "31"
    tabla = anul.find("TablaRangoSecuenciasAnuladaseNCF")
    sec = tabla.find("Secuencias")
    assert sec is not None
    assert sec.find("SecuenciaeNCFDesde").text == "E310000000001"
    assert sec.find("SecuenciaeNCFHasta").text == "E310000000005"
    assert anul.find("CantidadeNCFAnulados").text == "5"


def test_multiples_rangos_y_total():
    sol = _solicitud([
        _rango(no_linea=1, tipo_ecf=31, desde="E310000000001", hasta="E310000000005"),
        _rango(no_linea=2, tipo_ecf=32, desde="E320000000010", hasta="E320000000011"),
        _rango(no_linea=3, tipo_ecf=34, desde="E340000000001", hasta="E340000000001"),
    ])
    root = build_solicitud_anulacion_xml(sol)
    assert root.find("Encabezado/CantidadeNCFAnulados").text == "8"
    anulaciones = root.findall("DetalleAnulacion/Anulacion")
    assert len(anulaciones) == 3
    assert anulaciones[1].find("TipoeCF").text == "32"
    assert anulaciones[1].find("CantidadeNCFAnulados").text == "2"


def test_acepta_secuencia_solo_numero():
    sol = _solicitud([
        RangoAnulacion(no_linea=1, tipo_ecf=31, secuencia_desde="1", secuencia_hasta="7"),
    ])
    root = build_solicitud_anulacion_xml(sol)
    tabla = root.find("DetalleAnulacion/Anulacion/TablaRangoSecuenciasAnuladaseNCF")
    assert tabla.find("Secuencias/SecuenciaeNCFDesde").text == "E310000000001"
    assert tabla.find("Secuencias/SecuenciaeNCFHasta").text == "E310000000007"
    assert root.find("Encabezado/CantidadeNCFAnulados").text == "7"


def test_cantidad_explicita_debe_coincidir_con_rango():
    sol = _solicitud([_rango(cantidad=5)])
    build_solicitud_anulacion_xml(sol)  # no debe lanzar

    with pytest.raises(ECFMissingFieldError):
        build_solicitud_anulacion_xml(_solicitud([_rango(cantidad=4)]))


# ---------------------------------------------------------------------------
# Validaciones
# ---------------------------------------------------------------------------

def test_sin_rangos_es_invalido():
    sol = SolicitudAnulacion(
        rnc_emisor="101234567",
        fecha_hora_anulacion=NOW,
        anulaciones=[],
    )
    with pytest.raises(ECFMissingFieldError):
        build_solicitud_anulacion_xml(sol)


def test_tipo_no_anulable():
    with pytest.raises(ECFMissingFieldError):
        build_solicitud_anulacion_xml(_solicitud([_rango(tipo_ecf=30)]))


def test_rango_invertido():
    with pytest.raises(ECFMissingFieldError):
        build_solicitud_anulacion_xml(
            _solicitud([_rango(desde="E310000000009", hasta="E310000000001")])
        )


def test_tipo_inconsistente_con_encf():
    with pytest.raises(ECFMissingFieldError):
        build_solicitud_anulacion_xml(_solicitud([_rango(tipo_ecf=32)]))


def test_mas_de_10_anulaciones():
    rangos = [
        RangoAnulacion(no_linea=i, tipo_ecf=31, secuencia_desde=f"{i}", secuencia_hasta=f"{i}")
        for i in range(1, 12)
    ]
    with pytest.raises(ECFMissingFieldError):
        build_solicitud_anulacion_xml(_solicitud(rangos))


def test_xml_declaracion_utf8():
    xml = solicitud_anulacion_xml(_solicitud())
    assert xml.startswith(b"<?xml")
    assert b"encoding=" in xml and b"UTF-8" in xml


def test_se_firma_con_sign_ecf_sin_fecha_inyectada():
    """El XML de anulación no lleva FechaHoraFirma (usa FechaHoraAnulacioneNCF)."""
    from tests.test_api import _create_test_p12_bytes
    from ecf_signing import sign_ecf
    from lxml import etree as _etree

    p12, key, cert = _create_test_p12_bytes()
    xml = solicitud_anulacion_xml(_solicitud())

    firmado = sign_ecf(xml, p12, "pass123", inject_fecha_hora_firma=False)
    root = _etree.fromstring(firmado)
    assert root.find("FechaHoraFirma") is None
    dsig = "http://www.w3.org/2000/09/xmldsig#"
    assert root.find(f"{{{dsig}}}Signature") is not None
    assert root.find("Encabezado/FechaHoraAnulacioneNCF") is not None


# ---------------------------------------------------------------------------
# Validación contra el XSD oficial ANECF v.1.0
# ---------------------------------------------------------------------------

def test_xml_valido_contra_xsd_oficial_anecf():
    """El XML generado cumple el XSD oficial ANECF v.1.0 (sin firmar)."""
    from ecf_builder.validator import validate_anulacion

    root = build_solicitud_anulacion_xml(_solicitud())
    validate_anulacion(root)  # no debe lanzar


def test_xml_firmado_valido_contra_xsd_oficial_anecf():
    """Firmado, <Signature> cae en el slot <xs:any> del XSD y sigue válido."""
    from tests.test_api import _create_test_p12_bytes
    from ecf_signing import sign_ecf
    from ecf_builder.validator import validate_anulacion
    from lxml import etree as _etree

    p12, key, cert = _create_test_p12_bytes()
    firmado = sign_ecf(
        solicitud_anulacion_xml(_solicitud()),
        p12, "pass123", inject_fecha_hora_firma=False,
    )
    validate_anulacion(_etree.fromstring(firmado))


def test_xml_sin_wrapper_secuencias_es_invalido():
    """Regresión: sin el wrapper <Secuencias> el XML NO cumple el XSD oficial."""
    from ecf_builder.validator import validate_anulacion
    from ecf_builder.exceptions import ECFValidationError

    root = etree.Element("ANECF")
    enc = etree.SubElement(root, "Encabezado")
    etree.SubElement(enc, "Version").text = "1.0"
    etree.SubElement(enc, "RncEmisor").text = "101234567"
    etree.SubElement(enc, "CantidadeNCFAnulados").text = "1"
    etree.SubElement(enc, "FechaHoraAnulacioneNCF").text = NOW
    detalle = etree.SubElement(root, "DetalleAnulacion")
    anul = etree.SubElement(detalle, "Anulacion")
    etree.SubElement(anul, "NoLinea").text = "1"
    etree.SubElement(anul, "TipoeCF").text = "31"
    tabla = etree.SubElement(anul, "TablaRangoSecuenciasAnuladaseNCF")
    etree.SubElement(tabla, "SecuenciaeNCFDesde").text = "E310000000001"
    etree.SubElement(tabla, "SecuenciaeNCFHasta").text = "E310000000001"
    etree.SubElement(anul, "CantidadeNCFAnulados").text = "1"

    with pytest.raises(ECFValidationError):
        validate_anulacion(root)
