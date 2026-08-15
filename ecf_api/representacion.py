"""
Representación Impresa (RI) de un e-CF en PDF.

Genera el comprobante físico entregable al receptor, siguiendo los modelos
ilustrativos de la DGII ("Representación Impresa (Modelos ilustrativos).pdf"):
cabecera del emisor, datos del comprobante, detalle de bienes/servicios,
totales (gravado, exento, ITBIS, impuestos adicionales como la Propina Legal)
y referencia al documento original para Notas de Débito/Crédito.

La RI se deriva SIEMPRE del XML sin firmar del DocumentoECF (`xml_unsigned`),
de modo que el PDF es consistente con lo enviado a la DGII y funciona para
los tipos 31, 32, 33 y 34. No depende de la conexión a internet.
"""
from __future__ import annotations

import io
import logging
from urllib.parse import urlencode

from lxml import etree
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch, mm
from reportlab.platypus import (
    Image,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from ecf_builder.resumen_consumo import codigo_seguridad_cf
from ecf_data.models import DocumentoECF, EstadoDocumento

try:
    import qrcode
    from qrcode.constants import ERROR_CORRECT_M
except ImportError:  # pragma: no cover - dependencia opcional
    qrcode = None

logger = logging.getLogger(__name__)

# ── Estilos ─────────────────────────────────────────────────────────

_COLOR_PRIMARY = colors.HexColor("#0E7490")       # azul petróleo
_COLOR_ACCENT = colors.HexColor("#B08D57")        # dorado champán
_COLOR_TEXT = colors.HexColor("#1F2937")
_COLOR_MUTED = colors.HexColor("#6B7280")

_S = getSampleStyleSheet()

ST_NOMBRE = ParagraphStyle(
    "NombreComercial", parent=_S["Normal"], fontName="Helvetica-Bold",
    fontSize=15, leading=18, textColor=_COLOR_PRIMARY,
)
ST_TITULO_RI = ParagraphStyle(
    "TituloRI", parent=_S["Normal"], fontName="Helvetica-Bold",
    fontSize=9, leading=11, textColor=colors.white, alignment=TA_CENTER,
)
ST_EMISOR = ParagraphStyle(
    "Emisor", parent=_S["Normal"], fontSize=8, leading=10.5,
    textColor=_COLOR_TEXT,
)
ST_LABEL = ParagraphStyle(
    "Label", parent=_S["Normal"], fontName="Helvetica-Bold",
    fontSize=8, leading=10.5, textColor=_COLOR_MUTED,
)
ST_VALOR = ParagraphStyle(
    "Valor", parent=_S["Normal"], fontSize=8, leading=10.5,
    textColor=_COLOR_TEXT,
)
ST_TABLE_HEAD = ParagraphStyle(
    "TablaHead", parent=_S["Normal"], fontName="Helvetica-Bold",
    fontSize=7.5, leading=9, textColor=colors.white, alignment=TA_CENTER,
)
ST_TABLE_CELL = ParagraphStyle(
    "TablaCell", parent=_S["Normal"], fontSize=7.5, leading=9,
    textColor=_COLOR_TEXT,
)
ST_TABLE_NUM = ParagraphStyle(
    "TablaNum", parent=ST_TABLE_CELL, alignment=TA_RIGHT,
)
ST_TOTAL_LABEL = ParagraphStyle(
    "TotalLabel", parent=_S["Normal"], fontName="Helvetica-Bold",
    fontSize=9, leading=12, textColor=_COLOR_TEXT, alignment=TA_RIGHT,
)
ST_TOTAL_VALOR = ParagraphStyle(
    "TotalValor", parent=ST_TOTAL_LABEL, fontSize=10,
)
ST_MUTED = ParagraphStyle(
    "Muted", parent=_S["Normal"], fontSize=7, leading=9,
    textColor=_COLOR_MUTED,
)


# ── Parsing del XML ─────────────────────────────────────────────────

def _t(el, tag):
    """Devuelve el texto de un hijo, o None."""
    if el is None:
        return None
    node = el.find(tag)
    return node.text if node is not None else None


def _int(el, tag):
    value = _t(el, tag)
    try:
        return int(value) if value else None
    except (TypeError, ValueError):
        return None


def _money(value: str | None) -> str | None:
    """Formatea un monto del XML a RD$ con 2 decimales. None si no hay valor."""
    if not value:
        return None
    try:
        return f"{float(value):,.2f}"
    except (TypeError, ValueError):
        return value


def _parsear_documento(doc: DocumentoECF) -> dict:
    """Extrae los datos del e-CF desde `doc.xml_unsigned` para la RI."""
    if not doc.xml_unsigned:
        raise ValueError("El documento no tiene XML para generar la Representación Impresa.")

    root = etree.fromstring(bytes(doc.xml_unsigned))

    id_doc = root.find("Encabezado/IdDoc")
    emisor_el = root.find("Encabezado/Emisor")
    comprador_el = root.find("Encabezado/Comprador")
    totales_el = root.find("Encabezado/Totales")
    referencia_el = root.find("InformacionReferencia")

    telefonos = []
    for t in emisor_el.findall("TablaTelefonoEmisor/TelefonoEmisor") if emisor_el is not None else []:
        if t.text:
            telefonos.append(t.text)

    impuestos = []
    if totales_el is not None:
        for imp in totales_el.findall("ImpuestosAdicionales/ImpuestoAdicional"):
            impuestos.append({
                "tipo_impuesto": _t(imp, "TipoImpuesto"),
                "tasa": _t(imp, "TasaImpuestoAdicional"),
            })

    items = []
    for it in root.findall("DetallesItems/Item"):
        nombre = _t(it, "NombreItem") or ""
        desc = _t(it, "DescripcionItem")
        items.append({
            "no": _int(it, "NumeroLinea") or len(items) + 1,
            "nombre": nombre,
            "descripcion": desc,
            "cantidad": _t(it, "CantidadItem"),
            "precio_unitario": _money(_t(it, "PrecioUnitarioItem")) or "0.00",
            "monto": _money(_t(it, "MontoItem")) or "0.00",
        })

    tipo_ecf = _int(id_doc, "TipoeCF")
    indicador_envio_diferido = _int(id_doc, "IndicadorEnvioDiferido")

    datos = {
        "tipo_ecf": tipo_ecf,
        "tipo_nombre": doc.get_tipo_documento_display(),
        "encf": _t(id_doc, "eNCF") or doc.encf,
        "fecha_emision": _t(emisor_el, "FechaEmision"),
        "fecha_hora_firma": _t(root, "FechaHoraFirma"),
        "indicador_envio_diferido": indicador_envio_diferido,
        "en_contingencia": indicador_envio_diferido == 1 or doc.estado == EstadoDocumento.EN_CONTINGENCIA,
        "emisor": {
            "rnc": _t(emisor_el, "RNCEmisor"),
            "razon_social": _t(emisor_el, "RazonSocialEmisor"),
            "nombre_comercial": _t(emisor_el, "NombreComercial"),
            "direccion": _t(emisor_el, "DireccionEmisor"),
            "municipio": _t(emisor_el, "Municipio"),
            "provincia": _t(emisor_el, "Provincia"),
            "telefonos": telefonos,
            "correo": _t(emisor_el, "CorreoEmisor"),
        },
        "comprador": {
            "rnc": _t(comprador_el, "RNCComprador"),
            "razon_social": _t(comprador_el, "RazonSocialComprador"),
            "direccion": _t(comprador_el, "DireccionComprador"),
        },
        "totales": {
            "monto_gravado_total": _money(_t(totales_el, "MontoGravadoTotal")),
            "monto_exento": _money(_t(totales_el, "MontoExento")),
            "total_itbis": _money(_t(totales_el, "TotalITBIS")),
            "monto_impuesto_adicional": _money(_t(totales_el, "MontoImpuestoAdicional")),
            "impuestos": impuestos,
            "monto_total": _money(_t(totales_el, "MontoTotal")),
            "monto_total_raw": _t(totales_el, "MontoTotal"),
        },
        "referencia": None if referencia_el is None else {
            "ncf_modificado": _t(referencia_el, "NCFModificado"),
            "fecha": _t(referencia_el, "FechaNCFModificado"),
            "codigo": _int(referencia_el, "CodigoModificacion"),
            "razon": _t(referencia_el, "RazonModificacion"),
        },
        "items": items,
        "estado": doc.get_estado_display(),
        "track_id": doc.track_id,
        "aceptado_en": doc.aceptado_en,
        "ambiente": doc.tenant.ambiente if doc.tenant_id else 1,
    }

    datos["codigo_seguridad"] = _codigo_seguridad(doc)
    datos["qr_url"] = _construir_qr_url(datos)
    return datos


def _codigo_seguridad(doc: DocumentoECF) -> str | None:
    """Código de Seguridad del e-CF (primeros 6 chars del SignatureValue).

    Requiere el XML firmado (`doc.xml_signed`). Si no hay, el QR no puede
    construirse y se omite.
    """
    if not doc.xml_signed:
        return None
    try:
        return codigo_seguridad_cf(bytes(doc.xml_signed))
    except Exception:
        logger.warning("No se pudo derivar CodigoSeguridad para %s", doc.encf)
        return None


def _construir_qr_url(datos: dict) -> str | None:
    """URL de Consulta Timbre (QR) de un e-CF según la DGII.

    `https://ecf.dgii.gov.do/{ambiente}/consultatimbre?rncemisor=&rnccomprador=
    &encf=&fechaemision=&montototal=&fechafirma=&codigoseguridad=`

    Returns:
        URL, o None si faltan datos esenciales (RNC emisor, e-NCF, monto,
        código de seguridad o fecha de firma).
    """
    if not all([datos["emisor"]["rnc"], datos["encf"], datos["totales"]["monto_total_raw"]]):
        return None
    if not datos.get("codigo_seguridad") or not datos.get("fecha_hora_firma"):
        return None
    from ecf_dgii_client.client import get_base_url

    params = {
        "rncemisor": datos["emisor"]["rnc"],
        "rnccomprador": datos["comprador"]["rnc"] or "",
        "encf": datos["encf"],
        "fechaemision": datos["fecha_emision"],
        "montototal": datos["totales"]["monto_total_raw"],
        "fechafirma": datos["fecha_hora_firma"],
        "codigoseguridad": datos["codigo_seguridad"],
    }
    base = get_base_url(datos["ambiente"])
    return f"{base}/consultatimbre?{urlencode(params)}"


# ── Construcción del PDF ────────────────────────────────────────────

def _celda(texto, style=ST_TABLE_CELL):
    return Paragraph(str(texto), style)


def _bloque_datos(etiqueta: str, valor: str | None) -> list:
    if not valor:
        return []
    return [Paragraph(f"<b>{etiqueta}:</b> {valor}", ST_EMISOR)]


def _tabla_totales(datos: dict) -> Table:
    t = datos["totales"]
    filas = []
    if t["monto_gravado_total"]:
        filas.append([Paragraph("Subtotal Gravado", ST_TOTAL_LABEL),
                      Paragraph(f"RD$ {t['monto_gravado_total']}", ST_TOTAL_VALOR)])
    if t["monto_exento"]:
        filas.append([Paragraph("Subtotal Exento", ST_TOTAL_LABEL),
                      Paragraph(f"RD$ {t['monto_exento']}", ST_TOTAL_VALOR)])
    if t["total_itbis"]:
        filas.append([Paragraph("ITBIS (18%)", ST_TOTAL_LABEL),
                      Paragraph(f"RD$ {t['total_itbis']}", ST_TOTAL_VALOR)])
    for imp in t["impuestos"]:
        nombre = "Propina Legal" if imp["tipo_impuesto"] == "001" else (
            imp["tipo_impuesto"] or "Impuesto Adicional"
        )
        if imp["tasa"]:
            nombre += f" ({imp['tasa']}%)"
        if t["monto_impuesto_adicional"]:
            filas.append([Paragraph(nombre, ST_TOTAL_LABEL),
                          Paragraph(f"RD$ {t['monto_impuesto_adicional']}", ST_TOTAL_VALOR)])
    filas.append([Paragraph("TOTAL", ParagraphStyle(
        "TotalBold", parent=ST_TOTAL_LABEL, fontSize=11,
        textColor=_COLOR_PRIMARY,
    )), Paragraph(f"RD$ {t['monto_total']}", ParagraphStyle(
        "TotalValorBold", parent=ST_TOTAL_VALOR, fontSize=11,
        textColor=_COLOR_PRIMARY,
    ))])

    tabla = Table(filas, colWidths=[2.6 * inch, 1.4 * inch])
    tabla.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LINEBEFORE", (1, 0), (1, -1), 0.5, _COLOR_MUTED),
        ("BOX", (0, len(filas) - 1), (-1, -1), 1, _COLOR_PRIMARY),
        ("BACKGROUND", (0, len(filas) - 1), (-1, -1), colors.HexColor("#E0F2F7")),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return tabla


def _cabecera(doc_data: dict) -> list:
    emisor = doc_data["emisor"]
    nombre = emisor["nombre_comercial"] or emisor["razon_social"]

    story = []
    story.append(Paragraph(nombre, ST_NOMBRE))
    if emisor["razon_social"] != nombre:
        story.append(Paragraph(f"Razón Social: {emisor['razon_social']}", ST_EMISOR))

    linea_datos = " · ".join(filter(None, [
        f"RNC: {emisor['rnc']}",
        emisor["direccion"],
        " - ".join(filter(None, [emisor["municipio"], emisor["provincia"]])),
    ]))
    if linea_datos:
        story.append(Paragraph(linea_datos, ST_EMISOR))
    if emisor["telefonos"] or emisor["correo"]:
        extras = " · ".join(filter(None, [
            "Tel: " + ", ".join(emisor["telefonos"]) if emisor["telefonos"] else None,
            emisor["correo"],
        ]))
        if extras:
            story.append(Paragraph(extras, ST_EMISOR))

    story.append(Spacer(1, 4 * mm))
    # Banda de título de Representación Impresa
    banda = Table(
        [[Paragraph("REPRESENTACIÓN IMPRESA DE E-CF", ST_TITULO_RI)]],
        colWidths=[6.9 * inch],
    )
    banda.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), _COLOR_PRIMARY),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(banda)
    story.append(Spacer(1, 3 * mm))
    return story


def _datos_documento(doc_data: dict) -> list:
    """Fila de metadatos del comprobante (tipo, e-NCF, fechas, estado)."""
    rows = [
        ("Comprobante", doc_data["tipo_nombre"]),
        ("e-NCF", doc_data["encf"]),
        ("Fecha de Emisión", doc_data["fecha_emision"]),
    ]
    if doc_data["fecha_hora_firma"]:
        rows.append(("Fecha de Firma", doc_data["fecha_hora_firma"]))
    rows.append(("Estado", doc_data["estado"]))
    if doc_data["track_id"]:
        rows.append(("Track ID DGII", doc_data["track_id"]))

    left = Table(
        [[Paragraph(f"<b>{k}:</b>", ST_LABEL), Paragraph(v, ST_VALOR)] for k, v in rows[:4]],
        colWidths=[1.5 * inch, 1.95 * inch],
    )
    right = Table(
        [[Paragraph(f"<b>{k}:</b>", ST_LABEL), Paragraph(v, ST_VALOR)] for k, v in rows[4:]],
        colWidths=[1.5 * inch, 1.95 * inch],
    )
    left.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 1.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
    ]))
    right.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 1.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
    ]))
    fila = Table([[left, right]], colWidths=[3.45 * inch, 3.45 * inch])
    fila.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOX", (0, 0), (-1, -1), 0.5, _COLOR_MUTED),
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
    ]))
    return [fila, Spacer(1, 3 * mm)]


def _qr_png_bytes(url: str) -> bytes:
    """Genera un PNG del código QR de verificación (Consulta Timbre DGII)."""
    qr = qrcode.QRCode(
        version=None, error_correction=ERROR_CORRECT_M,
        box_size=5, border=1,
    )
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _seccion_qr(doc_data: dict) -> list:
    """Código QR de verificación ante la DGII (Consulta Timbre).

    Solo se renderiza si hay XML firmado (código de seguridad derivable) y
    la dependencia `qrcode` está instalada.
    """
    url = doc_data.get("qr_url")
    if not url or qrcode is None:
        return []
    try:
        png = _qr_png_bytes(url)
    except Exception:
        logger.warning("No se pudo generar el QR de verificación", exc_info=True)
        return []

    qr_img = Image(io.BytesIO(png), width=1.4 * inch, height=1.4 * inch)
    leyenda = Table(
        [[Paragraph(
            "Escanee para verificar la validez de este e-CF ante la DGII.",
            ParagraphStyle("QRLeyenda", parent=ST_EMISOR, fontName="Helvetica-Bold"),
        )],
         [Paragraph(f"<font size=6 color='#6B7280'>{url}</font>", ST_MUTED)]],
        colWidths=[5.0 * inch],
    )
    leyenda.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))

    fila = Table(
        [[qr_img, leyenda]],
        colWidths=[1.5 * inch, 5.4 * inch],
    )
    fila.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("BOX", (0, 0), (-1, -1), 0.5, _COLOR_MUTED),
        ("BACKGROUND", (0, 0), (-1, -1), colors.white),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
    ]))
    return [fila, Spacer(1, 3 * mm)]


def _seccion_comprador(doc_data: dict) -> list:
    c = doc_data["comprador"]
    if not c.get("rnc") and not c.get("razon_social"):
        return []
    story = [Paragraph("COMPRADOR", ParagraphStyle(
        "TituloSeccion", parent=_S["Normal"], fontName="Helvetica-Bold",
        fontSize=8, leading=10, textColor=_COLOR_ACCENT,
    ))]
    fila = [c["razon_social"] or "", f"RNC: {c['rnc'] or ''}", c["direccion"] or ""]
    story.append(Paragraph(" · ".join(filter(None, fila)), ST_EMISOR))
    story.append(Spacer(1, 3 * mm))
    return story


def _seccion_referencia(doc_data: dict) -> list:
    ref = doc_data["referencia"]
    if not ref:
        return []
    if ref.get("codigo") == 1:
        motivo = "Anulación del e-CF original"
    else:
        motivo = f"Código de modificación: {ref['codigo']}"
    if ref.get("razon"):
        motivo += f" — {ref['razon']}"
    story = [Paragraph("DOCUMENTO ORIGINAL MODIFICADO", ParagraphStyle(
        "TituloSeccion", parent=_S["Normal"], fontName="Helvetica-Bold",
        fontSize=8, leading=10, textColor=_COLOR_ACCENT,
    ))]
    story.append(Paragraph(
        f"e-NCF: {ref['ncf_modificado']} · Fecha: {ref['fecha']} · {motivo}",
        ST_EMISOR,
    ))
    story.append(Spacer(1, 3 * mm))
    return story


_LEYENDA_CONTINGENCIA = (
    "e-CF emitido en modalidad de Contingencia, el cual podrá ser consultado "
    "para su validez fiscal, a partir de las setenta y dos (72) horas."
)


def _seccion_contingencia(doc_data: dict) -> list:
    """Recuadro con la leyenda oficial DGII para e-CF emitidos en contingencia."""
    if not doc_data.get("en_contingencia"):
        return []
    texto = Paragraph(
        f"<b>CONTINGENCIA:</b> {_LEYENDA_CONTINGENCIA}",
        ParagraphStyle(
            "LeyendaContingencia", parent=_S["Normal"], fontName="Helvetica-Bold",
            fontSize=8, leading=10.5, textColor=_COLOR_TEXT,
        ),
    )
    tabla = Table([[texto]], colWidths=[6.9 * inch])
    tabla.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FEF3C7")),
        ("BOX", (0, 0), (-1, -1), 1, _COLOR_ACCENT),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
    ]))
    return [tabla, Spacer(1, 3 * mm)]


def _seccion_items(doc_data: dict) -> list:
    story = [Paragraph("DETALLE DE BIENES O SERVICIOS", ParagraphStyle(
        "TituloSeccion", parent=_S["Normal"], fontName="Helvetica-Bold",
        fontSize=8, leading=10, textColor=_COLOR_ACCENT,
    ))]
    header = [
        _celda("No.", ST_TABLE_HEAD),
        _celda("Descripción", ST_TABLE_HEAD),
        _celda("Cant.", ST_TABLE_HEAD),
        _celda("Precio Unit.", ST_TABLE_HEAD),
        _celda("Valor", ST_TABLE_HEAD),
    ]
    data = [header]
    for item in doc_data["items"]:
        desc = item["nombre"]
        if item["descripcion"]:
            desc += f"<br/><font size=6.5 color='#6B7280'>{item['descripcion']}</font>"
        data.append([
            _celda(item["no"]),
            Paragraph(desc, ST_TABLE_CELL),
            _celda(item["cantidad"], ST_TABLE_NUM),
            _celda(item["precio_unitario"], ST_TABLE_NUM),
            _celda(item["monto"], ST_TABLE_NUM),
        ])
    tabla = Table(data, colWidths=[0.5 * inch, 3.2 * inch, 0.8 * inch, 1.2 * inch, 1.2 * inch], repeatRows=1)
    tabla.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), _COLOR_PRIMARY),
        ("GRID", (0, 0), (-1, -1), 0.4, _COLOR_MUTED),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    story.append(tabla)
    story.append(Spacer(1, 3 * mm))
    return story


def _pie(doc_data: dict) -> list:
    story = [Spacer(1, 2 * mm), Table(
        [[Paragraph(
            "Este es un Comprobante Fiscal Electrónico (e-CF) emitido de conformidad "
            "con las disposiciones de la DGII. Puede verificar su autenticidad ante la "
            "DGII indicando el e-NCF y el RNC del emisor.",
            ST_MUTED,
        )]],
        colWidths=[6.9 * inch],
    )]
    story[1].setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.5, _COLOR_MUTED),
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
    ]))
    return story


def generar_representacion_impresa(doc: DocumentoECF) -> bytes:
    """Genera el PDF (bytes) de la Representación Impresa de un documento.

    Raises:
        ValueError: si el documento no tiene XML.
    """
    doc_data = _parsear_documento(doc)

    buffer = io.BytesIO()
    doc_pdf = SimpleDocTemplate(
        buffer, pagesize=letter,
        leftMargin=0.75 * inch, rightMargin=0.75 * inch,
        topMargin=0.75 * inch, bottomMargin=0.75 * inch,
        title=f"Representación Impresa {doc_data['encf']}",
        author=doc_data["emisor"]["razon_social"],
        subject=f"e-CF {doc_data['tipo_nombre']} — {doc_data['encf']}",
    )

    story = []
    story += _cabecera(doc_data)
    story += _seccion_contingencia(doc_data)
    story += _datos_documento(doc_data)
    story += _seccion_qr(doc_data)
    story += _seccion_comprador(doc_data)
    story += _seccion_referencia(doc_data)
    story += _seccion_items(doc_data)
    story += [_tabla_totales(doc_data)]
    story += _pie(doc_data)

    doc_pdf.build(story)
    return buffer.getvalue()


__all__ = ["generar_representacion_impresa"]
