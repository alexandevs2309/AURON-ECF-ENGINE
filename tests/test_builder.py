"""
Tests de ecf_builder — tipos 31, 32, 33 y 34.
No requieren fixtures externos ni variables de entorno.
"""
import pytest
from datetime import datetime
from lxml import etree

from ecf_builder import ecf31_to_xml, ecf32_to_xml, ecf33_to_xml, ecf34_to_xml, ecf41_to_xml, ecf43_to_xml, ecf44_to_xml, ecf45_to_xml, ecf46_to_xml, ecf47_to_xml, ECFValidationError, ECFMissingFieldError
from ecf_builder.models import (
    ECF31, ECF32, ECF33, ECF34, ECF41, ECF43, ECF44, ECF45, ECF46, ECF47,
    IdDoc, IdDoc33, IdDoc34, IdDoc41, IdDoc43, IdDoc44, IdDoc45, IdDoc46, IdDoc47,
    Emisor, Comprador31, Comprador32, Comprador41, Comprador44, Comprador45, Comprador46, Comprador47,
    Totales, Item, Item41, Item43, Item44, Item45, Item46, Item47,
    InformacionReferencia, Retencion, CodigosItem, SubDescuento, SubRecargo,
    OtraMonedaDetalle, OtraMoneda, Subtotal, DescuentoORecargo, Pagina,
    Transporte, Transporte46, Transporte47, ImpuestoAdicionalItem,
    InformacionesAdicionales, Mineria,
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


# ---------------------------------------------------------------------------
# Tipo 41 (Comprobante de Compras)
# ---------------------------------------------------------------------------

def _id_doc_41():
    return IdDoc41(
        encf="E410000000001",
        fecha_vencimiento_secuencia="31-12-2026",
        indicador_monto_gravado=1,
        tipo_pago=1,
    )


def _comprador_41():
    return Comprador41(
        rnc_comprador="00100000009",
        razon_social_comprador="Proveedor Informal",
        direccion_comprador="Calle 5, Barrio",
    )


def _item_41():
    return Item41(
        numero_linea=1,
        indicador_facturacion=1,
        retencion=Retencion(
            indicador_agente_retencion_o_percepcion=1,
            monto_itbis_retenido="152.54",
        ),
        nombre_item="Servicio de instalacion",
        indicador_bien_o_servicio=2,
        cantidad_item="1",
        precio_unitario_item="1000.00",
        monto_item="1000.00",
        codigos_item=[CodigosItem(tipo_codigo="SKU", codigo_item="SVC-001")],
        sub_descuentos=[SubDescuento(tipo_sub_descuento="%", sub_descuento_porcentaje="5")],
        sub_recargos=[SubRecargo(tipo_sub_recargo="$", monto_sub_recargo="10.00")],
        otra_moneda_detalle=OtraMonedaDetalle(precio_otra_moneda="10.00"),
    )


def _totales_41():
    return Totales(
        monto_gravado_total="847.46",
        total_itbis="152.54",
        total_itbis_retenido="152.54",
        monto_total="1000.00",
        valor_pagar="1000.00",
    )


def _doc_41(**kwargs):
    base = dict(
        id_doc=_id_doc_41(),
        emisor=_emisor(),
        comprador=_comprador_41(),
        totales=_totales_41(),
        items=[_item_41()],
        fecha_hora_firma=NOW,
    )
    base.update(kwargs)
    return ECF41(**base)


def test_ecf41_builds_and_validates():
    doc = _doc_41()
    xml = ecf41_to_xml(doc)
    assert xml
    root = etree.fromstring(xml)
    assert root.tag == "ECF"
    assert root.find("Encabezado/IdDoc/TipoeCF").text == "41"
    assert root.find("Encabezado/IdDoc/eNCF").text == "E410000000001"
    assert root.find("Encabezado/Comprador/RNCComprador").text == "00100000009"
    assert root.find("DetallesItems/Item/Retencion/MontoITBISRetenido").text == "152.54"
    assert root.find("DetallesItems/Item/TablaCodigosItem/CodigosItem/CodigoItem").text == "SVC-001"
    assert root.find("FechaHoraFirma") is not None


def test_ecf41_xml_passes_xsd():
    """El XML generado debe pasar la validación XSD sin errores."""
    ecf41_to_xml(_doc_41())


def test_ecf41_subtotales_descuentos_paginas():
    doc = _doc_41(
        otra_moneda=OtraMoneda(tipo_moneda="EUR", tipo_cambio="61.00"),
        subtotales=[Subtotal(orden=1, descripcion_subtotal="Instalacion", monto_sub_total="1000.00", lineas=1)],
        descuentos_o_recargos=[DescuentoORecargo(numero_linea=1, tipo_ajuste="D", tipo_valor="$", valor_descuentoo_recargo="100.00")],
        paginas=[Pagina(pagina_no=1, no_linea_desde=1, no_linea_hasta=1, monto_subtotal_pagina="1000.00")],
        informacion_referencia=InformacionReferencia(
            ncf_modificado="E310000000001",
            fecha_ncf_modificado="01-08-2026",
            codigo_modificacion=4,
        ),
    )
    ecf41_to_xml(doc)
    root = etree.fromstring(ecf41_to_xml(doc))
    assert root.find("Subtotales/Subtotal/Orden").text == "1"
    assert root.find("DescuentosORecargos/DescuentoORecargo/TipoAjuste").text == "D"
    assert root.find("Paginacion/Pagina/PaginaNo").text == "1"
    assert root.find("InformacionReferencia/NCFModificado").text == "E310000000001"
    assert root.find("Encabezado/OtraMoneda/TipoMoneda").text == "EUR"


def test_ecf41_comprador_requerido():
    doc = _doc_41(comprador=None)
    with pytest.raises(ECFMissingFieldError):
        ecf41_to_xml(doc)


def test_ecf41_retencion_requerida():
    item = _item_41()
    item.retencion = None
    doc = _doc_41(items=[item])
    with pytest.raises(ECFValidationError):
        ecf41_to_xml(doc)


def test_ecf41_missing_encf_raises():
    id_doc = _id_doc_41()
    id_doc.encf = ""
    doc = _doc_41(id_doc=id_doc)
    with pytest.raises(ECFMissingFieldError):
        ecf41_to_xml(doc)


# ---------------------------------------------------------------------------
# Tipo 43 (Gastos Menores Electrónico)
# ---------------------------------------------------------------------------

def _id_doc_43():
    return IdDoc43(
        encf="E430000000001",
        fecha_vencimiento_secuencia="31-12-2026",
        tipo_pago=1,
    )


def _item_43():
    return Item43(
        numero_linea=1,
        indicador_facturacion=4,  # Exento — nota DGII para 43/44/47
        nombre_item="Compra de articulos menores",
        indicador_bien_o_servicio=1,
        cantidad_item="1",
        precio_unitario_item="1000.00",
        monto_item="1000.00",
        codigos_item=[CodigosItem(tipo_codigo="SKU", codigo_item="GASTO-001")],
    )


def _totales_43():
    return Totales(
        monto_exento="1000.00",
        monto_total="1000.00",
        valor_pagar="1000.00",
    )


def _doc_43(**kwargs):
    base = dict(
        id_doc=_id_doc_43(),
        emisor=_emisor(),
        totales=_totales_43(),
        items=[_item_43()],
        fecha_hora_firma=NOW,
    )
    base.update(kwargs)
    return ECF43(**base)


def test_ecf43_builds_and_validates():
    doc = _doc_43()
    xml = ecf43_to_xml(doc)
    assert xml
    root = etree.fromstring(xml)
    assert root.tag == "ECF"
    assert root.find("Encabezado/IdDoc/TipoeCF").text == "43"
    assert root.find("Encabezado/IdDoc/eNCF").text == "E430000000001"
    assert root.find("Encabezado/IdDoc/FechaVencimientoSecuencia").text == "31-12-2026"
    assert root.find("DetallesItems/Item/IndicadorFacturacion").text == "4"
    assert root.find("Encabezado/Totales/MontoExento").text == "1000.00"
    assert root.find("Encabezado/Totales/MontoTotal").text == "1000.00"
    assert root.find("Encabezado/Totales/ValorPagar").text == "1000.00"
    assert root.find("FechaHoraFirma") is not None


def test_ecf43_xml_passes_xsd():
    """El XML generado debe pasar la validación XSD sin errores."""
    ecf43_to_xml(_doc_43())


def test_ecf43_no_tiene_seccion_comprador():
    """El XSD 43 no incluye la sección Comprador: no debe emitirse ni
    siquiera vacía (la matriz DGII marca el comprador como no corresponde)."""
    root = etree.fromstring(ecf43_to_xml(_doc_43()))
    assert root.find("Encabezado/Comprador") is None


def test_ecf43_totales_sin_gravado_ni_itbis():
    """En Totales de un 43 no existen campos de gravado/ITBIS/retenciones."""
    root = etree.fromstring(ecf43_to_xml(_doc_43()))
    totales = root.find("Encabezado/Totales")
    for tag in ("MontoGravadoTotal", "MontoGravadoI1", "TotalITBIS", "ITBIS1"):
        assert totales.find(tag) is None, f"No debe emitirse {tag} en un e-CF 43"


def test_ecf43_secciones_opcionales_completas():
    doc = _doc_43(
        otra_moneda=OtraMoneda(
            tipo_moneda="USD", tipo_cambio="60.00",
            monto_exento_otra_moneda="16.67", monto_total_otra_moneda="16.67",
        ),
        subtotales=[Subtotal(orden=1, descripcion_subtotal="Gastos menores", sub_total_exento="1000.00", monto_sub_total="1000.00", lineas=1)],
        paginas=[Pagina(pagina_no=1, no_linea_desde=1, no_linea_hasta=1, subtotal_exento_pagina="1000.00", monto_subtotal_pagina="1000.00")],
        informacion_referencia=InformacionReferencia(
            ncf_modificado="E430000000002",
            fecha_ncf_modificado="01-08-2026",
            codigo_modificacion=4,
        ),
    )
    ecf43_to_xml(doc)
    root = etree.fromstring(ecf43_to_xml(doc))
    assert root.find("Encabezado/OtraMoneda/TipoMoneda").text == "USD"
    assert root.find("Subtotales/Subtotal/SubTotalExento").text == "1000.00"
    assert root.find("Paginacion/Pagina/MontoSubtotalPagina").text == "1000.00"
    assert root.find("InformacionReferencia/NCFModificado").text == "E430000000002"


def test_ecf43_indicador_facturacion_debe_ser_4():
    item = _item_43()
    item.indicador_facturacion = 1
    doc = _doc_43(items=[item])
    with pytest.raises(ECFValidationError, match="Exento"):
        ecf43_to_xml(doc)


def test_ecf43_fecha_vencimiento_obligatoria():
    id_doc = _id_doc_43()
    id_doc.fecha_vencimiento_secuencia = ""
    doc = _doc_43(id_doc=id_doc)
    with pytest.raises(ECFMissingFieldError, match="FechaVencimientoSecuencia"):
        ecf43_to_xml(doc)


def test_ecf43_missing_encf_raises():
    id_doc = _id_doc_43()
    id_doc.encf = ""
    doc = _doc_43(id_doc=id_doc)
    with pytest.raises(ECFMissingFieldError):
        ecf43_to_xml(doc)


# ---------------------------------------------------------------------------
# Tipo 44 (Regímenes Especiales)
# ---------------------------------------------------------------------------

def _id_doc_44():
    return IdDoc44(
        encf="E440000000001",
        fecha_vencimiento_secuencia="31-12-2026",
        tipo_ingresos="01",
        tipo_pago=1,
    )


def _comprador_44():
    return Comprador44(
        rnc_comprador="101234568",
        razon_social_comprador="Cliente Especial",
        direccion_comprador="Calle 5, Barrio",
    )


def _item_44():
    return Item44(
        numero_linea=1,
        indicador_facturacion=4,  # Exento — nota DGII para 43/44/47
        nombre_item="Servicio regimen especial",
        indicador_bien_o_servicio=2,
        cantidad_item="1",
        precio_unitario_item="1000.00",
        monto_item="1000.00",
        codigos_item=[CodigosItem(tipo_codigo="SKU", codigo_item="REG-001")],
    )


def _totales_44():
    return Totales(
        monto_total="1000.00",
        monto_exento="1000.00",
        valor_pagar="1000.00",
    )


def _doc_44(**kwargs):
    base = dict(
        id_doc=_id_doc_44(),
        emisor=_emisor(),
        comprador=_comprador_44(),
        totales=_totales_44(),
        items=[_item_44()],
        fecha_hora_firma=NOW,
    )
    base.update(kwargs)
    return ECF44(**base)


def test_ecf44_builds_and_validates():
    doc = _doc_44()
    xml = ecf44_to_xml(doc)
    assert xml
    root = etree.fromstring(xml)
    assert root.tag == "ECF"
    assert root.find("Encabezado/IdDoc/TipoeCF").text == "44"
    assert root.find("Encabezado/IdDoc/eNCF").text == "E440000000001"
    assert root.find("Encabezado/IdDoc/FechaVencimientoSecuencia").text == "31-12-2026"
    assert root.find("Encabezado/IdDoc/TipoIngresos").text == "01"
    assert root.find("Encabezado/Comprador/RNCComprador").text == "101234568"
    assert root.find("DetallesItems/Item/IndicadorFacturacion").text == "4"
    assert root.find("Encabezado/Totales/MontoExento").text == "1000.00"
    assert root.find("Encabezado/Totales/MontoTotal").text == "1000.00"
    assert root.find("FechaHoraFirma") is not None


def test_ecf44_xml_passes_xsd():
    """El XML generado debe pasar la validación XSD sin errores."""
    ecf44_to_xml(_doc_44())


def test_ecf44_comprador_requerido():
    doc = _doc_44(comprador=None)
    with pytest.raises(ECFMissingFieldError):
        ecf44_to_xml(doc)


def test_ecf44_comprador_rnc_o_identificador():
    """Comprador debe tener RNC o IdentificadorExtranjero."""
    comprador = Comprador44(razon_social_comprador="Test")
    doc = _doc_44(comprador=comprador)
    with pytest.raises(ECFMissingFieldError, match="RNCComprador o IdentificadorExtranjero"):
        ecf44_to_xml(doc)


def test_ecf44_indicador_facturacion_debe_ser_4():
    item = _item_44()
    item.indicador_facturacion = 1
    doc = _doc_44(items=[item])
    with pytest.raises(ECFValidationError, match="Exento"):
        ecf44_to_xml(doc)


def test_ecf44_fecha_vencimiento_obligatoria():
    id_doc = _id_doc_44()
    id_doc.fecha_vencimiento_secuencia = ""
    doc = _doc_44(id_doc=id_doc)
    with pytest.raises(ECFMissingFieldError, match="FechaVencimientoSecuencia"):
        ecf44_to_xml(doc)


def test_ecf44_missing_encf_raises():
    id_doc = _id_doc_44()
    id_doc.encf = ""
    doc = _doc_44(id_doc=id_doc)
    with pytest.raises(ECFMissingFieldError):
        ecf44_to_xml(doc)


def test_ecf44_transporte_opcional():
    doc = _doc_44(
        transporte=Transporte(
            conductor="Juan Perez",
            placa="A123456",
        )
    )
    ecf44_to_xml(doc)
    root = etree.fromstring(ecf44_to_xml(doc))
    assert root.find("Encabezado/Transporte/Conductor").text == "Juan Perez"
    assert root.find("Encabezado/Transporte/Placa").text == "A123456"


def test_ecf44_impuestos_adicionales_en_items():
    item = _item_44()
    item.impuestos_adicionales = [
        ImpuestoAdicionalItem(
            tipo_impuesto="001",
        )
    ]
    doc = _doc_44(items=[item])
    ecf44_to_xml(doc)
    root = etree.fromstring(ecf44_to_xml(doc))
    assert root.find("DetallesItems/Item/TablaImpuestoAdicional/ImpuestoAdicional/TipoImpuesto").text == "001"


# ---------------------------------------------------------------------------
# Tipo 46 (Exportaciones)
# ---------------------------------------------------------------------------

def _id_doc_46():
    return IdDoc46(
        encf="E460000000001",
        fecha_vencimiento_secuencia="31-12-2026",
        tipo_ingresos="01",
        tipo_pago=1,
    )


def _comprador_46():
    return Comprador46(
        identificador_extranjero="EXT-12345",
        razon_social_comprador="Buyer International Inc.",
        pais_comprador="USA",
    )


def _item_46():
    return Item46(
        numero_linea=1,
        indicador_facturacion=1,
        nombre_item="Zapatos exportados",
        indicador_bien_o_servicio=1,
        cantidad_item="100",
        precio_unitario_item="100.00",
        monto_item="10000.00",
        codigos_item=[CodigosItem(tipo_codigo="SKU", codigo_item="ZAP-01")],
        mineria=Mineria(
            peso_neto_kilogramo="900.00",
            peso_neto_mineria="900.00",
            tipo_afiliacion=1,
            liquidacion=1,
        ),
    )


def _totales_46():
    return Totales(
        monto_total="11800.00",
        monto_gravado_total="10000.00",
        monto_gravado_i3="10000.00",
        itbis3=0,
        total_itbis="1800.00",
        total_itbis3="1800.00",
        valor_pagar="11800.00",
    )


def _info_adicional_46():
    return InformacionesAdicionales(
        fecha_embarque="01-08-2026",
        numero_embarque="BK-001",
        total_fob="9000.00",
        seguro="100.00",
        flete="200.00",
        total_cif="9300.00",
        cantidad_bulto="10",
        unidad_bulto=1,
    )


def _transporte_46():
    return Transporte46(
        via_transporte="02",
        pais_origen="Republica Dominicana",
        pais_destino="USA",
        nombre_compania_transportista="Maersk",
        numero_viaje="V-001",
    )


def _doc_46(**kwargs):
    base = dict(
        id_doc=_id_doc_46(),
        emisor=_emisor(),
        comprador=_comprador_46(),
        informaciones_adicionales=_info_adicional_46(),
        transporte=_transporte_46(),
        totales=_totales_46(),
        items=[_item_46()],
        fecha_hora_firma=NOW,
    )
    base.update(kwargs)
    return ECF46(**base)


def test_ecf46_builds_and_validates():
    doc = _doc_46()
    xml = ecf46_to_xml(doc)
    assert xml
    root = etree.fromstring(xml)
    assert root.tag == "ECF"
    assert root.find("Encabezado/IdDoc/TipoeCF").text == "46"
    assert root.find("Encabezado/IdDoc/eNCF").text == "E460000000001"
    assert root.find("Encabezado/Comprador/IdentificadorExtranjero").text == "EXT-12345"
    assert root.find("Encabezado/InformacionesAdicionales/FechaEmbarque").text == "01-08-2026"
    assert root.find("Encabezado/Transporte/ViaTransporte").text == "02"
    assert root.find("DetallesItems/Item/Mineria/TipoAfiliacion").text == "1"
    assert root.find("Encabezado/Totales/MontoGravadoI3").text == "10000.00"
    assert root.find("Encabezado/Totales/TotalITBIS3").text == "1800.00"
    assert root.find("DetallesItems/Item/Retencion") is None
    assert root.find("FechaHoraFirma") is not None


def test_ecf46_xml_passes_xsd():
    ecf46_to_xml(_doc_46())


def test_ecf46_comprador_rnc_o_identificador():
    comprador = Comprador46(razon_social_comprador="Test")
    doc = _doc_46(comprador=comprador)
    with pytest.raises(ECFMissingFieldError, match="RNCComprador o IdentificadorExtranjero"):
        ecf46_to_xml(doc)


def test_ecf46_sin_mineria_ni_transporte():
    item = _item_46()
    item.mineria = None
    doc = _doc_46(items=[item], transporte=None, informaciones_adicionales=None)
    ecf46_to_xml(doc)


def test_ecf46_via_transporte_int_normalizado():
    """ViaTransporte int (1/2/3) debe normalizarse a '01'/'02'/'03' (XSD string enum)."""
    transporte = Transporte46(via_transporte=2, pais_origen="Republica Dominicana")
    doc = _doc_46(transporte=transporte)
    ecf46_to_xml(doc)
    root = etree.fromstring(ecf46_to_xml(doc))
    assert root.find("Encabezado/Transporte/ViaTransporte").text == "02"


def test_ecf46_missing_encf_raises():
    id_doc = _id_doc_46()
    id_doc.encf = ""
    doc = _doc_46(id_doc=id_doc)
    with pytest.raises(ECFMissingFieldError):
        ecf46_to_xml(doc)


# ---------------------------------------------------------------------------
# Tipo 47 (Pagos al Exterior)
# ---------------------------------------------------------------------------

def _id_doc_47():
    return IdDoc47(
        encf="E470000000001",
        fecha_vencimiento_secuencia="31-12-2026",
        tipo_pago=2,
        fecha_limite_pago="30-09-2026",
    )


def _comprador_47():
    return Comprador47(
        identificador_extranjero="EXT-777",
        razon_social_comprador="Proveedor Extranjero SA",
    )


def _item_47():
    return Item47(
        numero_linea=1,
        indicador_facturacion=4,  # Exento — nota DGII para 43/44/47
        retencion=Retencion(
            indicador_agente_retencion_o_percepcion=1,
            monto_isr_retenido="125.00",
        ),
        nombre_item="Servicio consultoria",
        indicador_bien_o_servicio=2,
        cantidad_item="1",
        precio_unitario_item="5000.00",
        monto_item="5000.00",
    )


def _totales_47():
    return Totales(
        monto_total="5000.00",
        monto_exento="5000.00",
        total_isr_retencion="125.00",
        valor_pagar="5000.00",
    )


def _transporte_47():
    return Transporte47(pais_destino="CAN")


def _doc_47(**kwargs):
    base = dict(
        id_doc=_id_doc_47(),
        emisor=_emisor(),
        comprador=_comprador_47(),
        transporte=_transporte_47(),
        totales=_totales_47(),
        items=[_item_47()],
        fecha_hora_firma=NOW,
    )
    base.update(kwargs)
    return ECF47(**base)


def test_ecf47_builds_and_validates():
    doc = _doc_47()
    xml = ecf47_to_xml(doc)
    assert xml
    root = etree.fromstring(xml)
    assert root.tag == "ECF"
    assert root.find("Encabezado/IdDoc/TipoeCF").text == "47"
    assert root.find("Encabezado/IdDoc/eNCF").text == "E470000000001"
    assert root.find("Encabezado/Comprador/IdentificadorExtranjero").text == "EXT-777"
    assert root.find("Encabezado/Transporte/PaisDestino").text == "CAN"
    assert root.find("DetallesItems/Item/Retencion/IndicadorAgenteRetencionoPercepcion").text == "1"
    assert root.find("DetallesItems/Item/Retencion/MontoISRRetenido").text == "125.00"
    assert root.find("Encabezado/Totales/MontoExento").text == "5000.00"
    assert root.find("Encabezado/Totales/TotalISRRetencion").text == "125.00"
    assert root.find("FechaHoraFirma") is not None


def test_ecf47_xml_passes_xsd():
    ecf47_to_xml(_doc_47())


def test_ecf47_comprador_y_transporte_opcionales():
    doc = _doc_47(comprador=None, transporte=None)
    ecf47_to_xml(doc)
    root = etree.fromstring(ecf47_to_xml(doc))
    assert root.find("Encabezado/Comprador") is None
    assert root.find("Encabezado/Transporte") is None


def test_ecf47_retencion_obligatoria():
    item = _item_47()
    item.retencion = None
    doc = _doc_47(items=[item])
    with pytest.raises(ECFValidationError, match="Retencion es obligatoria"):
        ecf47_to_xml(doc)


def test_ecf47_indicador_facturacion_debe_ser_4():
    item = _item_47()
    item.indicador_facturacion = 1
    doc = _doc_47(items=[item])
    with pytest.raises(ECFValidationError, match="Exento"):
        ecf47_to_xml(doc)


def test_ecf47_missing_encf_raises():
    id_doc = _id_doc_47()
    id_doc.encf = ""
    doc = _doc_47(id_doc=id_doc)
    with pytest.raises(ECFMissingFieldError):
        ecf47_to_xml(doc)
