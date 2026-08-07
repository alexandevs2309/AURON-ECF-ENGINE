"""
Construcción del árbol lxml a partir de los dataclasses de models.py.
No valida contra XSD aquí — eso lo hace validator.py.
"""
from lxml import etree
from .models import (
    ECF31, ECF32, ECF33, ECF34,
    IdDoc, IdDoc33, IdDoc34,
    Emisor, Comprador31, Comprador32, Totales, Item,
    InformacionReferencia, Subtotal, DescuentoORecargo,
)
from .exceptions import ECFMissingFieldError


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
