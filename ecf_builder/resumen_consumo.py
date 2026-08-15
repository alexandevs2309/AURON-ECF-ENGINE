"""
Resumen de Facturas de Consumo Electrónico (RFCE).

Formato DGII "RFCE 32 v.1.0": las facturas de consumo electrónicas (tipo 32)
con monto total < RD$250,000.00 no se envían como e-CF 32 completo, sino como
un RESUMEN (RFCE) con los campos esenciales del documento.

Estructura del XML (ortografía exacta de DGII; fuente: XSD "RFCE 32 v.1.0"):

  <RFCE>
    <Encabezado>
      <Version>1.0</Version>
      <IdDoc>
        <TipoeCF>32</TipoeCF>
        <eNCF>E320000000001</eNCF>
        <TipoIngresos>01</TipoIngresos>
        <TipoPago>1</TipoPago>
        <TablaFormasPago>            (opcional)
          <FormaDePago>
            <FormaPago>1</FormaPago>
            <MontoPago>1000.00</MontoPago>
          </FormaDePago>
        </TablaFormasPago>
      </IdDoc>
      <Emisor>
        <RNCEmisor>...</RNCEmisor>
        <RazonSocialEmisor>...</RazonSocialEmisor>
        <FechaEmision>dd-MM-AAAA</FechaEmision>
      </Emisor>
      <Comprador>                    (opcional, hijos opcionales)
        <RNCComprador>...</RNCComprador>
        <IdentificadorExtranjero>...</IdentificadorExtranjero>
        <RazonSocialComprador>...</RazonSocialComprador>
      </Comprador>
      <Totales>
        <MontoGravadoTotal>...</MontoGravadoTotal>
        <MontoGravadoI1>...</MontoGravadoI1>   (opcionales)
        ...
        <MontoExento>...</MontoExento>
        <TotalITBIS>...</TotalITBIS>
        <TotalITBIS1>...</TotalITBIS1>         (opcionales)
        ...
        <MontoImpuestoAdicional>...</MontoImpuestoAdicional>
        <ImpuestosAdicionales>...</ImpuestosAdicionales>  (opcional)
        <MontoTotal>...</MontoTotal>           (obligatorio)
        <MontoNoFacturable>...</MontoNoFacturable>        (opcional, admite negativo)
        <MontoPeriodo>...</MontoPeriodo>                  (opcional, admite negativo)
      </Totales>
      <CodigoSeguridadeCF>XXXXXX</CodigoSeguridadeCF>
    </Encabezado>
  </RFCE>

El CodigoSeguridadeCF corresponde a los primeros seis (6) caracteres del
SignatureValue (base64) de la firma digital del e-CF 32 original
(ver `codigo_seguridad_cf`).

Este XML se firma con `ecf_signing.sign_ecf(..., inject_fecha_hora_firma=False)`
(no lleva FechaHoraFirma en el detalle).
"""
from __future__ import annotations
from dataclasses import dataclass, field

from lxml import etree

from .exceptions import ECFMissingFieldError
from .fiscal import fmt, to_decimal
from .validator import validate_rfce

# Nombre del elemento raíz — confirmado por el XSD "RFCE 32 v.1.0".
RFCE_ROOT_ELEMENT = "RFCE"

VERSION = "1.0"

# Tipos de ingreso válidos (01-06) y de pago (1: Contado, 2: Crédito, 3: Gratuito).
TIPOS_INGRESOS = {"01", "02", "03", "04", "05", "06"}
TIPOS_PAGO = {"1", "2", "3"}
FORMAS_PAGO = {str(i) for i in range(1, 9)}


@dataclass
class FormaPagoRFCE:
    """Forma de pago del RFCE (FormaDePago)."""
    forma_pago: str
    monto_pago: str | float


@dataclass
class ImpuestoAdicionalRFCE:
    """Impuesto adicional del RFCE (ImpuestoAdicional)."""
    tipo_impuesto: str
    monto_selectivo_especifico: str | float | None = None
    monto_selectivo_advalorem: str | float | None = None
    otros_impuestos: str | float | None = None


@dataclass
class CompradorRFCE:
    """Comprador del RFCE (todos los campos opcionales)."""
    rnc: str | None = None
    identificador_extranjero: str | None = None
    razon_social: str | None = None


@dataclass
class ResumenFacturaConsumo:
    """Datos para construir un Resumen de Factura de Consumo (RFCE 32).

    Solo `encf`, `rnc_emisor`, `razon_social_emisor`, `fecha_emision`,
    `monto_total` y `codigo_seguridad` son obligatorios. El resto son
    opcionales según el XSD.
    """
    encf: str
    rnc_emisor: str
    razon_social_emisor: str
    fecha_emision: str
    monto_total: str | float
    codigo_seguridad: str
    tipo_ingresos: str = "01"
    tipo_pago: str = "1"
    formas_pago: list[FormaPagoRFCE] = field(default_factory=list)
    comprador: CompradorRFCE | None = None
    monto_gravado_total: str | float | None = None
    monto_gravado_i1: str | float | None = None
    monto_gravado_i2: str | float | None = None
    monto_gravado_i3: str | float | None = None
    monto_exento: str | float | None = None
    total_itbis: str | float | None = None
    total_itbis1: str | float | None = None
    total_itbis2: str | float | None = None
    total_itbis3: str | float | None = None
    monto_impuesto_adicional: str | float | None = None
    impuestos_adicionales: list[ImpuestoAdicionalRFCE] = field(default_factory=list)
    monto_no_facturable: str | float | None = None
    monto_periodo: str | float | None = None


def _validate(resumen: ResumenFacturaConsumo) -> None:
    resumen.rnc_emisor = str(resumen.rnc_emisor).strip()
    resumen.razon_social_emisor = str(resumen.razon_social_emisor).strip()
    resumen.encf = str(resumen.encf).strip()
    resumen.fecha_emision = str(resumen.fecha_emision).strip()
    resumen.codigo_seguridad = str(resumen.codigo_seguridad).strip()
    resumen.tipo_ingresos = str(resumen.tipo_ingresos).strip()
    resumen.tipo_pago = str(resumen.tipo_pago).strip()

    if len(resumen.encf) != 13:
        raise ECFMissingFieldError(
            f"e-NCF inválido: {resumen.encf!r}. Debe tener 13 caracteres."
        )
    if not resumen.rnc_emisor:
        raise ECFMissingFieldError("RNCEmisor es obligatorio.")
    if not resumen.razon_social_emisor:
        raise ECFMissingFieldError("RazonSocialEmisor es obligatorio.")
    if not resumen.fecha_emision:
        raise ECFMissingFieldError("FechaEmision es obligatoria.")
    if resumen.tipo_ingresos not in TIPOS_INGRESOS:
        raise ECFMissingFieldError(
            f"TipoIngresos inválido: {resumen.tipo_ingresos!r}. Válidos: "
            f"{sorted(TIPOS_INGRESOS)}."
        )
    if resumen.tipo_pago not in TIPOS_PAGO:
        raise ECFMissingFieldError(
            f"TipoPago inválido: {resumen.tipo_pago!r}. Válidos: 1 (Contado), "
            "2 (Crédito), 3 (Gratuito)."
        )
    for fp in resumen.formas_pago:
        if str(fp.forma_pago) not in FORMAS_PAGO:
            raise ECFMissingFieldError(
                f"FormaPago inválido: {fp.forma_pago!r}. Válidos: 1-8."
            )
    if len(resumen.codigo_seguridad) != 6:
        raise ECFMissingFieldError(
            f"CodigoSeguridadeCF inválido: {resumen.codigo_seguridad!r}. "
            "Debe tener exactamente 6 caracteres (primeros 6 del SignatureValue)."
        )


def _fmt(value) -> str:
    """Formatea un monto a 2 decimales (acepta str/Decimal/float)."""
    decimal = to_decimal(value)
    if decimal is None:
        decimal = 0
    return fmt(decimal)


def build_rfce_xml(resumen: ResumenFacturaConsumo) -> etree._Element:
    """Construye el árbol lxml del Resumen de Factura de Consumo.

    Raises:
        ECFMissingFieldError: Si el resumen no pasa la validación.
    """
    _validate(resumen)

    root = etree.Element(RFCE_ROOT_ELEMENT)
    enc = etree.SubElement(root, "Encabezado")
    etree.SubElement(enc, "Version").text = VERSION

    iddoc = etree.SubElement(enc, "IdDoc")
    etree.SubElement(iddoc, "TipoeCF").text = "32"
    etree.SubElement(iddoc, "eNCF").text = resumen.encf
    etree.SubElement(iddoc, "TipoIngresos").text = resumen.tipo_ingresos
    etree.SubElement(iddoc, "TipoPago").text = resumen.tipo_pago
    if resumen.formas_pago:
        tabla = etree.SubElement(iddoc, "TablaFormasPago")
        for fp in resumen.formas_pago:
            fdp = etree.SubElement(tabla, "FormaDePago")
            etree.SubElement(fdp, "FormaPago").text = str(fp.forma_pago)
            etree.SubElement(fdp, "MontoPago").text = _fmt(fp.monto_pago)

    emisor = etree.SubElement(enc, "Emisor")
    etree.SubElement(emisor, "RNCEmisor").text = resumen.rnc_emisor
    etree.SubElement(emisor, "RazonSocialEmisor").text = resumen.razon_social_emisor
    etree.SubElement(emisor, "FechaEmision").text = resumen.fecha_emision

    comp = etree.SubElement(enc, "Comprador")
    if resumen.comprador is not None:
        if resumen.comprador.rnc:
            etree.SubElement(comp, "RNCComprador").text = resumen.comprador.rnc
        if resumen.comprador.identificador_extranjero:
            etree.SubElement(comp, "IdentificadorExtranjero").text = (
                resumen.comprador.identificador_extranjero
            )
        if resumen.comprador.razon_social:
            etree.SubElement(comp, "RazonSocialComprador").text = (
                resumen.comprador.razon_social
            )

    totales = etree.SubElement(enc, "Totales")
    _add_optional(totales, "MontoGravadoTotal", resumen.monto_gravado_total)
    _add_optional(totales, "MontoGravadoI1", resumen.monto_gravado_i1)
    _add_optional(totales, "MontoGravadoI2", resumen.monto_gravado_i2)
    _add_optional(totales, "MontoGravadoI3", resumen.monto_gravado_i3)
    _add_optional(totales, "MontoExento", resumen.monto_exento)
    _add_optional(totales, "TotalITBIS", resumen.total_itbis)
    _add_optional(totales, "TotalITBIS1", resumen.total_itbis1)
    _add_optional(totales, "TotalITBIS2", resumen.total_itbis2)
    _add_optional(totales, "TotalITBIS3", resumen.total_itbis3)
    _add_optional(totales, "MontoImpuestoAdicional", resumen.monto_impuesto_adicional)
    if resumen.impuestos_adicionales:
        imp_adic = etree.SubElement(totales, "ImpuestosAdicionales")
        for imp in resumen.impuestos_adicionales:
            ia = etree.SubElement(imp_adic, "ImpuestoAdicional")
            etree.SubElement(ia, "TipoImpuesto").text = str(imp.tipo_impuesto)
            _add_optional(ia, "MontoImpuestoSelectivoConsumoEspecifico",
                          imp.monto_selectivo_especifico)
            _add_optional(ia, "MontoImpuestoSelectivoConsumoAdvalorem",
                          imp.monto_selectivo_advalorem)
            _add_optional(ia, "OtrosImpuestosAdicionales", imp.otros_impuestos)
    etree.SubElement(totales, "MontoTotal").text = _fmt(resumen.monto_total)
    _add_optional(totales, "MontoNoFacturable", resumen.monto_no_facturable)
    _add_optional(totales, "MontoPeriodo", resumen.monto_periodo)

    etree.SubElement(enc, "CodigoSeguridadeCF").text = resumen.codigo_seguridad

    return root


def _add_optional(parent: etree._Element, tag: str, value) -> None:
    if value is not None and str(value).strip() != "":
        etree.SubElement(parent, tag).text = _fmt(value)


def _child(el: etree._Element, local_name: str) -> etree._Element | None:
    """Primer hijo cuyo nombre local coincide (agnóstico a namespaces)."""
    for child in el:
        if child.tag.rsplit("}", 1)[-1] == local_name:
            return child
    return None


def _text(el: etree._Element, local_name: str) -> str:
    child = _child(el, local_name)
    if child is None or child.text is None:
        return ""
    return child.text.strip()


def resumen_de_ecf32(ecf_xml: bytes | str) -> ResumenFacturaConsumo:
    """Construye un ResumenFacturaConsumo a partir del XML de un e-CF tipo 32.

    Extrae del e-CF 32 (firmado o no) los campos que requiere el RFCE.
    `codigo_seguridad` se deja vacío: se llena con
    `codigo_seguridad_cf(xml_firmado)` antes de construir el XML del resumen.

    Raises:
        ECFMissingFieldError: Si el XML no es un e-CF 32 o faltan datos clave.
    """
    if isinstance(ecf_xml, str):
        ecf_xml = ecf_xml.encode("utf-8")
    try:
        root = etree.fromstring(ecf_xml)
    except etree.XMLSyntaxError as exc:
        raise ECFMissingFieldError(f"XML de e-CF inválido al generar RFCE: {exc}") from exc

    encabezado = _child(root, "Encabezado")
    if encabezado is None:
        raise ECFMissingFieldError("El XML no contiene <Encabezado>: no parece un e-CF.")
    iddoc = _child(encabezado, "IdDoc")
    emisor = _child(encabezado, "Emisor")
    totales = _child(encabezado, "Totales")

    if iddoc is None or emisor is None or totales is None:
        raise ECFMissingFieldError(
            "El XML no contiene IdDoc/Emisor/Totales: no parece un e-CF 32."
        )
    if _text(iddoc, "TipoeCF") and _text(iddoc, "TipoeCF") != "32":
        raise ECFMissingFieldError(
            f"RFCE solo aplica a e-CF tipo 32; se encontró tipo "
            f"{_text(iddoc, 'TipoeCF')!r}."
        )

    encf = _text(iddoc, "eNCF")
    rnc_emisor = _text(emisor, "RNCEmisor")
    razon_social = _text(emisor, "RazonSocialEmisor")
    fecha_emision = _text(emisor, "FechaEmision")
    if not (encf and rnc_emisor and fecha_emision):
        raise ECFMissingFieldError(
            "Faltan datos del e-CF 32 para generar el RFCE (eNCF, RNCEmisor o FechaEmision)."
        )

    formas_pago: list[FormaPagoRFCE] = []
    tabla = _child(iddoc, "TablaFormasPago")
    if tabla is not None:
        for fdp in [c for c in tabla if c.tag.rsplit("}", 1)[-1] == "FormaDePago"]:
            formas_pago.append(
                FormaPagoRFCE(
                    forma_pago=_text(fdp, "FormaPago"),
                    monto_pago=_text(fdp, "MontoPago") or "0.00",
                )
            )

    comprador: CompradorRFCE | None = None
    comp = _child(encabezado, "Comprador")
    if comp is not None and any(_text(comp, n) for n in (
        "RNCComprador", "IdentificadorExtranjero", "RazonSocialComprador"
    )):
        comprador = CompradorRFCE(
            rnc=_text(comp, "RNCComprador") or None,
            identificador_extranjero=_text(comp, "IdentificadorExtranjero") or None,
            razon_social=_text(comp, "RazonSocialComprador") or None,
        )

    impuestos_adicionales: list[ImpuestoAdicionalRFCE] = []
    imp_adic = _child(totales, "ImpuestosAdicionales")
    if imp_adic is not None:
        for ia in [c for c in imp_adic if c.tag.rsplit("}", 1)[-1] == "ImpuestoAdicional"]:
            impuestos_adicionales.append(
                ImpuestoAdicionalRFCE(
                    tipo_impuesto=_text(ia, "TipoImpuesto"),
                    monto_selectivo_especifico=_text(
                        ia, "MontoImpuestoSelectivoConsumoEspecifico") or None,
                    monto_selectivo_advalorem=_text(
                        ia, "MontoImpuestoSelectivoConsumoAdvalorem") or None,
                    otros_impuestos=_text(ia, "OtrosImpuestosAdicionales") or None,
                )
            )

    def total(local_name: str) -> str | None:
        value = _text(totales, local_name)
        return value or None

    return ResumenFacturaConsumo(
        encf=encf,
        rnc_emisor=rnc_emisor,
        razon_social_emisor=razon_social or rnc_emisor,
        fecha_emision=fecha_emision,
        monto_total=total("MontoTotal") or "0.00",
        codigo_seguridad="",
        tipo_ingresos=_text(iddoc, "TipoIngresos") or "01",
        tipo_pago=_text(iddoc, "TipoPago") or "1",
        formas_pago=formas_pago,
        comprador=comprador,
        monto_gravado_total=total("MontoGravadoTotal"),
        monto_exento=total("MontoExento"),
        total_itbis=total("TotalITBIS"),
        monto_impuesto_adicional=total("MontoImpuestoAdicional"),
        impuestos_adicionales=impuestos_adicionales,
        monto_no_facturable=total("MontoNoFacturable"),
        monto_periodo=total("MontoPeriodo"),
    )


def rfce_to_xml(resumen: ResumenFacturaConsumo, *, skip_validation: bool = False) -> bytes:
    """Construye, valida y serializa el Resumen de Factura de Consumo. XML en bytes.

    Por defecto valida el XML contra el XSD oficial RFCE 32 v.1.0
    (usa `skip_validation=True` si quieres omitirlo).
    El resultado NO está firmado; firmar con
    `ecf_signing.sign_ecf(xml_bytes, p12, password, inject_fecha_hora_firma=False)`.
    """
    root = build_rfce_xml(resumen)
    if not skip_validation:
        validate_rfce(root)
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8")


def codigo_seguridad_cf(xml_bytes: bytes | str) -> str:
    """Código de Seguridad DGII: primeros 6 caracteres del SignatureValue.

    Per el instructivo oficial, el Código de Seguridad que debe ir en el RFCE
    (y en el QR de la representación impresa) corresponde a los primeros seis
    (6) caracteres del SignatureValue (base64) de la firma digital del e-CF.

    Raises:
        ECFMissingFieldError: Si el XML no está firmado (no hay SignatureValue).
    """
    if isinstance(xml_bytes, str):
        xml_bytes = xml_bytes.encode("utf-8")
    try:
        root = etree.fromstring(xml_bytes)
    except etree.XMLSyntaxError as exc:
        raise ECFMissingFieldError(f"XML inválido al extraer CodigoSeguridadeCF: {exc}") from exc

    for el in root.iter():
        if el.tag.rsplit("}", 1)[-1] == "SignatureValue" and el.text:
            value = "".join(el.text.split())
            if len(value) >= 6:
                return value[:6]
    raise ECFMissingFieldError(
        "No se encontró SignatureValue en el XML: el e-CF debe estar firmado "
        "para derivar el CodigoSeguridadeCF del RFCE."
    )


__all__ = [
    "ResumenFacturaConsumo",
    "FormaPagoRFCE",
    "ImpuestoAdicionalRFCE",
    "CompradorRFCE",
    "build_rfce_xml",
    "rfce_to_xml",
    "codigo_seguridad_cf",
    "resumen_de_ecf32",
    "RFCE_ROOT_ELEMENT",
]


__all__ = [
    "ResumenFacturaConsumo",
    "FormaPagoRFCE",
    "ImpuestoAdicionalRFCE",
    "CompradorRFCE",
    "build_rfce_xml",
    "rfce_to_xml",
    "codigo_seguridad_cf",
    "resumen_de_ecf32",
]
