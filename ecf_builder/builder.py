"""
Construcción del árbol lxml a partir de los dataclasses de models.py.
No valida contra XSD aquí — eso lo hace validator.py.
"""
from lxml import etree
from .models import (
    ECF31, ECF32, ECF33, ECF34, ECF41, ECF43, ECF44, ECF45, ECF46, ECF47,
    IdDoc, IdDoc33, IdDoc34, IdDoc41, IdDoc43, IdDoc44, IdDoc45, IdDoc46, IdDoc47,
    Emisor, Comprador31, Comprador32, Comprador41, Comprador44, Comprador45, Comprador46,
    Comprador47, Totales,
    Item, Item41, Item43, Item44, Item45, Item46, Item47,
    InformacionReferencia, Subtotal, DescuentoORecargo, Pagina, OtraMoneda,
    Transporte, Transporte46, Transporte47, ImpuestoAdicionalItem, SubDescuento, SubRecargo,
    CodigosItem, Mineria, InformacionesAdicionales, Retencion,
)
from .exceptions import ECFMissingFieldError, ECFValidationError


def build_ecf31(doc: ECF31) -> etree._Element:
    _require_31(doc)
    root = etree.Element("ECF")
    enc = etree.SubElement(root, "Encabezado")
    etree.SubElement(enc, "Version").text = "1.0"
    _build_id_doc(enc, doc.id_doc, tipo=31)
    _build_emisor(enc, doc.emisor)
    _build_comprador31(enc, doc.comprador)
    _build_totales(enc, doc.totales)
    _build_items(root, doc.items)
    etree.SubElement(root, "FechaHoraFirma").text = doc.fecha_hora_firma
    return root


def build_ecf32(doc: ECF32) -> etree._Element:
    root = etree.Element("ECF")
    enc = etree.SubElement(root, "Encabezado")
    etree.SubElement(enc, "Version").text = "1.0"
    _build_id_doc(enc, doc.id_doc, tipo=32)
    _build_emisor(enc, doc.emisor)
    _build_comprador32(enc, doc.comprador)
    _build_totales(enc, doc.totales)
    _build_items(root, doc.items)
    etree.SubElement(root, "FechaHoraFirma").text = doc.fecha_hora_firma
    return root


def build_ecf33(doc: ECF33) -> etree._Element:
    """Builds eCF tipo 33 (Nota de Débito) XML tree.

    InformacionReferencia is required (XSD line 427: minOccurs='1').
    Comprador is optional (XSD line 76: minOccurs='0').
    """
    _require_33(doc)
    root = etree.Element("ECF")
    enc = etree.SubElement(root, "Encabezado")
    etree.SubElement(enc, "Version").text = "1.0"
    _build_id_doc33(enc, doc.id_doc)
    _build_emisor(enc, doc.emisor)
    if doc.comprador is not None:
        _build_comprador32(enc, doc.comprador)
    _build_totales(enc, doc.totales)
    _build_items(root, doc.items)
    _build_subtotales(root, doc.subtotales)
    _build_descuentos_o_recargos(root, doc.descuentos_o_recargos)
    _build_informacion_referencia(root, doc.informacion_referencia)
    etree.SubElement(root, "FechaHoraFirma").text = doc.fecha_hora_firma
    return root


def build_ecf34(doc: ECF34) -> etree._Element:
    """Builds eCF tipo 34 (Nota de Crédito) XML tree.

    InformacionReferencia is required (XSD line 409: minOccurs='1').
    IdDoc has IndicadorNotaCredito (required) instead of
    FechaVencimientoSecuencia, and no TerminoPago/TablaFormasPago.
    Comprador is optional (XSD line 58: minOccurs='0').
    """
    _require_34(doc)
    root = etree.Element("ECF")
    enc = etree.SubElement(root, "Encabezado")
    etree.SubElement(enc, "Version").text = "1.0"
    _build_id_doc34(enc, doc.id_doc)
    _build_emisor(enc, doc.emisor)
    if doc.comprador is not None:
        _build_comprador32(enc, doc.comprador)
    _build_totales(enc, doc.totales)
    _build_items(root, doc.items)
    _build_subtotales(root, doc.subtotales)
    _build_descuentos_o_recargos(root, doc.descuentos_o_recargos)
    _build_informacion_referencia(root, doc.informacion_referencia)
    etree.SubElement(root, "FechaHoraFirma").text = doc.fecha_hora_firma
    return root


def build_ecf41(doc: ECF41) -> etree._Element:
    """Builds eCF tipo 41 (Comprobante de Compras) XML tree.

    El Emisor es el comprador real; la sección Comprador contiene los datos
    del proveedor informal (obligatorio, XSD minOccurs='1'). Informacion
    Referencia es opcional. Orden de secciones según e-CF 41 v.1.0.xsd:
    Encabezado (Version, IdDoc, Emisor, Comprador, Totales, OtraMoneda),
    DetallesItems, Subtotales, DescuentosORecargos, Paginacion,
    InformacionReferencia, FechaHoraFirma.
    """
    _require_41(doc)
    root = etree.Element("ECF")
    enc = etree.SubElement(root, "Encabezado")
    etree.SubElement(enc, "Version").text = "1.0"
    _build_id_doc41(enc, doc.id_doc)
    _build_emisor41(enc, doc.emisor)
    _build_comprador41(enc, doc.comprador)
    _build_totales41(enc, doc.totales)
    _build_otra_moneda(enc, doc.otra_moneda)
    _build_items41(root, doc.items)
    _build_subtotales(root, doc.subtotales)
    _build_descuentos_o_recargos41(root, doc.descuentos_o_recargos)
    _build_paginacion(root, doc.paginas)
    _build_informacion_referencia41(root, doc.informacion_referencia)

    etree.SubElement(root, "FechaHoraFirma").text = doc.fecha_hora_firma
    return root



# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _require_31(doc: ECF31) -> None:
    if not doc.id_doc.fecha_vencimiento_secuencia:
        raise ECFMissingFieldError(
            "IdDoc.fecha_vencimiento_secuencia es obligatorio para e-CF tipo 31."
        )


def _t(parent: etree._Element, tag: str, value) -> None:
    """Agrega un subelemento solo si value no es None."""
    if value is not None:
        etree.SubElement(parent, tag).text = str(value)


def _build_id_doc(enc: etree._Element, d: IdDoc, tipo: int) -> None:
    el = etree.SubElement(enc, "IdDoc")
    etree.SubElement(el, "TipoeCF").text = str(d.tipo_ecf)
    etree.SubElement(el, "eNCF").text = d.encf
    if tipo == 31:
        etree.SubElement(el, "FechaVencimientoSecuencia").text = d.fecha_vencimiento_secuencia
    _t(el, "IndicadorEnvioDiferido", d.indicador_envio_diferido)
    _t(el, "IndicadorMontoGravado", d.indicador_monto_gravado)
    _t(el, "IndicadorServicioTodoIncluido", d.indicador_servicio_todo_incluido)
    etree.SubElement(el, "TipoIngresos").text = d.tipo_ingresos
    etree.SubElement(el, "TipoPago").text = str(d.tipo_pago)
    _t(el, "FechaLimitePago", d.fecha_limite_pago)
    _t(el, "TerminoPago", d.termino_pago)
    if d.formas_pago:
        tfp = etree.SubElement(el, "TablaFormasPago")
        for fp in d.formas_pago:
            fdp = etree.SubElement(tfp, "FormaDePago")
            etree.SubElement(fdp, "FormaPago").text = str(fp.forma_pago)
            etree.SubElement(fdp, "MontoPago").text = fp.monto_pago
    _t(el, "TipoCuentaPago", d.tipo_cuenta_pago)
    _t(el, "NumeroCuentaPago", d.numero_cuenta_pago)
    _t(el, "BancoPago", d.banco_pago)
    _t(el, "FechaDesde", d.fecha_desde)
    _t(el, "FechaHasta", d.fecha_hasta)
    _t(el, "TotalPaginas", d.total_paginas)


def _build_emisor(enc: etree._Element, e: Emisor) -> None:
    el = etree.SubElement(enc, "Emisor")
    etree.SubElement(el, "RNCEmisor").text = e.rnc_emisor
    etree.SubElement(el, "RazonSocialEmisor").text = e.razon_social_emisor
    _t(el, "NombreComercial", e.nombre_comercial)
    _t(el, "Sucursal", e.sucursal)
    etree.SubElement(el, "DireccionEmisor").text = e.direccion_emisor
    _t(el, "Municipio", e.municipio)
    _t(el, "Provincia", e.provincia)
    if e.telefonos:
        tte = etree.SubElement(el, "TablaTelefonoEmisor")
        for t in e.telefonos[:3]:
            etree.SubElement(tte, "TelefonoEmisor").text = t
    _t(el, "CorreoEmisor", e.correo_emisor)
    _t(el, "WebSite", e.web_site)
    _t(el, "ActividadEconomica", e.actividad_economica)
    _t(el, "CodigoVendedor", e.codigo_vendedor)
    _t(el, "NumeroFacturaInterna", e.numero_factura_interna)
    _t(el, "NumeroPedidoInterno", e.numero_pedido_interno)
    _t(el, "ZonaVenta", e.zona_venta)
    _t(el, "RutaVenta", e.ruta_venta)
    _t(el, "InformacionAdicionalEmisor", e.informacion_adicional_emisor)
    etree.SubElement(el, "FechaEmision").text = e.fecha_emision


def _build_comprador31(enc: etree._Element, c: Comprador31) -> None:
    el = etree.SubElement(enc, "Comprador")
    etree.SubElement(el, "RNCComprador").text = c.rnc_comprador
    etree.SubElement(el, "RazonSocialComprador").text = c.razon_social_comprador
    _t(el, "ContactoComprador", c.contacto_comprador)
    _t(el, "CorreoComprador", c.correo_comprador)
    _t(el, "DireccionComprador", c.direccion_comprador)
    _t(el, "MunicipioComprador", c.municipio_comprador)
    _t(el, "ProvinciaComprador", c.provincia_comprador)
    _t(el, "FechaEntrega", c.fecha_entrega)
    _t(el, "ContactoEntrega", c.contacto_entrega)
    _t(el, "DireccionEntrega", c.direccion_entrega)
    _t(el, "TelefonoAdicional", c.telefono_adicional)
    _t(el, "FechaOrdenCompra", c.fecha_orden_compra)
    _t(el, "NumeroOrdenCompra", c.numero_orden_compra)
    _t(el, "CodigoInternoComprador", c.codigo_interno_comprador)
    _t(el, "ResponsablePago", c.responsable_pago)
    _t(el, "InformacionAdicionalComprador", c.informacion_adicional_comprador)


def _build_comprador32(enc: etree._Element, c: Comprador32) -> None:
    el = etree.SubElement(enc, "Comprador")
    _t(el, "RNCComprador", c.rnc_comprador)
    _t(el, "IdentificadorExtranjero", c.identificador_extranjero)
    _t(el, "RazonSocialComprador", c.razon_social_comprador)
    _t(el, "ContactoComprador", c.contacto_comprador)
    _t(el, "CorreoComprador", c.correo_comprador)
    _t(el, "DireccionComprador", c.direccion_comprador)
    _t(el, "MunicipioComprador", c.municipio_comprador)
    _t(el, "ProvinciaComprador", c.provincia_comprador)
    _t(el, "FechaEntrega", c.fecha_entrega)
    _t(el, "ContactoEntrega", c.contacto_entrega)
    _t(el, "DireccionEntrega", c.direccion_entrega)
    _t(el, "TelefonoAdicional", c.telefono_adicional)
    _t(el, "FechaOrdenCompra", c.fecha_orden_compra)
    _t(el, "NumeroOrdenCompra", c.numero_orden_compra)
    _t(el, "CodigoInternoComprador", c.codigo_interno_comprador)
    _t(el, "ResponsablePago", c.responsable_pago)
    _t(el, "InformacionAdicionalComprador", c.informacion_adicional_comprador)


def _build_totales(enc: etree._Element, t: Totales) -> None:
    el = etree.SubElement(enc, "Totales")
    _t(el, "MontoGravadoTotal", t.monto_gravado_total)
    _t(el, "MontoGravadoI1", t.monto_gravado_i1)
    _t(el, "MontoGravadoI2", t.monto_gravado_i2)
    _t(el, "MontoGravadoI3", t.monto_gravado_i3)
    _t(el, "MontoExento", t.monto_exento)
    _t(el, "ITBIS1", t.itbis1)
    _t(el, "ITBIS2", t.itbis2)
    _t(el, "ITBIS3", t.itbis3)
    _t(el, "TotalITBIS", t.total_itbis)
    _t(el, "TotalITBIS1", t.total_itbis1)
    _t(el, "TotalITBIS2", t.total_itbis2)
    _t(el, "TotalITBIS3", t.total_itbis3)
    _t(el, "MontoImpuestoAdicional", t.monto_impuesto_adicional)
    if t.impuestos_adicionales:
        ia = etree.SubElement(el, "ImpuestosAdicionales")
        for imp in t.impuestos_adicionales:
            i = etree.SubElement(ia, "ImpuestoAdicional")
            etree.SubElement(i, "TipoImpuesto").text = imp.tipo_impuesto
            etree.SubElement(i, "TasaImpuestoAdicional").text = imp.tasa_impuesto_adicional
            _t(i, "MontoImpuestoSelectivoConsumoEspecifico", imp.monto_impuesto_selectivo_consumo_especifico)
            _t(i, "MontoImpuestoSelectivoConsumoAdvalorem", imp.monto_impuesto_selectivo_consumo_advalorem)
            _t(i, "OtrosImpuestosAdicionales", imp.otros_impuestos_adicionales)
    etree.SubElement(el, "MontoTotal").text = t.monto_total
    _t(el, "MontoNoFacturable", t.monto_no_facturable)
    _t(el, "MontoPeriodo", t.monto_periodo)
    _t(el, "SaldoAnterior", t.saldo_anterior)
    _t(el, "MontoAvancePago", t.monto_avance_pago)
    _t(el, "ValorPagar", t.valor_pagar)
    _t(el, "TotalITBISRetenido", t.total_itbis_retenido)
    _t(el, "TotalISRRetencion", t.total_isr_retencion)
    _t(el, "TotalITBISPercepcion", t.total_itbis_percepcion)
    _t(el, "TotalISRPercepcion", t.total_isr_percepcion)


def _build_items(root: etree._Element, items: list[Item]) -> None:
    di = etree.SubElement(root, "DetallesItems")
    for item in items:
        el = etree.SubElement(di, "Item")
        etree.SubElement(el, "NumeroLinea").text = str(item.numero_linea)
        etree.SubElement(el, "IndicadorFacturacion").text = str(item.indicador_facturacion)
        if item.retencion:
            r = etree.SubElement(el, "Retencion")
            _t(r, "IndicadorAgenteRetencionoPercepcion",
               item.retencion.indicador_agente_retencion_o_percepcion)
            _t(r, "MontoITBISRetenido", item.retencion.monto_itbis_retenido)
            _t(r, "MontoISRRetenido", item.retencion.monto_isr_retenido)
        etree.SubElement(el, "NombreItem").text = item.nombre_item
        etree.SubElement(el, "IndicadorBienoServicio").text = str(item.indicador_bien_o_servicio)
        _t(el, "DescripcionItem", item.descripcion_item)
        etree.SubElement(el, "CantidadItem").text = item.cantidad_item
        _t(el, "UnidadMedida", item.unidad_medida)
        _t(el, "PrecioUnitarioReferencia", item.precio_unitario_referencia)
        etree.SubElement(el, "PrecioUnitarioItem").text = item.precio_unitario_item
        _t(el, "DescuentoMonto", item.descuento_monto)
        _t(el, "RecargoMonto", item.recargo_monto)
        etree.SubElement(el, "MontoItem").text = item.monto_item


# ---------------------------------------------------------------------------
# Helpers — tipo 33
# ---------------------------------------------------------------------------

def _require_33(doc: ECF33) -> None:
    if not doc.id_doc.fecha_vencimiento_secuencia:
        raise ECFMissingFieldError(
            "IdDoc.fecha_vencimiento_secuencia es obligatorio para e-CF tipo 33."
        )


def _require_34(doc: ECF34) -> None:
    if not doc.id_doc.encf:
        raise ECFMissingFieldError(
            "IdDoc.encf es obligatorio para e-CF tipo 34."
        )


def _build_id_doc33(enc: etree._Element, d: IdDoc33) -> None:
    """IdDoc para tipo 33: TipoeCF, eNCF, FechaVencimientoSecuencia (obligatorio)."""
    el = etree.SubElement(enc, "IdDoc")
    etree.SubElement(el, "TipoeCF").text = str(d.tipo_ecf)
    etree.SubElement(el, "eNCF").text = d.encf
    etree.SubElement(el, "FechaVencimientoSecuencia").text = d.fecha_vencimiento_secuencia
    _t(el, "IndicadorEnvioDiferido", d.indicador_envio_diferido)
    _t(el, "IndicadorMontoGravado", d.indicador_monto_gravado)
    _t(el, "IndicadorServicioTodoIncluido", d.indicador_servicio_todo_incluido)
    _t(el, "TipoIngresos", d.tipo_ingresos)
    etree.SubElement(el, "TipoPago").text = str(d.tipo_pago)
    _t(el, "FechaLimitePago", d.fecha_limite_pago)
    _t(el, "TerminoPago", d.termino_pago)
    if d.formas_pago:
        tfp = etree.SubElement(el, "TablaFormasPago")
        for fp in d.formas_pago:
            fdp = etree.SubElement(tfp, "FormaDePago")
            etree.SubElement(fdp, "FormaPago").text = str(fp.forma_pago)
            etree.SubElement(fdp, "MontoPago").text = fp.monto_pago
    _t(el, "TipoCuentaPago", d.tipo_cuenta_pago)
    _t(el, "NumeroCuentaPago", d.numero_cuenta_pago)
    _t(el, "BancoPago", d.banco_pago)
    _t(el, "FechaDesde", d.fecha_desde)
    _t(el, "FechaHasta", d.fecha_hasta)
    _t(el, "TotalPaginas", d.total_paginas)


def _build_id_doc34(enc: etree._Element, d: IdDoc34) -> None:
    """IdDoc para tipo 34: TipoeCF, eNCF, IndicadorNotaCredito (obligatorio).

    SIN TerminoPago, TablaFormasPago, TipoCuentaPago, NumeroCuentaPago,
    BancoPago — no existen en el XSD de tipo 34.
    """
    el = etree.SubElement(enc, "IdDoc")
    etree.SubElement(el, "TipoeCF").text = str(d.tipo_ecf)
    etree.SubElement(el, "eNCF").text = d.encf
    etree.SubElement(el, "IndicadorNotaCredito").text = str(d.indicador_nota_credito)
    _t(el, "IndicadorEnvioDiferido", d.indicador_envio_diferido)
    _t(el, "IndicadorMontoGravado", d.indicador_monto_gravado)
    _t(el, "IndicadorServicioTodoIncluido", d.indicador_servicio_todo_incluido)
    _t(el, "TipoIngresos", d.tipo_ingresos)
    etree.SubElement(el, "TipoPago").text = str(d.tipo_pago)
    _t(el, "FechaLimitePago", d.fecha_limite_pago)
    _t(el, "FechaDesde", d.fecha_desde)
    _t(el, "FechaHasta", d.fecha_hasta)
    _t(el, "TotalPaginas", d.total_paginas)


def _build_informacion_referencia(
    root: etree._Element, ref: InformacionReferencia,
) -> None:
    """InformacionReferencia block — required in types 33 and 34.

    XSD order: NCFModificado, RNCOtroContribuyente (optional),
    FechaNCFModificado, CodigoModificacion, RazonModificacion (optional).
    """
    el = etree.SubElement(root, "InformacionReferencia")
    etree.SubElement(el, "NCFModificado").text = ref.ncf_modificado
    _t(el, "RNCOtroContribuyente", ref.rnc_otro_contribuyente)
    etree.SubElement(el, "FechaNCFModificado").text = ref.fecha_ncf_modificado
    etree.SubElement(el, "CodigoModificacion").text = str(ref.codigo_modificacion)
    _t(el, "RazonModificacion", ref.razon_modificacion)


def _build_subtotales(root: etree._Element, subtotales: list[Subtotal]) -> None:
    if not subtotales:
        return
    st = etree.SubElement(root, "Subtotales")
    for sub in subtotales:
        el = etree.SubElement(st, "Subtotal")
        _t(el, "NumeroSubTotal", sub.numero_subtotal)
        _t(el, "DescripcionSubtotal", sub.descripcion_subtotal)
        _t(el, "Orden", sub.orden)
        _t(el, "SubTotalMontoGravadoTotal", sub.sub_total_monto_gravado_total)
        _t(el, "SubTotalMontoGravadoI1", sub.sub_total_monto_gravado_i1)
        _t(el, "SubTotalMontoGravadoI2", sub.sub_total_monto_gravado_i2)
        _t(el, "SubTotalMontoGravadoI3", sub.sub_total_monto_gravado_i3)
        _t(el, "SubTotaITBIS", sub.sub_tota_itbis)
        _t(el, "SubTotaITBIS1", sub.sub_tota_itbis1)
        _t(el, "SubTotaITBIS2", sub.sub_tota_itbis2)
        _t(el, "SubTotaITBIS3", sub.sub_tota_itbis3)
        _t(el, "SubTotalImpuestoAdicional", sub.sub_total_impuesto_adicional)
        _t(el, "SubTotalExento", sub.sub_total_exento)
        _t(el, "MontoSubTotal", sub.monto_sub_total)
        _t(el, "Lineas", sub.lineas)


def _build_descuentos_o_recargos(
    root: etree._Element, descuentos: list[DescuentoORecargo],
) -> None:
    if not descuentos:
        return
    dr = etree.SubElement(root, "DescuentosORecargos")
    for d in descuentos:
        el = etree.SubElement(dr, "DescuentoORecargo")
        etree.SubElement(el, "NumeroLinea").text = str(d.numero_linea)
        etree.SubElement(el, "TipoAjuste").text = str(d.tipo_ajuste)
        _t(el, "IndicadorNorma1007", d.indicador_norma_1007)
        _t(el, "DescripcionDescuentooRecargo", d.descripcion_descuentoo_recargo)
        _t(el, "TipoValor", d.tipo_valor)
        _t(el, "ValorDescuentooRecargo", d.valor_descuentoo_recargo)
        _t(el, "MontoDescuentooRecargo", d.monto_descuentoo_recargo)
        _t(el, "MontoDescuentooRecargoOtraMoneda", d.monto_descuentoo_recargo_otra_moneda)
        _t(el, "IndicadorFacturacionDescuentooRecargo", d.indicador_facturacion_descuentoo_recargo)


# ---------------------------------------------------------------------------
# Helpers — tipo 41 (Comprobante de Compras Electrónico)
# Orden de elementos según e-CF 41 v.1.0.xsd.
# ---------------------------------------------------------------------------

def _require_41(doc: ECF41) -> None:
    if not doc.id_doc.encf:
        raise ECFMissingFieldError(
            "IdDoc.encf es obligatorio para e-CF tipo 41."
        )
    if not doc.id_doc.fecha_vencimiento_secuencia:
        raise ECFMissingFieldError(
            "IdDoc.fecha_vencimiento_secuencia es obligatorio para e-CF tipo 41."
        )
    if doc.comprador is None:
        raise ECFMissingFieldError(
            "Comprador (proveedor) es obligatorio para e-CF tipo 41."
        )


def _build_id_doc41(enc: etree._Element, d: IdDoc41) -> None:
    """IdDoc para tipo 41: TipoeCF, eNCF, FechaVencimientoSecuencia.

    SIN IndicadorEnvioDiferido / IndicadorServicioTodoIncluido / TipoIngresos /
    FechaDesde / FechaHasta (no existen en el XSD de tipo 41).
    TipoPago es opcional (XSD minOccurs='0').
    """
    el = etree.SubElement(enc, "IdDoc")
    etree.SubElement(el, "TipoeCF").text = str(d.tipo_ecf)
    etree.SubElement(el, "eNCF").text = d.encf
    etree.SubElement(el, "FechaVencimientoSecuencia").text = d.fecha_vencimiento_secuencia
    _t(el, "IndicadorMontoGravado", d.indicador_monto_gravado)
    _t(el, "TipoPago", d.tipo_pago)
    _t(el, "FechaLimitePago", d.fecha_limite_pago)
    _t(el, "TerminoPago", d.termino_pago)
    if d.formas_pago:
        tfp = etree.SubElement(el, "TablaFormasPago")
        for fp in d.formas_pago:
            fdp = etree.SubElement(tfp, "FormaDePago")
            etree.SubElement(fdp, "FormaPago").text = str(fp.forma_pago)
            etree.SubElement(fdp, "MontoPago").text = fp.monto_pago
    _t(el, "TipoCuentaPago", d.tipo_cuenta_pago)
    _t(el, "NumeroCuentaPago", d.numero_cuenta_pago)
    _t(el, "BancoPago", d.banco_pago)
    _t(el, "TotalPaginas", d.total_paginas)


def _build_emisor41(enc: etree._Element, e: Emisor) -> None:
    """Emisor para tipo 41 — SIN CodigoVendedor, ZonaVenta y RutaVenta
    (no existen en el XSD de tipo 41)."""
    el = etree.SubElement(enc, "Emisor")
    etree.SubElement(el, "RNCEmisor").text = e.rnc_emisor
    etree.SubElement(el, "RazonSocialEmisor").text = e.razon_social_emisor
    _t(el, "NombreComercial", e.nombre_comercial)
    _t(el, "Sucursal", e.sucursal)
    etree.SubElement(el, "DireccionEmisor").text = e.direccion_emisor
    _t(el, "Municipio", e.municipio)
    _t(el, "Provincia", e.provincia)
    if e.telefonos:
        tte = etree.SubElement(el, "TablaTelefonoEmisor")
        for t in e.telefonos[:3]:
            etree.SubElement(tte, "TelefonoEmisor").text = t
    _t(el, "CorreoEmisor", e.correo_emisor)
    _t(el, "WebSite", e.web_site)
    _t(el, "ActividadEconomica", e.actividad_economica)
    _t(el, "NumeroFacturaInterna", e.numero_factura_interna)
    _t(el, "NumeroPedidoInterno", e.numero_pedido_interno)
    _t(el, "InformacionAdicionalEmisor", e.informacion_adicional_emisor)
    etree.SubElement(el, "FechaEmision").text = e.fecha_emision


def _build_comprador41(enc: etree._Element, c: Comprador41) -> None:
    """Comprador para tipo 41 — datos del PROVEEDOR informal.

    RNCComprador y RazonSocialComprador son obligatorios (XSD). No existe
    IdentificadorExtranjero ni los campos de entrega/orden de compra en 41.
    """
    el = etree.SubElement(enc, "Comprador")
    etree.SubElement(el, "RNCComprador").text = c.rnc_comprador
    etree.SubElement(el, "RazonSocialComprador").text = c.razon_social_comprador
    _t(el, "ContactoComprador", c.contacto_comprador)
    _t(el, "CorreoComprador", c.correo_comprador)
    _t(el, "DireccionComprador", c.direccion_comprador)
    _t(el, "MunicipioComprador", c.municipio_comprador)
    _t(el, "ProvinciaComprador", c.provincia_comprador)
    _t(el, "CodigoInternoComprador", c.codigo_interno_comprador)
    _t(el, "ResponsablePago", c.responsable_pago)
    _t(el, "InformacionAdicionalComprador", c.informacion_adicional_comprador)


def _build_totales41(enc: etree._Element, t: Totales) -> None:
    """Totales para tipo 41 — SIN MontoImpuestoAdicional, ImpuestosAdicionales
    ni MontoNoFacturable (no existen en el XSD de tipo 41)."""
    el = etree.SubElement(enc, "Totales")
    _t(el, "MontoGravadoTotal", t.monto_gravado_total)
    _t(el, "MontoGravadoI1", t.monto_gravado_i1)
    _t(el, "MontoGravadoI2", t.monto_gravado_i2)
    _t(el, "MontoGravadoI3", t.monto_gravado_i3)
    _t(el, "MontoExento", t.monto_exento)
    _t(el, "ITBIS1", t.itbis1)
    _t(el, "ITBIS2", t.itbis2)
    _t(el, "ITBIS3", t.itbis3)
    _t(el, "TotalITBIS", t.total_itbis)
    _t(el, "TotalITBIS1", t.total_itbis1)
    _t(el, "TotalITBIS2", t.total_itbis2)
    _t(el, "TotalITBIS3", t.total_itbis3)
    etree.SubElement(el, "MontoTotal").text = t.monto_total
    _t(el, "MontoPeriodo", t.monto_periodo)
    _t(el, "SaldoAnterior", t.saldo_anterior)
    _t(el, "MontoAvancePago", t.monto_avance_pago)
    _t(el, "ValorPagar", t.valor_pagar)
    _t(el, "TotalITBISRetenido", t.total_itbis_retenido)
    _t(el, "TotalISRRetencion", t.total_isr_retencion)
    _t(el, "TotalITBISPercepcion", t.total_itbis_percepcion)
    _t(el, "TotalISRPercepcion", t.total_isr_percepcion)


def _build_otra_moneda(enc: etree._Element, om) -> None:
    """OtraMoneda a nivel de Encabezado (tipo 41)."""
    if om is None:
        return
    el = etree.SubElement(enc, "OtraMoneda")
    _t(el, "TipoMoneda", om.tipo_moneda)
    _t(el, "TipoCambio", om.tipo_cambio)
    _t(el, "MontoGravadoTotalOtraMoneda", om.monto_gravado_total_otra_moneda)
    _t(el, "MontoGravado1OtraMoneda", om.monto_gravado1_otra_moneda)
    _t(el, "MontoGravado2OtraMoneda", om.monto_gravado2_otra_moneda)
    _t(el, "MontoGravado3OtraMoneda", om.monto_gravado3_otra_moneda)
    _t(el, "MontoExentoOtraMoneda", om.monto_exento_otra_moneda)
    _t(el, "TotalITBISOtraMoneda", om.total_itbis_otra_moneda)
    _t(el, "TotalITBIS1OtraMoneda", om.total_itbis1_otra_moneda)
    _t(el, "TotalITBIS2OtraMoneda", om.total_itbis2_otra_moneda)
    _t(el, "TotalITBIS3OtraMoneda", om.total_itbis3_otra_moneda)
    _t(el, "MontoTotalOtraMoneda", om.monto_total_otra_moneda)


def _build_items41(root: etree._Element, items: list[Item41]) -> None:
    """DetallesItems para tipo 41 — Retencion obligatoria por ítem y
    TablaCodigosItem / TablaSubDescuento / TablaSubRecargo / OtraMonedaDetalle."""
    di = etree.SubElement(root, "DetallesItems")
    for item in items:
        el = etree.SubElement(di, "Item")
        etree.SubElement(el, "NumeroLinea").text = str(item.numero_linea)
        if item.codigos_item:
            tc = etree.SubElement(el, "TablaCodigosItem")
            for ci in item.codigos_item:
                c = etree.SubElement(tc, "CodigosItem")
                etree.SubElement(c, "TipoCodigo").text = ci.tipo_codigo
                etree.SubElement(c, "CodigoItem").text = ci.codigo_item
        etree.SubElement(el, "IndicadorFacturacion").text = str(item.indicador_facturacion)
        if item.retencion:
            r = etree.SubElement(el, "Retencion")
            etree.SubElement(r, "IndicadorAgenteRetencionoPercepcion").text = str(
                item.retencion.indicador_agente_retencion_o_percepcion
            )
            _t(r, "MontoITBISRetenido", item.retencion.monto_itbis_retenido)
            _t(r, "MontoISRRetenido", item.retencion.monto_isr_retenido)
        etree.SubElement(el, "NombreItem").text = item.nombre_item
        etree.SubElement(el, "IndicadorBienoServicio").text = str(item.indicador_bien_o_servicio)
        _t(el, "DescripcionItem", item.descripcion_item)
        etree.SubElement(el, "CantidadItem").text = item.cantidad_item
        _t(el, "UnidadMedida", item.unidad_medida)
        _t(el, "FechaElaboracion", item.fecha_elaboracion)
        _t(el, "FechaVencimientoItem", item.fecha_vencimiento_item)
        etree.SubElement(el, "PrecioUnitarioItem").text = item.precio_unitario_item
        _t(el, "DescuentoMonto", item.descuento_monto)
        if item.sub_descuentos:
            tsd = etree.SubElement(el, "TablaSubDescuento")
            for sd in item.sub_descuentos:
                s = etree.SubElement(tsd, "SubDescuento")
                etree.SubElement(s, "TipoSubDescuento").text = sd.tipo_sub_descuento
                _t(s, "SubDescuentoPorcentaje", sd.sub_descuento_porcentaje)
                _t(s, "MontoSubDescuento", sd.monto_sub_descuento)
        _t(el, "RecargoMonto", item.recargo_monto)
        if item.sub_recargos:
            tsr = etree.SubElement(el, "TablaSubRecargo")
            for sr in item.sub_recargos:
                s = etree.SubElement(tsr, "SubRecargo")
                etree.SubElement(s, "TipoSubRecargo").text = sr.tipo_sub_recargo
                _t(s, "SubRecargoPorcentaje", sr.sub_recargo_porcentaje)
                _t(s, "MontoSubRecargo", sr.monto_sub_recargo)
        if item.otra_moneda_detalle:
            omd = etree.SubElement(el, "OtraMonedaDetalle")
            om = item.otra_moneda_detalle
            _t(omd, "PrecioOtraMoneda", om.precio_otra_moneda)
            _t(omd, "DescuentoOtraMoneda", om.descuento_otra_moneda)
            _t(omd, "RecargoOtraMoneda", om.recargo_otra_moneda)
            _t(omd, "MontoItemOtraMoneda", om.monto_item_otra_moneda)
        etree.SubElement(el, "MontoItem").text = item.monto_item


def _build_descuentos_o_recargos41(
    root: etree._Element, descuentos: list[DescuentoORecargo],
) -> None:
    """DescuentosORecargos para tipo 41 — SIN IndicadorNorma1007
    (no existe en el XSD de tipo 41)."""
    if not descuentos:
        return
    dr = etree.SubElement(root, "DescuentosORecargos")
    for d in descuentos:
        el = etree.SubElement(dr, "DescuentoORecargo")
        etree.SubElement(el, "NumeroLinea").text = str(d.numero_linea)
        etree.SubElement(el, "TipoAjuste").text = str(d.tipo_ajuste)
        _t(el, "DescripcionDescuentooRecargo", d.descripcion_descuentoo_recargo)
        _t(el, "TipoValor", d.tipo_valor)
        _t(el, "ValorDescuentooRecargo", d.valor_descuentoo_recargo)
        _t(el, "MontoDescuentooRecargo", d.monto_descuentoo_recargo)
        _t(el, "MontoDescuentooRecargoOtraMoneda", d.monto_descuentoo_recargo_otra_moneda)
        _t(el, "IndicadorFacturacionDescuentooRecargo", d.indicador_facturacion_descuentoo_recargo)


def _build_paginacion(root: etree._Element, paginas: list[Pagina]) -> None:
    """Paginacion para tipo 41 (opcional)."""
    if not paginas:
        return
    pg = etree.SubElement(root, "Paginacion")
    for p in paginas:
        el = etree.SubElement(pg, "Pagina")
        _t(el, "PaginaNo", p.pagina_no)
        _t(el, "NoLineaDesde", p.no_linea_desde)
        _t(el, "NoLineaHasta", p.no_linea_hasta)
        _t(el, "SubtotalMontoGravadoPagina", p.subtotal_monto_gravado_pagina)
        _t(el, "SubtotalMontoGravado1Pagina", p.subtotal_monto_gravado1_pagina)
        _t(el, "SubtotalMontoGravado2Pagina", p.subtotal_monto_gravado2_pagina)
        _t(el, "SubtotalMontoGravado3Pagina", p.subtotal_monto_gravado3_pagina)
        _t(el, "SubtotalExentoPagina", p.subtotal_exento_pagina)
        _t(el, "SubtotalItbisPagina", p.subtotal_itbis_pagina)
        _t(el, "SubtotalItbis1Pagina", p.subtotal_itbis1_pagina)
        _t(el, "SubtotalItbis2Pagina", p.subtotal_itbis2_pagina)
        _t(el, "SubtotalItbis3Pagina", p.subtotal_itbis3_pagina)
        _t(el, "MontoSubtotalPagina", p.monto_subtotal_pagina)


def _build_informacion_referencia41(
    root: etree._Element, ref: InformacionReferencia,
) -> None:
    """InformacionReferencia para tipo 41 — todos los campos opcionales y
    SIN RazonModificacion (no existe en el XSD de tipo 41)."""
    if ref is None:
        return
    el = etree.SubElement(root, "InformacionReferencia")
    _t(el, "NCFModificado", ref.ncf_modificado)
    _t(el, "RNCOtroContribuyente", ref.rnc_otro_contribuyente)
    _t(el, "FechaNCFModificado", ref.fecha_ncf_modificado)
    _t(el, "CodigoModificacion", ref.codigo_modificacion)


# ---------------------------------------------------------------------------
# Builders para e-CF tipo 43 (Gastos Menores Electrónico)
#
# Orden de secciones según XSD e-CF 43 v.1.0.xsd. SIN sección Comprador
# (no existe en el XSD 43). La regla de IndicadorFacturacion = 4 se valida
# en _require_43 con ECFValidationError (no en el XSD).
# ---------------------------------------------------------------------------


def _require_43(doc: ECF43) -> None:
    """Requisitos mínimos específicos del 43 (además de los del 41)."""
    if not doc.id_doc.encf:
        raise ECFMissingFieldError("Encabezado.IdDoc.eNCF es requerido para e-CF 43")
    if not doc.id_doc.fecha_vencimiento_secuencia:
        raise ECFMissingFieldError(
            "Encabezado.IdDoc.FechaVencimientoSecuencia es requerido para e-CF 43"
        )
    if not doc.emisor.fecha_emision:
        raise ECFMissingFieldError("Encabezado.Emisor.FechaEmision es requerida para e-CF 43")
    for item in doc.items:
        if item.indicador_facturacion != 4:
            raise ECFValidationError(
                "Item " + str(item.numero_linea) +
                ": el IndicadorFacturacion de un e-CF 43 debe ser 4 (Exento) "
                "— nota DGII para tipos 43/44/47"
            )


def _build_id_doc43(root: etree._Element, id_doc: IdDoc43) -> None:
    """IdDoc para tipo 43 (Gastos Menores)."""
    el = etree.SubElement(root, "IdDoc")
    etree.SubElement(el, "TipoeCF").text = str(id_doc.tipo_ecf)
    etree.SubElement(el, "eNCF").text = id_doc.encf
    etree.SubElement(el, "FechaVencimientoSecuencia").text = id_doc.fecha_vencimiento_secuencia
    _t(el, "TipoPago", id_doc.tipo_pago)
    _t(el, "TotalPaginas", id_doc.total_paginas)


def _build_items43(root: etree._Element, items: list[Item43]) -> None:
    """DetallesItems para tipo 43 — ítems 100% exentos (IF=4), SIN Retencion
    ni descuentos/recargos por ítem (no existen en el XSD 43)."""
    if not items:
        return
    det = etree.SubElement(root, "DetallesItems")
    for item in items:
        el = etree.SubElement(det, "Item")
        etree.SubElement(el, "NumeroLinea").text = str(item.numero_linea)
        if item.codigos_item:
            tci = etree.SubElement(el, "TablaCodigosItem")
            for codigo in item.codigos_item:
                ce = etree.SubElement(tci, "CodigosItem")
                etree.SubElement(ce, "TipoCodigo").text = str(codigo.tipo_codigo)
                etree.SubElement(ce, "CodigoItem").text = str(codigo.codigo_item)
        etree.SubElement(el, "IndicadorFacturacion").text = str(item.indicador_facturacion)
        etree.SubElement(el, "NombreItem").text = item.nombre_item
        etree.SubElement(el, "IndicadorBienoServicio").text = str(item.indicador_bien_o_servicio)
        _t(el, "DescripcionItem", item.descripcion_item)
        etree.SubElement(el, "CantidadItem").text = item.cantidad_item
        _t(el, "UnidadMedida", item.unidad_medida)
        etree.SubElement(el, "PrecioUnitarioItem").text = item.precio_unitario_item
        om = item.otra_moneda_detalle
        if om is not None:
            omd = etree.SubElement(el, "OtraMonedaDetalle")
            _t(omd, "PrecioOtraMoneda", om.precio_otra_moneda)
            _t(omd, "DescuentoOtraMoneda", om.descuento_otra_moneda)
            _t(omd, "RecargoOtraMoneda", om.recargo_otra_moneda)
            _t(omd, "MontoItemOtraMoneda", om.monto_item_otra_moneda)
        etree.SubElement(el, "MontoItem").text = item.monto_item


def _build_subtotales43(root: etree._Element, subtotales: list[Subtotal]) -> None:
    """Subtotales para tipo 43 — SOLO los 6 campos que existen en el XSD 43
    (sin gravado/ITBIS/impuesto adicional)."""
    if not subtotales:
        return
    st = etree.SubElement(root, "Subtotales")
    for sub in subtotales:
        el = etree.SubElement(st, "Subtotal")
        _t(el, "NumeroSubTotal", sub.numero_subtotal)
        _t(el, "DescripcionSubtotal", sub.descripcion_subtotal)
        _t(el, "Orden", sub.orden)
        _t(el, "SubTotalExento", sub.sub_total_exento)
        _t(el, "MontoSubTotal", sub.monto_sub_total)
        _t(el, "Lineas", sub.lineas)


def _build_paginacion43(root: etree._Element, paginas: list[Pagina]) -> None:
    """Paginacion para tipo 43 — SOLO los 5 campos que existen en el XSD 43
    (sin gravado/ITBIS)."""
    if not paginas:
        return
    pg = etree.SubElement(root, "Paginacion")
    for p in paginas:
        el = etree.SubElement(pg, "Pagina")
        _t(el, "PaginaNo", p.pagina_no)
        _t(el, "NoLineaDesde", p.no_linea_desde)
        _t(el, "NoLineaHasta", p.no_linea_hasta)
        _t(el, "SubtotalExentoPagina", p.subtotal_exento_pagina)
        _t(el, "MontoSubtotalPagina", p.monto_subtotal_pagina)


def _build_otra_moneda43(root: etree._Element, otra_moneda: OtraMoneda) -> None:
    """OtraMoneda para tipo 43 — SOLO los 4 campos del XSD 43 (sin
    gravado/ITBIS)."""
    if otra_moneda is None:
        return
    om = etree.SubElement(root, "OtraMoneda")
    _t(om, "TipoMoneda", otra_moneda.tipo_moneda)
    _t(om, "TipoCambio", otra_moneda.tipo_cambio)
    _t(om, "MontoExentoOtraMoneda", otra_moneda.monto_exento_otra_moneda)
    _t(om, "MontoTotalOtraMoneda", otra_moneda.monto_total_otra_moneda)


def build_ecf43(doc: ECF43) -> etree._Element:
    """Construye el XML del e-CF 43 (Gastos Menores Electrónico).

    Reglas específicas del 43 aplicadas aquí:
    - FechaVencimientoSecuencia es obligatoria.
    - IndicadorFacturacion = 4 (Exento) en todos los ítems.
    - Totales sin MontoGravado/ITBIS; solo MontoExento + MontoTotal
      (+ opcionales de periodo/saldo/avance/valor a pagar).
    - Sin sección Comprador.
    """
    _require_43(doc)

    root = etree.Element("ECF")
    encabezado = etree.SubElement(root, "Encabezado")
    etree.SubElement(encabezado, "Version").text = "1.0"
    _build_id_doc43(encabezado, doc.id_doc)
    _build_emisor41(encabezado, doc.emisor)
    _build_totales(encabezado, doc.totales)
    _build_otra_moneda43(encabezado, doc.otra_moneda)

    _build_items43(root, doc.items)
    _build_subtotales43(root, doc.subtotales)
    _build_paginacion43(root, doc.paginas)
    _build_informacion_referencia41(root, doc.informacion_referencia)

    etree.SubElement(root, "FechaHoraFirma").text = doc.fecha_hora_firma
    return root


# ---------------------------------------------------------------------------
# Builders para e-CF tipo 44 (Regímenes Especiales)
#
# Orden de secciones según XSD e-CF 44 v.1.0.xsd.
# Diferencias clave: Comprador obligatorio (RNC opcional), Transporte opcional,
# Totales con ImpuestoAdicional, Ítems con TablaImpuestoAdicional (sin Retencion),
# Subtotales/Paginación con SubTotalImpuestoAdicional, DescuentosORecargos
# sin IndicadorNorma1007.
# ---------------------------------------------------------------------------


def _require_44(doc: ECF44) -> None:
    """Requisitos mínimos específicos del 44."""
    if not doc.id_doc.encf:
        raise ECFMissingFieldError("Encabezado.IdDoc.eNCF es requerido para e-CF 44")
    if not doc.id_doc.fecha_vencimiento_secuencia:
        raise ECFMissingFieldError(
            "Encabezado.IdDoc.FechaVencimientoSecuencia es requerido para e-CF 44"
        )
    if not doc.emisor.fecha_emision:
        raise ECFMissingFieldError("Encabezado.Emisor.FechaEmision es requerida para e-CF 44")
    if not doc.comprador or not doc.comprador.razon_social_comprador:
        raise ECFMissingFieldError("Encabezado.Comprador.RazonSocialComprador es requerido para e-CF 44")
    if not doc.comprador.rnc_comprador and not doc.comprador.identificador_extranjero:
        raise ECFMissingFieldError(
            "Encabezado.Comprador debe tener RNCComprador o IdentificadorExtranjero para e-CF 44"
        )
    for item in doc.items:
        if item.indicador_facturacion != 4:
            raise ECFValidationError(
                "Item " + str(item.numero_linea) +
                ": el IndicadorFacturacion de un e-CF 44 debe ser 4 (Exento) "
                "— nota DGII para tipos 43/44/47"
            )


def _build_id_doc44(root: etree._Element, id_doc: IdDoc44) -> None:
    """IdDoc para tipo 44 (Regímenes Especiales)."""
    el = etree.SubElement(root, "IdDoc")
    etree.SubElement(el, "TipoeCF").text = str(id_doc.tipo_ecf)
    etree.SubElement(el, "eNCF").text = id_doc.encf
    etree.SubElement(el, "FechaVencimientoSecuencia").text = id_doc.fecha_vencimiento_secuencia
    _t(el, "IndicadorEnvioDiferido", id_doc.indicador_envio_diferido)
    _t(el, "IndicadorServicioTodoIncluido", id_doc.indicador_servicio_todo_incluido)
    etree.SubElement(el, "TipoIngresos").text = id_doc.tipo_ingresos
    etree.SubElement(el, "TipoPago").text = str(id_doc.tipo_pago)
    _t(el, "FechaLimitePago", id_doc.fecha_limite_pago)
    _t(el, "TerminoPago", id_doc.termino_pago)
    if id_doc.formas_pago:
        tfp = etree.SubElement(el, "TablaFormasPago")
        for fp in id_doc.formas_pago:
            fpe = etree.SubElement(tfp, "FormaDePago")
            etree.SubElement(fpe, "FormaPago").text = str(fp.forma_pago)
            etree.SubElement(fpe, "MontoPago").text = str(fp.monto_pago)
    _t(el, "TipoCuentaPago", id_doc.tipo_cuenta_pago)
    _t(el, "NumeroCuentaPago", id_doc.numero_cuenta_pago)
    _t(el, "BancoPago", id_doc.banco_pago)
    _t(el, "FechaDesde", id_doc.fecha_desde)
    _t(el, "FechaHasta", id_doc.fecha_hasta)
    _t(el, "TotalPaginas", id_doc.total_paginas)


def _build_comprador44(root: etree._Element, comprador: Comprador44) -> None:
    """Comprador para tipo 44."""
    el = etree.SubElement(root, "Comprador")
    _t(el, "RNCComprador", comprador.rnc_comprador)
    _t(el, "IdentificadorExtranjero", comprador.identificador_extranjero)
    etree.SubElement(el, "RazonSocialComprador").text = comprador.razon_social_comprador
    _t(el, "ContactoComprador", comprador.contacto_comprador)
    _t(el, "CorreoComprador", comprador.correo_comprador)
    _t(el, "DireccionComprador", comprador.direccion_comprador)
    _t(el, "MunicipioComprador", comprador.municipio_comprador)
    _t(el, "ProvinciaComprador", comprador.provincia_comprador)
    _t(el, "CodigoInternoComprador", comprador.codigo_interno_comprador)
    _t(el, "InformacionAdicionalComprador", comprador.informacion_adicional_comprador)


def _build_transporte44(root: etree._Element, transporte: Transporte) -> None:
    """Transporte para tipo 44 (opcional)."""
    if transporte is None:
        return
    el = etree.SubElement(root, "Transporte")
    _t(el, "Conductor", transporte.conductor)
    _t(el, "DocumentoTransporte", transporte.documento_transporte)
    _t(el, "Ficha", transporte.ficha)
    _t(el, "Placa", transporte.placa)
    _t(el, "RutaTransporte", transporte.ruta_transporte)
    _t(el, "ZonaTransporte", transporte.zona_transporte)
    _t(el, "NumeroAlbaran", transporte.numero_albaran)


def _build_items44(root: etree._Element, items: list[Item44]) -> None:
    """DetallesItems para tipo 44 — SIN Retencion, CON TablaImpuestoAdicional."""
    if not items:
        return
    det = etree.SubElement(root, "DetallesItems")
    for item in items:
        el = etree.SubElement(det, "Item")
        etree.SubElement(el, "NumeroLinea").text = str(item.numero_linea)
        if item.codigos_item:
            tci = etree.SubElement(el, "TablaCodigosItem")
            for codigo in item.codigos_item:
                ce = etree.SubElement(tci, "CodigosItem")
                etree.SubElement(ce, "TipoCodigo").text = str(codigo.tipo_codigo)
                etree.SubElement(ce, "CodigoItem").text = str(codigo.codigo_item)
        etree.SubElement(el, "IndicadorFacturacion").text = str(item.indicador_facturacion)
        etree.SubElement(el, "NombreItem").text = item.nombre_item
        etree.SubElement(el, "IndicadorBienoServicio").text = str(item.indicador_bien_o_servicio)
        _t(el, "DescripcionItem", item.descripcion_item)
        etree.SubElement(el, "CantidadItem").text = item.cantidad_item
        _t(el, "UnidadMedida", item.unidad_medida)
        _t(el, "FechaElaboracion", item.fecha_elaboracion)
        _t(el, "FechaVencimientoItem", item.fecha_vencimiento_item)
        etree.SubElement(el, "PrecioUnitarioItem").text = item.precio_unitario_item
        _t(el, "DescuentoMonto", item.descuento_monto)
        if item.sub_descuentos:
            tsd = etree.SubElement(el, "TablaSubDescuento")
            for sd in item.sub_descuentos:
                sde = etree.SubElement(tsd, "SubDescuento")
                etree.SubElement(sde, "TipoSubDescuento").text = sd.tipo_sub_descuento
                _t(sde, "SubDescuentoPorcentaje", sd.sub_descuento_porcentaje)
                _t(sde, "MontoSubDescuento", sd.monto_sub_descuento)
        _t(el, "RecargoMonto", item.recargo_monto)
        if item.sub_recargos:
            tsr = etree.SubElement(el, "TablaSubRecargo")
            for sr in item.sub_recargos:
                sre = etree.SubElement(tsr, "SubRecargo")
                etree.SubElement(sre, "TipoSubRecargo").text = sr.tipo_sub_recargo
                _t(sre, "SubRecargoPorcentaje", sr.sub_recargo_porcentaje)
                _t(sre, "MontoSubRecargo", sr.monto_sub_recargo)
        if item.impuestos_adicionales:
            tia = etree.SubElement(el, "TablaImpuestoAdicional")
            for ia in item.impuestos_adicionales:
                iae = etree.SubElement(tia, "ImpuestoAdicional")
                etree.SubElement(iae, "TipoImpuesto").text = ia.tipo_impuesto
        om = item.otra_moneda_detalle
        if om is not None:
            omd = etree.SubElement(el, "OtraMonedaDetalle")
            _t(omd, "PrecioOtraMoneda", om.precio_otra_moneda)
            _t(omd, "DescuentoOtraMoneda", om.descuento_otra_moneda)
            _t(omd, "RecargoOtraMoneda", om.recargo_otra_moneda)
            _t(omd, "MontoItemOtraMoneda", om.monto_item_otra_moneda)
        etree.SubElement(el, "MontoItem").text = item.monto_item


def _build_subtotales44(root: etree._Element, subtotales: list[Subtotal]) -> None:
    """Subtotales para tipo 44 — incluye SubTotalImpuestoAdicional."""
    if not subtotales:
        return
    st = etree.SubElement(root, "Subtotales")
    for sub in subtotales:
        el = etree.SubElement(st, "Subtotal")
        _t(el, "NumeroSubTotal", sub.numero_subtotal)
        _t(el, "DescripcionSubtotal", sub.descripcion_subtotal)
        _t(el, "Orden", sub.orden)
        _t(el, "SubTotalImpuestoAdicional", sub.sub_total_impuesto_adicional)
        _t(el, "SubTotalExento", sub.sub_total_exento)
        _t(el, "MontoSubTotal", sub.monto_sub_total)
        _t(el, "Lineas", sub.lineas)


def _build_paginacion44(root: etree._Element, paginas: list[Pagina]) -> None:
    """Paginacion para tipo 44 — incluye SubtotalImpuestoAdicionalPagina."""
    if not paginas:
        return
    pg = etree.SubElement(root, "Paginacion")
    for p in paginas:
        el = etree.SubElement(pg, "Pagina")
        _t(el, "PaginaNo", p.pagina_no)
        _t(el, "NoLineaDesde", p.no_linea_desde)
        _t(el, "NoLineaHasta", p.no_linea_hasta)
        _t(el, "SubtotalExentoPagina", p.subtotal_exento_pagina)
        _t(el, "SubtotalImpuestoAdicionalPagina", p.subtotal_impuesto_adicional_pagina)
        _t(el, "MontoSubtotalPagina", p.monto_subtotal_pagina)
        _t(el, "SubtotalMontoNoFacturablePagina", p.subtotal_monto_no_facturable_pagina)


def _build_descuentos_o_recargos44(
    root: etree._Element, descuentos: list[DescuentoORecargo],
) -> None:
    """DescuentosORecargos para tipo 44 — SIN IndicadorNorma1007."""
    if not descuentos:
        return
    dr = etree.SubElement(root, "DescuentosORecargos")
    for d in descuentos:
        el = etree.SubElement(dr, "DescuentoORecargo")
        etree.SubElement(el, "NumeroLinea").text = str(d.numero_linea)
        etree.SubElement(el, "TipoAjuste").text = str(d.tipo_ajuste)
        _t(el, "DescripcionDescuentooRecargo", d.descripcion_descuentoo_recargo)
        _t(el, "TipoValor", d.tipo_valor)
        _t(el, "ValorDescuentooRecargo", d.valor_descuentoo_recargo)
        _t(el, "MontoDescuentooRecargo", d.monto_descuentoo_recargo)
        _t(el, "MontoDescuentooRecargoOtraMoneda", d.monto_descuentoo_recargo_otra_moneda)
        _t(el, "IndicadorFacturacionDescuentooRecargo", d.indicador_facturacion_descuentoo_recargo)


def _build_otra_moneda44(root: etree._Element, otra_moneda: OtraMoneda) -> None:
    """OtraMoneda para tipo 44 — incluye campos de ImpuestoAdicional."""
    if otra_moneda is None:
        return
    om = etree.SubElement(root, "OtraMoneda")
    _t(om, "TipoMoneda", otra_moneda.tipo_moneda)
    _t(om, "TipoCambio", otra_moneda.tipo_cambio)
    _t(om, "MontoExentoOtraMoneda", otra_moneda.monto_exento_otra_moneda)
    _t(om, "MontoImpuestoAdicionalOtraMoneda", otra_moneda.monto_impuesto_adicional_otra_moneda)
    if otra_moneda.impuestos_adicionales_otra_moneda:
        iam = etree.SubElement(om, "ImpuestosAdicionalesOtraMoneda")
        for ia in otra_moneda.impuestos_adicionales_otra_moneda:
            iae = etree.SubElement(iam, "ImpuestoAdicionalOtraMoneda")
            _t(iae, "TipoImpuestoOtraMoneda", ia.tipo_impuesto_otra_moneda)
            _t(iae, "TasaImpuestoAdicionalOtraMoneda", ia.tasa_impuesto_adicional_otra_moneda)
            _t(iae, "OtrosImpuestosAdicionalesOtraMoneda", ia.otros_impuestos_adicionales_otra_moneda)
    _t(om, "MontoTotalOtraMoneda", otra_moneda.monto_total_otra_moneda)


def build_ecf44(doc: ECF44) -> etree._Element:
    """Construye el XML del e-CF 44 (Regímenes Especiales)."""
    _require_44(doc)

    root = etree.Element("ECF")
    encabezado = etree.SubElement(root, "Encabezado")
    etree.SubElement(encabezado, "Version").text = "1.0"
    _build_id_doc44(encabezado, doc.id_doc)
    _build_emisor41(encabezado, doc.emisor)
    _build_comprador44(encabezado, doc.comprador)
    _build_transporte44(encabezado, doc.transporte)
    _build_totales(encabezado, doc.totales)
    _build_otra_moneda44(encabezado, doc.otra_moneda)

    _build_items44(root, doc.items)
    _build_subtotales44(root, doc.subtotales)
    _build_descuentos_o_recargos44(root, doc.descuentos_o_recargos)
    _build_paginacion44(root, doc.paginas)
    _build_informacion_referencia41(root, doc.informacion_referencia)

    etree.SubElement(root, "FechaHoraFirma").text = doc.fecha_hora_firma
    return root


# ---------------------------------------------------------------------------
# Builders para e-CF tipo 45 (Gubernamental)
#
# Orden de secciones según XSD e-CF 45 v.1.0.xsd.
# Diferencias clave: Comprador obligatorio con RNC, Ítems con Retencion
# obligatoria, Subtotales/Paginación con gravado/ITBIS/ImpuestoAdicional,
# DescuentosORecargos CON IndicadorNorma1007.
# ---------------------------------------------------------------------------


def _require_45(doc: ECF45) -> None:
    """Requisitos mínimos específicos del 45."""
    if not doc.id_doc.encf:
        raise ECFMissingFieldError("Encabezado.IdDoc.eNCF es requerido para e-CF 45")
    if not doc.id_doc.fecha_vencimiento_secuencia:
        raise ECFMissingFieldError(
            "Encabezado.IdDoc.FechaVencimientoSecuencia es requerido para e-CF 45"
        )
    if not doc.emisor.fecha_emision:
        raise ECFMissingFieldError("Encabezado.Emisor.FechaEmision es requerida para e-CF 45")
    if not doc.comprador or not doc.comprador.razon_social_comprador:
        raise ECFMissingFieldError("Encabezado.Comprador.RazonSocialComprador es requerido para e-CF 45")
    if not doc.comprador.rnc_comprador:
        raise ECFMissingFieldError("Encabezado.Comprador.RNCComprador es requerido para e-CF 45")
    for item in doc.items:
        if item.retencion is None:
            raise ECFValidationError(
                f"Item {item.numero_linea}: Retencion es obligatoria en e-CF 45"
            )
        if item.retencion.indicador_agente_retencion_o_percepcion is None:
            raise ECFValidationError(
                f"Item {item.numero_linea}: IndicadorAgenteRetencionoPercepcion es requerido en Retencion"
            )


def _build_id_doc45(root: etree._Element, id_doc: IdDoc45) -> None:
    """IdDoc para tipo 45 (Gubernamental)."""
    el = etree.SubElement(root, "IdDoc")
    etree.SubElement(el, "TipoeCF").text = str(id_doc.tipo_ecf)
    etree.SubElement(el, "eNCF").text = id_doc.encf
    etree.SubElement(el, "FechaVencimientoSecuencia").text = id_doc.fecha_vencimiento_secuencia
    _t(el, "IndicadorEnvioDiferido", id_doc.indicador_envio_diferido)
    _t(el, "IndicadorMontoGravado", id_doc.indicador_monto_gravado)
    _t(el, "IndicadorServicioTodoIncluido", id_doc.indicador_servicio_todo_incluido)
    etree.SubElement(el, "TipoIngresos").text = id_doc.tipo_ingresos
    etree.SubElement(el, "TipoPago").text = str(id_doc.tipo_pago)
    _t(el, "FechaLimitePago", id_doc.fecha_limite_pago)
    _t(el, "TerminoPago", id_doc.termino_pago)
    if id_doc.formas_pago:
        tfp = etree.SubElement(el, "TablaFormasPago")
        for fp in id_doc.formas_pago:
            fpe = etree.SubElement(tfp, "FormaDePago")
            etree.SubElement(fpe, "FormaPago").text = str(fp.forma_pago)
            etree.SubElement(fpe, "MontoPago").text = str(fp.monto_pago)
    _t(el, "TipoCuentaPago", id_doc.tipo_cuenta_pago)
    _t(el, "NumeroCuentaPago", id_doc.numero_cuenta_pago)
    _t(el, "BancoPago", id_doc.banco_pago)
    _t(el, "FechaDesde", id_doc.fecha_desde)
    _t(el, "FechaHasta", id_doc.fecha_hasta)
    _t(el, "TotalPaginas", id_doc.total_paginas)


def _build_comprador45(root: etree._Element, comprador: Comprador45) -> None:
    """Comprador para tipo 45."""
    el = etree.SubElement(root, "Comprador")
    etree.SubElement(el, "RNCComprador").text = comprador.rnc_comprador
    etree.SubElement(el, "RazonSocialComprador").text = comprador.razon_social_comprador
    _t(el, "ContactoComprador", comprador.contacto_comprador)
    _t(el, "CorreoComprador", comprador.correo_comprador)
    _t(el, "DireccionComprador", comprador.direccion_comprador)
    _t(el, "MunicipioComprador", comprador.municipio_comprador)
    _t(el, "ProvinciaComprador", comprador.provincia_comprador)
    _t(el, "FechaEntrega", comprador.fecha_entrega)
    _t(el, "ContactoEntrega", comprador.contacto_entrega)
    _t(el, "DireccionEntrega", comprador.direccion_entrega)
    _t(el, "TelefonoAdicional", comprador.telefono_adicional)
    _t(el, "FechaOrdenCompra", comprador.fecha_orden_compra)
    _t(el, "NumeroOrdenCompra", comprador.numero_orden_compra)
    _t(el, "CodigoInternoComprador", comprador.codigo_interno_comprador)
    _t(el, "ResponsablePago", comprador.responsable_pago)
    _t(el, "InformacionAdicionalComprador", comprador.informacion_adicional_comprador)


def _build_items45(root: etree._Element, items: list[Item45]) -> None:
    """DetallesItems para tipo 45 — CON Retencion obligatoria."""
    if not items:
        return
    det = etree.SubElement(root, "DetallesItems")
    for item in items:
        el = etree.SubElement(det, "Item")
        etree.SubElement(el, "NumeroLinea").text = str(item.numero_linea)
        if item.codigos_item:
            tci = etree.SubElement(el, "TablaCodigosItem")
            for codigo in item.codigos_item:
                ce = etree.SubElement(tci, "CodigosItem")
                etree.SubElement(ce, "TipoCodigo").text = str(codigo.tipo_codigo)
                etree.SubElement(ce, "CodigoItem").text = str(codigo.codigo_item)
        etree.SubElement(el, "IndicadorFacturacion").text = str(item.indicador_facturacion)
        # Retencion obligatoria
        ret = item.retencion
        if ret is not None:
            re = etree.SubElement(el, "Retencion")
            etree.SubElement(re, "IndicadorAgenteRetencionoPercepcion").text = str(ret.indicador_agente_retencion_o_percepcion)
            _t(re, "MontoITBISRetenido", ret.monto_itbis_retenido)
            _t(re, "MontoISRRetenido", ret.monto_isr_retenido)
        etree.SubElement(el, "NombreItem").text = item.nombre_item
        etree.SubElement(el, "IndicadorBienoServicio").text = str(item.indicador_bien_o_servicio)
        _t(el, "DescripcionItem", item.descripcion_item)
        etree.SubElement(el, "CantidadItem").text = item.cantidad_item
        _t(el, "UnidadMedida", item.unidad_medida)
        _t(el, "FechaElaboracion", item.fecha_elaboracion)
        _t(el, "FechaVencimientoItem", item.fecha_vencimiento_item)
        etree.SubElement(el, "PrecioUnitarioItem").text = item.precio_unitario_item
        _t(el, "DescuentoMonto", item.descuento_monto)
        if item.sub_descuentos:
            tsd = etree.SubElement(el, "TablaSubDescuento")
            for sd in item.sub_descuentos:
                sde = etree.SubElement(tsd, "SubDescuento")
                etree.SubElement(sde, "TipoSubDescuento").text = sd.tipo_sub_descuento
                _t(sde, "SubDescuentoPorcentaje", sd.sub_descuento_porcentaje)
                _t(sde, "MontoSubDescuento", sd.monto_sub_descuento)
        _t(el, "RecargoMonto", item.recargo_monto)
        if item.sub_recargos:
            tsr = etree.SubElement(el, "TablaSubRecargo")
            for sr in item.sub_recargos:
                sre = etree.SubElement(tsr, "SubRecargo")
                etree.SubElement(sre, "TipoSubRecargo").text = sr.tipo_sub_recargo
                _t(sre, "SubRecargoPorcentaje", sr.sub_recargo_porcentaje)
                _t(sre, "MontoSubRecargo", sr.monto_sub_recargo)
        om = item.otra_moneda_detalle
        if om is not None:
            omd = etree.SubElement(el, "OtraMonedaDetalle")
            _t(omd, "PrecioOtraMoneda", om.precio_otra_moneda)
            _t(omd, "DescuentoOtraMoneda", om.descuento_otra_moneda)
            _t(omd, "RecargoOtraMoneda", om.recargo_otra_moneda)
            _t(omd, "MontoItemOtraMoneda", om.monto_item_otra_moneda)
        etree.SubElement(el, "MontoItem").text = item.monto_item


def build_ecf45(doc: ECF45) -> etree._Element:
    """Construye el XML del e-CF 45 (Gubernamental)."""
    _require_45(doc)

    root = etree.Element("ECF")
    encabezado = etree.SubElement(root, "Encabezado")
    etree.SubElement(encabezado, "Version").text = "1.0"
    _build_id_doc45(encabezado, doc.id_doc)
    _build_emisor41(encabezado, doc.emisor)
    _build_comprador45(encabezado, doc.comprador)
    _build_totales(encabezado, doc.totales)
    _build_otra_moneda44(encabezado, doc.otra_moneda)  # Reutilizar 44 (tiene impuestos adicionales)

    _build_items45(root, doc.items)
    _build_subtotales(root, doc.subtotales)  # Reutilizar 33/41 (tiene gravado/ITBIS/impuesto adicional)
    _build_descuentos_o_recargos(root, doc.descuentos_o_recargos)  # Reutilizar 33 (con IndicadorNorma1007)
    _build_paginacion(root, doc.paginas)  # Reutilizar 41 (tiene gravado/ITBIS/impuesto adicional)
    _build_informacion_referencia41(root, doc.informacion_referencia)

    etree.SubElement(root, "FechaHoraFirma").text = doc.fecha_hora_firma
    return root


# ---------------------------------------------------------------------------
# Builders para e-CF tipo 46 (Exportaciones)
#
# Orden de secciones según XSD e-CF 46 v.1.0.xsd.
# Diferencias clave: Comprador con campos extranjeros (RNC opcional),
# InformacionesAdicionales de exportación, Transporte con ViaTransporte,
# Totales con ITBIS3 (sin ITBIS1/2), Ítems sin Retencion con sección Mineria,
# Subtotales/Paginación con gravado/ITBIS3, DescuentosORecargos sin
# IndicadorNorma1007.
# ---------------------------------------------------------------------------


def _require_46(doc: ECF46) -> None:
    """Requisitos mínimos específicos del 46."""
    if not doc.id_doc.encf:
        raise ECFMissingFieldError("Encabezado.IdDoc.eNCF es requerido para e-CF 46")
    if not doc.id_doc.fecha_vencimiento_secuencia:
        raise ECFMissingFieldError(
            "Encabezado.IdDoc.FechaVencimientoSecuencia es requerido para e-CF 46"
        )
    if not doc.id_doc.tipo_ingresos:
        raise ECFMissingFieldError(
            "Encabezado.IdDoc.TipoIngresos es requerido para e-CF 46"
        )
    if not doc.emisor.fecha_emision:
        raise ECFMissingFieldError("Encabezado.Emisor.FechaEmision es requerida para e-CF 46")
    if not doc.comprador or not doc.comprador.razon_social_comprador:
        raise ECFMissingFieldError(
            "Encabezado.Comprador.RazonSocialComprador es requerido para e-CF 46"
        )
    if not doc.comprador.rnc_comprador and not doc.comprador.identificador_extranjero:
        raise ECFMissingFieldError(
            "Encabezado.Comprador debe tener RNCComprador o IdentificadorExtranjero para e-CF 46"
        )


def _build_id_doc46(enc: etree._Element, id_doc: IdDoc46) -> None:
    """IdDoc para tipo 46 (Exportaciones)."""
    el = etree.SubElement(enc, "IdDoc")
    etree.SubElement(el, "TipoeCF").text = str(id_doc.tipo_ecf)
    etree.SubElement(el, "eNCF").text = id_doc.encf
    etree.SubElement(el, "FechaVencimientoSecuencia").text = id_doc.fecha_vencimiento_secuencia
    _t(el, "IndicadorEnvioDiferido", id_doc.indicador_envio_diferido)
    etree.SubElement(el, "TipoIngresos").text = id_doc.tipo_ingresos
    etree.SubElement(el, "TipoPago").text = str(id_doc.tipo_pago)
    _t(el, "FechaLimitePago", id_doc.fecha_limite_pago)
    _t(el, "TerminoPago", id_doc.termino_pago)
    if id_doc.formas_pago:
        tfp = etree.SubElement(el, "TablaFormasPago")
        for fp in id_doc.formas_pago:
            fpe = etree.SubElement(tfp, "FormaDePago")
            etree.SubElement(fpe, "FormaPago").text = str(fp.forma_pago)
            etree.SubElement(fpe, "MontoPago").text = str(fp.monto_pago)
    _t(el, "TipoCuentaPago", id_doc.tipo_cuenta_pago)
    _t(el, "NumeroCuentaPago", id_doc.numero_cuenta_pago)
    _t(el, "BancoPago", id_doc.banco_pago)
    _t(el, "FechaDesde", id_doc.fecha_desde)
    _t(el, "FechaHasta", id_doc.fecha_hasta)
    _t(el, "TotalPaginas", id_doc.total_paginas)


def _build_comprador46(enc: etree._Element, comprador: Comprador46) -> None:
    """Comprador para tipo 46 (Exportaciones)."""
    el = etree.SubElement(enc, "Comprador")
    _t(el, "RNCComprador", comprador.rnc_comprador)
    _t(el, "IdentificadorExtranjero", comprador.identificador_extranjero)
    etree.SubElement(el, "RazonSocialComprador").text = comprador.razon_social_comprador
    _t(el, "ContactoComprador", comprador.contacto_comprador)
    _t(el, "CorreoComprador", comprador.correo_comprador)
    _t(el, "DireccionComprador", comprador.direccion_comprador)
    _t(el, "MunicipioComprador", comprador.municipio_comprador)
    _t(el, "ProvinciaComprador", comprador.provincia_comprador)
    _t(el, "PaisComprador", comprador.pais_comprador)
    _t(el, "FechaEntrega", comprador.fecha_entrega)
    _t(el, "ContactoEntrega", comprador.contacto_entrega)
    _t(el, "DireccionEntrega", comprador.direccion_entrega)
    _t(el, "TelefonoAdicional", comprador.telefono_adicional)
    _t(el, "FechaOrdenCompra", comprador.fecha_orden_compra)
    _t(el, "NumeroOrdenCompra", comprador.numero_orden_compra)
    _t(el, "CodigoInternoComprador", comprador.codigo_interno_comprador)
    _t(el, "ResponsablePago", comprador.responsable_pago)
    _t(el, "InformacionAdicionalComprador", comprador.informacion_adicional_comprador)


def _build_informaciones_adicionales46(
    enc: etree._Element, info: InformacionesAdicionales,
) -> None:
    """InformacionesAdicionales para tipo 46 (Exportaciones)."""
    if info is None:
        return
    el = etree.SubElement(enc, "InformacionesAdicionales")
    _t(el, "FechaEmbarque", info.fecha_embarque)
    _t(el, "NumeroEmbarque", info.numero_embarque)
    _t(el, "NumeroContenedor", info.numero_contenedor)
    _t(el, "NumeroReferencia", info.numero_referencia)
    _t(el, "NombrePuertoEmbarque", info.nombre_puerto_embarque)
    _t(el, "CondicionesEntrega", info.condiciones_entrega)
    _t(el, "TotalFob", info.total_fob)
    _t(el, "Seguro", info.seguro)
    _t(el, "Flete", info.flete)
    _t(el, "OtrosGastos", info.otros_gastos)
    _t(el, "TotalCif", info.total_cif)
    _t(el, "RegimenAduanero", info.regimen_aduanero)
    _t(el, "NombrePuertoSalida", info.nombre_puerto_salida)
    _t(el, "NombrePuertoDesembarque", info.nombre_puerto_desembarque)
    _t(el, "PesoBruto", info.peso_bruto)
    _t(el, "PesoNeto", info.peso_neto)
    _t(el, "UnidadPesoBruto", info.unidad_peso_bruto)
    _t(el, "UnidadPesoNeto", info.unidad_peso_neto)
    _t(el, "CantidadBulto", info.cantidad_bulto)
    _t(el, "UnidadBulto", info.unidad_bulto)
    _t(el, "VolumenBulto", info.volumen_bulto)
    _t(el, "UnidadVolumen", info.unidad_volumen)


def _build_transporte46(enc: etree._Element, transporte: Transporte46) -> None:
    """Transporte para tipo 46 (Exportaciones)."""
    if transporte is None:
        return
    el = etree.SubElement(enc, "Transporte")
    via = transporte.via_transporte
    if via is not None:
        if isinstance(via, int) and 1 <= via <= 3:
            via = f"{via:02d}"
        etree.SubElement(el, "ViaTransporte").text = str(via)
    _t(el, "PaisOrigen", transporte.pais_origen)
    _t(el, "DireccionDestino", transporte.direccion_destino)
    _t(el, "PaisDestino", transporte.pais_destino)
    _t(el, "RNCIdentificacionCompaniaTransportista",
       transporte.rnc_identificacion_compania_transportista)
    _t(el, "NombreCompaniaTransportista", transporte.nombre_compania_transportista)
    _t(el, "NumeroViaje", transporte.numero_viaje)
    _t(el, "Conductor", transporte.conductor)
    _t(el, "DocumentoTransporte", transporte.documento_transporte)
    _t(el, "Ficha", transporte.ficha)
    _t(el, "Placa", transporte.placa)
    _t(el, "RutaTransporte", transporte.ruta_transporte)
    _t(el, "ZonaTransporte", transporte.zona_transporte)
    _t(el, "NumeroAlbaran", transporte.numero_albaran)


def _build_totales46(enc: etree._Element, t: Totales) -> None:
    """Totales para tipo 46 — con MontoGravadoI3/ITBIS3 (sin ITBIS1/2)."""
    el = etree.SubElement(enc, "Totales")
    _t(el, "MontoGravadoTotal", t.monto_gravado_total)
    _t(el, "MontoGravadoI3", t.monto_gravado_i3)
    _t(el, "ITBIS3", t.itbis3)
    _t(el, "TotalITBIS", t.total_itbis)
    _t(el, "TotalITBIS3", t.total_itbis3)
    etree.SubElement(el, "MontoTotal").text = t.monto_total
    _t(el, "MontoNoFacturable", t.monto_no_facturable)
    _t(el, "MontoPeriodo", t.monto_periodo)
    _t(el, "SaldoAnterior", t.saldo_anterior)
    _t(el, "MontoAvancePago", t.monto_avance_pago)
    _t(el, "ValorPagar", t.valor_pagar)


def _build_otra_moneda46(enc: etree._Element, om: OtraMoneda) -> None:
    """OtraMoneda para tipo 46 — solo los campos del XSD 46."""
    if om is None:
        return
    el = etree.SubElement(enc, "OtraMoneda")
    _t(el, "TipoMoneda", om.tipo_moneda)
    _t(el, "TipoCambio", om.tipo_cambio)
    _t(el, "MontoGravadoTotalOtraMoneda", om.monto_gravado_total_otra_moneda)
    _t(el, "MontoGravado3OtraMoneda", om.monto_gravado3_otra_moneda)
    _t(el, "TotalITBISOtraMoneda", om.total_itbis_otra_moneda)
    _t(el, "TotalITBIS3OtraMoneda", om.total_itbis3_otra_moneda)
    _t(el, "MontoTotalOtraMoneda", om.monto_total_otra_moneda)


def _build_items46(root: etree._Element, items: list[Item46]) -> None:
    """DetallesItems para tipo 46 — SIN Retencion, CON Mineria."""
    if not items:
        return
    det = etree.SubElement(root, "DetallesItems")
    for item in items:
        el = etree.SubElement(det, "Item")
        etree.SubElement(el, "NumeroLinea").text = str(item.numero_linea)
        if item.codigos_item:
            tci = etree.SubElement(el, "TablaCodigosItem")
            for codigo in item.codigos_item:
                ce = etree.SubElement(tci, "CodigosItem")
                etree.SubElement(ce, "TipoCodigo").text = str(codigo.tipo_codigo)
                etree.SubElement(ce, "CodigoItem").text = str(codigo.codigo_item)
        etree.SubElement(el, "IndicadorFacturacion").text = str(item.indicador_facturacion)
        etree.SubElement(el, "NombreItem").text = item.nombre_item
        etree.SubElement(el, "IndicadorBienoServicio").text = str(item.indicador_bien_o_servicio)
        _t(el, "DescripcionItem", item.descripcion_item)
        etree.SubElement(el, "CantidadItem").text = item.cantidad_item
        _t(el, "UnidadMedida", item.unidad_medida)
        _t(el, "FechaElaboracion", item.fecha_elaboracion)
        _t(el, "FechaVencimientoItem", item.fecha_vencimiento_item)
        if item.mineria is not None:
            mn = etree.SubElement(el, "Mineria")
            _t(mn, "PesoNetoKilogramo", item.mineria.peso_neto_kilogramo)
            _t(mn, "PesoNetoMineria", item.mineria.peso_neto_mineria)
            _t(mn, "TipoAfiliacion", item.mineria.tipo_afiliacion)
            _t(mn, "Liquidacion", item.mineria.liquidacion)
        etree.SubElement(el, "PrecioUnitarioItem").text = item.precio_unitario_item
        _t(el, "DescuentoMonto", item.descuento_monto)
        if item.sub_descuentos:
            tsd = etree.SubElement(el, "TablaSubDescuento")
            for sd in item.sub_descuentos:
                sde = etree.SubElement(tsd, "SubDescuento")
                etree.SubElement(sde, "TipoSubDescuento").text = sd.tipo_sub_descuento
                _t(sde, "SubDescuentoPorcentaje", sd.sub_descuento_porcentaje)
                _t(sde, "MontoSubDescuento", sd.monto_sub_descuento)
        _t(el, "RecargoMonto", item.recargo_monto)
        if item.sub_recargos:
            tsr = etree.SubElement(el, "TablaSubRecargo")
            for sr in item.sub_recargos:
                sre = etree.SubElement(tsr, "SubRecargo")
                etree.SubElement(sre, "TipoSubRecargo").text = sr.tipo_sub_recargo
                _t(sre, "SubRecargoPorcentaje", sr.sub_recargo_porcentaje)
                _t(sre, "MontoSubRecargo", sr.monto_sub_recargo)
        om = item.otra_moneda_detalle
        if om is not None:
            omd = etree.SubElement(el, "OtraMonedaDetalle")
            _t(omd, "PrecioOtraMoneda", om.precio_otra_moneda)
            _t(omd, "DescuentoOtraMoneda", om.descuento_otra_moneda)
            _t(omd, "RecargoOtraMoneda", om.recargo_otra_moneda)
            _t(omd, "MontoItemOtraMoneda", om.monto_item_otra_moneda)
        etree.SubElement(el, "MontoItem").text = item.monto_item


def _build_subtotales46(root: etree._Element, subtotales: list[Subtotal]) -> None:
    """Subtotales para tipo 46 — con gravado/ITBIS3 (sin ITBIS1/2)."""
    if not subtotales:
        return
    st = etree.SubElement(root, "Subtotales")
    for sub in subtotales:
        el = etree.SubElement(st, "Subtotal")
        _t(el, "NumeroSubTotal", sub.numero_subtotal)
        _t(el, "DescripcionSubtotal", sub.descripcion_subtotal)
        _t(el, "Orden", sub.orden)
        _t(el, "SubTotalMontoGravadoTotal", sub.sub_total_monto_gravado_total)
        _t(el, "SubTotalMontoGravadoI3", sub.sub_total_monto_gravado_i3)
        _t(el, "SubTotaITBIS", sub.sub_tota_itbis)
        _t(el, "SubTotaITBIS3", sub.sub_tota_itbis3)
        _t(el, "MontoSubTotal", sub.monto_sub_total)
        _t(el, "Lineas", sub.lineas)


def _build_descuentos_o_recargos46(
    root: etree._Element, descuentos: list[DescuentoORecargo],
) -> None:
    """DescuentosORecargos para tipo 46 — SIN IndicadorNorma1007."""
    if not descuentos:
        return
    dr = etree.SubElement(root, "DescuentosORecargos")
    for d in descuentos:
        el = etree.SubElement(dr, "DescuentoORecargo")
        etree.SubElement(el, "NumeroLinea").text = str(d.numero_linea)
        etree.SubElement(el, "TipoAjuste").text = str(d.tipo_ajuste)
        _t(el, "DescripcionDescuentooRecargo", d.descripcion_descuentoo_recargo)
        _t(el, "TipoValor", d.tipo_valor)
        _t(el, "ValorDescuentooRecargo", d.valor_descuentoo_recargo)
        _t(el, "MontoDescuentooRecargo", d.monto_descuentoo_recargo)
        _t(el, "MontoDescuentooRecargoOtraMoneda", d.monto_descuentoo_recargo_otra_moneda)
        _t(el, "IndicadorFacturacionDescuentooRecargo", d.indicador_facturacion_descuentoo_recargo)


def _build_paginacion46(root: etree._Element, paginas: list[Pagina]) -> None:
    """Paginacion para tipo 46 — con gravado/ITBIS3 (sin ITBIS1/2)."""
    if not paginas:
        return
    pg = etree.SubElement(root, "Paginacion")
    for p in paginas:
        el = etree.SubElement(pg, "Pagina")
        _t(el, "PaginaNo", p.pagina_no)
        _t(el, "NoLineaDesde", p.no_linea_desde)
        _t(el, "NoLineaHasta", p.no_linea_hasta)
        _t(el, "SubtotalMontoGravadoPagina", p.subtotal_monto_gravado_pagina)
        _t(el, "SubtotalMontoGravado3Pagina", p.subtotal_monto_gravado3_pagina)
        _t(el, "SubtotalItbisPagina", p.subtotal_itbis_pagina)
        _t(el, "SubtotalItbis3Pagina", p.subtotal_itbis3_pagina)
        _t(el, "MontoSubtotalPagina", p.monto_subtotal_pagina)
        _t(el, "SubtotalMontoNoFacturablePagina", p.subtotal_monto_no_facturable_pagina)


def build_ecf46(doc: ECF46) -> etree._Element:
    """Construye el XML del e-CF 46 (Exportaciones)."""
    _require_46(doc)

    root = etree.Element("ECF")
    encabezado = etree.SubElement(root, "Encabezado")
    etree.SubElement(encabezado, "Version").text = "1.0"
    _build_id_doc46(encabezado, doc.id_doc)
    _build_emisor41(encabezado, doc.emisor)
    _build_comprador46(encabezado, doc.comprador)
    _build_informaciones_adicionales46(encabezado, doc.informaciones_adicionales)
    _build_transporte46(encabezado, doc.transporte)
    _build_totales46(encabezado, doc.totales)
    _build_otra_moneda46(encabezado, doc.otra_moneda)

    _build_items46(root, doc.items)
    _build_subtotales46(root, doc.subtotales)
    _build_descuentos_o_recargos46(root, doc.descuentos_o_recargos)
    _build_paginacion46(root, doc.paginas)
    _build_informacion_referencia41(root, doc.informacion_referencia)

    etree.SubElement(root, "FechaHoraFirma").text = doc.fecha_hora_firma
    return root


# ---------------------------------------------------------------------------
# Builders para e-CF tipo 47 (Pagos al Exterior)
#
# Orden de secciones según XSD e-CF 47 v.1.0.xsd.
# Diferencias clave: Comprador opcional (solo IdentificadorExtranjero +
# RazonSocialComprador), Transporte con solo PaisDestino, Totales con
# MontoExento + TotalISRRetencion, Ítems exentos con Retencion de ISR
# obligatoria, Subtotales/Paginación solo con exento.
# ---------------------------------------------------------------------------


def _require_47(doc: ECF47) -> None:
    """Requisitos mínimos específicos del 47."""
    if not doc.id_doc.encf:
        raise ECFMissingFieldError("Encabezado.IdDoc.eNCF es requerido para e-CF 47")
    if not doc.id_doc.fecha_vencimiento_secuencia:
        raise ECFMissingFieldError(
            "Encabezado.IdDoc.FechaVencimientoSecuencia es requerido para e-CF 47"
        )
    if not doc.emisor.fecha_emision:
        raise ECFMissingFieldError("Encabezado.Emisor.FechaEmision es requerida para e-CF 47")
    for item in doc.items:
        if item.indicador_facturacion != 4:
            raise ECFValidationError(
                "Item " + str(item.numero_linea) +
                ": el IndicadorFacturacion de un e-CF 47 debe ser 4 (Exento) "
                "— nota DGII para tipos 43/44/47"
            )
        if item.retencion is None:
            raise ECFValidationError(
                f"Item {item.numero_linea}: Retencion es obligatoria en e-CF 47"
            )
        if item.retencion.indicador_agente_retencion_o_percepcion is None:
            raise ECFValidationError(
                f"Item {item.numero_linea}: "
                "IndicadorAgenteRetencionoPercepcion es requerido en Retencion"
            )
        if item.retencion.monto_isr_retenido is None:
            raise ECFValidationError(
                f"Item {item.numero_linea}: MontoISRRetenido es requerido en Retencion"
            )


def _build_id_doc47(enc: etree._Element, id_doc: IdDoc47) -> None:
    """IdDoc para tipo 47 (Pagos al Exterior)."""
    el = etree.SubElement(enc, "IdDoc")
    etree.SubElement(el, "TipoeCF").text = str(id_doc.tipo_ecf)
    etree.SubElement(el, "eNCF").text = id_doc.encf
    etree.SubElement(el, "FechaVencimientoSecuencia").text = id_doc.fecha_vencimiento_secuencia
    _t(el, "TipoPago", id_doc.tipo_pago)
    _t(el, "FechaLimitePago", id_doc.fecha_limite_pago)
    _t(el, "TerminoPago", id_doc.termino_pago)
    if id_doc.formas_pago:
        tfp = etree.SubElement(el, "TablaFormasPago")
        for fp in id_doc.formas_pago:
            fpe = etree.SubElement(tfp, "FormaDePago")
            etree.SubElement(fpe, "FormaPago").text = str(fp.forma_pago)
            etree.SubElement(fpe, "MontoPago").text = str(fp.monto_pago)
    _t(el, "TipoCuentaPago", id_doc.tipo_cuenta_pago)
    _t(el, "NumeroCuentaPago", id_doc.numero_cuenta_pago)
    _t(el, "BancoPago", id_doc.banco_pago)
    _t(el, "FechaDesde", id_doc.fecha_desde)
    _t(el, "FechaHasta", id_doc.fecha_hasta)
    _t(el, "TotalPaginas", id_doc.total_paginas)


def _build_comprador47(enc: etree._Element, comprador: Comprador47) -> None:
    """Comprador para tipo 47 (opcional)."""
    if comprador is None:
        return
    el = etree.SubElement(enc, "Comprador")
    _t(el, "IdentificadorExtranjero", comprador.identificador_extranjero)
    _t(el, "RazonSocialComprador", comprador.razon_social_comprador)


def _build_transporte47(enc: etree._Element, transporte: Transporte47) -> None:
    """Transporte para tipo 47 — solo PaisDestino."""
    if transporte is None:
        return
    el = etree.SubElement(enc, "Transporte")
    _t(el, "PaisDestino", transporte.pais_destino)


def _build_totales47(enc: etree._Element, t: Totales) -> None:
    """Totales para tipo 47 — exento + TotalISRRetencion."""
    el = etree.SubElement(enc, "Totales")
    _t(el, "MontoExento", t.monto_exento)
    etree.SubElement(el, "MontoTotal").text = t.monto_total
    _t(el, "MontoPeriodo", t.monto_periodo)
    _t(el, "SaldoAnterior", t.saldo_anterior)
    _t(el, "MontoAvancePago", t.monto_avance_pago)
    _t(el, "ValorPagar", t.valor_pagar)
    _t(el, "TotalISRRetencion", t.total_isr_retencion)


def _build_otra_moneda47(enc: etree._Element, om: OtraMoneda) -> None:
    """OtraMoneda para tipo 47 — exento + total."""
    if om is None:
        return
    el = etree.SubElement(enc, "OtraMoneda")
    _t(el, "TipoMoneda", om.tipo_moneda)
    _t(el, "TipoCambio", om.tipo_cambio)
    _t(el, "MontoExentoOtraMoneda", om.monto_exento_otra_moneda)
    _t(el, "MontoTotalOtraMoneda", om.monto_total_otra_moneda)


def _build_items47(root: etree._Element, items: list[Item47]) -> None:
    """DetallesItems para tipo 47 — CON Retencion de ISR obligatoria."""
    if not items:
        return
    det = etree.SubElement(root, "DetallesItems")
    for item in items:
        el = etree.SubElement(det, "Item")
        etree.SubElement(el, "NumeroLinea").text = str(item.numero_linea)
        if item.codigos_item:
            tci = etree.SubElement(el, "TablaCodigosItem")
            for codigo in item.codigos_item:
                ce = etree.SubElement(tci, "CodigosItem")
                etree.SubElement(ce, "TipoCodigo").text = str(codigo.tipo_codigo)
                etree.SubElement(ce, "CodigoItem").text = str(codigo.codigo_item)
        etree.SubElement(el, "IndicadorFacturacion").text = str(item.indicador_facturacion)
        ret = item.retencion
        if ret is not None:
            re = etree.SubElement(el, "Retencion")
            etree.SubElement(re, "IndicadorAgenteRetencionoPercepcion").text = (
                str(ret.indicador_agente_retencion_o_percepcion)
            )
            etree.SubElement(re, "MontoISRRetenido").text = str(ret.monto_isr_retenido)
        etree.SubElement(el, "NombreItem").text = item.nombre_item
        etree.SubElement(el, "IndicadorBienoServicio").text = str(item.indicador_bien_o_servicio)
        _t(el, "DescripcionItem", item.descripcion_item)
        etree.SubElement(el, "CantidadItem").text = item.cantidad_item
        _t(el, "UnidadMedida", item.unidad_medida)
        etree.SubElement(el, "PrecioUnitarioItem").text = item.precio_unitario_item
        om = item.otra_moneda_detalle
        if om is not None:
            omd = etree.SubElement(el, "OtraMonedaDetalle")
            _t(omd, "PrecioOtraMoneda", om.precio_otra_moneda)
            _t(omd, "DescuentoOtraMoneda", om.descuento_otra_moneda)
            _t(omd, "RecargoOtraMoneda", om.recargo_otra_moneda)
            _t(omd, "MontoItemOtraMoneda", om.monto_item_otra_moneda)
        etree.SubElement(el, "MontoItem").text = item.monto_item


def _build_subtotales47(root: etree._Element, subtotales: list[Subtotal]) -> None:
    """Subtotales para tipo 47 — solo exento + total."""
    if not subtotales:
        return
    st = etree.SubElement(root, "Subtotales")
    for sub in subtotales:
        el = etree.SubElement(st, "Subtotal")
        _t(el, "NumeroSubTotal", sub.numero_subtotal)
        _t(el, "DescripcionSubtotal", sub.descripcion_subtotal)
        _t(el, "Orden", sub.orden)
        _t(el, "SubTotalExento", sub.sub_total_exento)
        _t(el, "MontoSubTotal", sub.monto_sub_total)
        _t(el, "Lineas", sub.lineas)


def _build_paginacion47(root: etree._Element, paginas: list[Pagina]) -> None:
    """Paginacion para tipo 47 — solo exento + total."""
    if not paginas:
        return
    pg = etree.SubElement(root, "Paginacion")
    for p in paginas:
        el = etree.SubElement(pg, "Pagina")
        _t(el, "PaginaNo", p.pagina_no)
        _t(el, "NoLineaDesde", p.no_linea_desde)
        _t(el, "NoLineaHasta", p.no_linea_hasta)
        _t(el, "SubtotalExentoPagina", p.subtotal_exento_pagina)
        _t(el, "MontoSubtotalPagina", p.monto_subtotal_pagina)


def build_ecf47(doc: ECF47) -> etree._Element:
    """Construye el XML del e-CF 47 (Pagos al Exterior)."""
    _require_47(doc)

    root = etree.Element("ECF")
    encabezado = etree.SubElement(root, "Encabezado")
    etree.SubElement(encabezado, "Version").text = "1.0"
    _build_id_doc47(encabezado, doc.id_doc)
    _build_emisor41(encabezado, doc.emisor)
    _build_comprador47(encabezado, doc.comprador)
    _build_transporte47(encabezado, doc.transporte)
    _build_totales47(encabezado, doc.totales)
    _build_otra_moneda47(encabezado, doc.otra_moneda)

    _build_items47(root, doc.items)
    _build_subtotales47(root, doc.subtotales)
    _build_paginacion47(root, doc.paginas)
    _build_informacion_referencia41(root, doc.informacion_referencia)

    etree.SubElement(root, "FechaHoraFirma").text = doc.fecha_hora_firma
    return root
