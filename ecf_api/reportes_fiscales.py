"""
Reportes fiscales DGII — Formato 606 (Compras de Bienes y Servicios).

Genera el archivo TXT del Formato 606 que el contribuyente remite por la
Oficina Virtual de la DGII (Formatos de Envíos > Enviar Archivos).

Layout oficial (Instructivo 606, DGII):
- Texto delimitado por espacios (ancho fijo), sin líneas de separación entre
  encabezado y detalle.
- Encabezado: CODIGO_INFORMACION(3) RNC_CEDULA(11) PERIODO(6 AAAAMM)
  CANTIDAD_REGISTROS(12) TOTAL_MONTO_FACTURADO(16).
- Detalle: RNC_CEDULA(11) TIPO_IDENTIFICACION(1) TIPO_BIENES_SERVICIOS(2)
  NUMERO_COMPROBANTE_FISCAL(19) NUMERO_COMPROBANTE_MODIFICADO(19)
  FECHA_COMPROBANTE(8 AAAAMMDD) FECHA_PAGO(8) ITBIS_FACTURADO(12)
  ITBIS_RETENIDO(12) MONTO_FACTURADO(12).
- Los campos numéricos se rellenan con ceros a la izquierda; la longitud total
  incluye el punto decimal. Los alfanuméricos se rellenan con espacios a la
  derecha. Los campos con contenido en blanco se envían como espacios.

Fuentes de datos del motor:
- e-CF de compras recibidos de proveedores (DocumentoECFRecibido en estado
  recibido/validado).
- e-CF de compras autogenerados tipo 41 (Comprobante de Compras, B11/E41)
  aceptados, cuando el XML contiene RNCComprador del proveedor.

Campos que el motor no conoce y se emiten en blanco/cero (deben validarse con
el pre-validador DGII antes de enviar): TIPO_BIENES_SERVICIOS_COMPRADOS,
NUMERO_COMPROBANTE_MODIFICADO, FECHA_PAGO, ITBIS_RETENIDO y retenciones.
Los autogenerados 43 (gastos menores) y 47 (pagos al exterior) NO se incluyen:
su proveedor no tiene RNC/Cédula almacenado en el motor.
"""
import logging
from decimal import Decimal

from django.http import HttpResponse

from ecf_data.models import DocumentoECF, DocumentoECFRecibido, EstadoDocumento

logger = logging.getLogger(__name__)

CODIGO_FORMATO_606 = "606"

ENCABEZADO_606 = [
    ("codigo_informacion", 3, "ceros"),
    ("rnc_cedula", 11, "espacios"),
    ("periodo", 6, "ceros"),
    ("cantidad_registros", 12, "ceros"),
    ("total_monto_facturado", 16, "ceros"),
]

COLUMNAS_DETALLE_606 = [
    ("rnc_cedula", 11, "espacios"),
    ("tipo_identificacion", 1, "ceros"),
    ("tipo_bienes_servicios", 2, "ceros"),
    ("numero_comprobante", 19, "espacios"),
    ("numero_comprobante_modificado", 19, "espacios"),
    ("fecha_comprobante", 8, "ceros"),
    ("fecha_pago", 8, "ceros"),
    ("itbis_facturado", 12, "ceros"),
    ("itbis_retenido", 12, "ceros"),
    ("monto_facturado", 12, "ceros"),
]

_CAMPOS_DECIMALES = {"itbis_facturado", "itbis_retenido", "monto_facturado"}

_NS_ECF = {"ecf": "http://dgii.gov.do/ecf/v1"}


class PeriodoInvalido(ValueError):
    """Período de reporte fuera de formato AAAAMM."""


def _alinear(valor, longitud, relleno):
    if valor is None:
        return " " * longitud
    texto = str(valor).strip() if relleno == "espacios" else str(valor)
    if len(texto) > longitud:
        raise ValueError(f"Valor '{texto}' excede la longitud {longitud}.")
    if texto == "":
        return " " * longitud
    if relleno == "ceros":
        return texto.rjust(longitud, "0")
    return texto.ljust(longitud)


def _validar_periodo(periodo):
    if not periodo or len(periodo) != 6 or not periodo.isdigit():
        raise PeriodoInvalido("El período debe tener formato AAAAMM (ej. 202601).")
    anio = int(periodo[:4])
    mes = int(periodo[4:])
    if not (2000 <= anio <= 2100) or not (1 <= mes <= 12):
        raise PeriodoInvalido("El período está fuera de rango.")
    return anio, mes


def _fecha_dgii(fecha):
    if fecha is None:
        return ""
    return fecha.strftime("%Y%m%d")


def _decimal_o_cero(valor) -> Decimal:
    try:
        return Decimal(str(valor or "0"))
    except (ValueError, ArithmeticError):
        return Decimal("0")


def _monto_dgii(valor) -> str:
    return f"{_decimal_o_cero(valor):.2f}"


def _fila_recibido(recibido):
    base = _decimal_o_cero(recibido.monto_total) - _decimal_o_cero(recibido.total_itbis)
    return {
        "rnc_cedula": (recibido.rnc_emisor or "").strip(),
        "tipo_identificacion": "1",
        "tipo_bienes_servicios": None,
        "numero_comprobante": (recibido.encf or "").strip(),
        "numero_comprobante_modificado": None,
        "fecha_comprobante": _fecha_dgii(recibido.fecha_emision),
        "fecha_pago": None,
        "itbis_facturado": _decimal_o_cero(recibido.total_itbis),
        "itbis_retenido": Decimal("0"),
        "monto_facturado": base,
    }


def _parsear_xml(doc):
    from lxml import etree

    from ecf_signing.signer import _safe_parser

    xml_bytes = bytes(doc.xml_signed or doc.xml_unsigned or b"")
    if not xml_bytes:
        return None
    try:
        return etree.fromstring(xml_bytes, parser=_safe_parser())
    except Exception:
        return None


def _texto_xml(root, tag):
    if root is None:
        return ""
    el = root.find(f".//ecf:{tag}", _NS_ECF)
    if el is None:
        el = root.find(f".//{tag}")
    if el is None or not el.text:
        return ""
    return el.text.strip()


def _fila_autogenerado(doc):
    root = _parsear_xml(doc)
    if root is None:
        logger.warning("Reporte 606: e-CF 41 %s sin XML parseable; omitido.", doc.encf)
        return None
    rnc = _texto_xml(root, "RNCComprador")
    if not rnc:
        logger.warning("Reporte 606: e-CF 41 %s sin RNCComprador; omitido.", doc.encf)
        return None
    itbis = _decimal_o_cero(_texto_xml(root, "TotalITBIS"))
    monto = _decimal_o_cero(_texto_xml(root, "MontoTotal"))
    return {
        "rnc_cedula": rnc,
        "tipo_identificacion": "1",
        "tipo_bienes_servicios": None,
        "numero_comprobante": (doc.encf or "").strip(),
        "numero_comprobante_modificado": None,
        "fecha_comprobante": _fecha_dgii(doc.fecha_emision),
        "fecha_pago": None,
        "itbis_facturado": itbis,
        "itbis_retenido": itbis,
        "monto_facturado": monto - itbis,
    }


def _colectar_registros(tenant, anio, mes, incluir_autogenerados=True):
    filas = []
    recibidos = DocumentoECFRecibido.objects.filter(
        tenant=tenant,
        estado__in=["recibido", "validado"],
        fecha_emision__year=anio,
        fecha_emision__month=mes,
        fecha_emision__isnull=False,
    )
    for recibido in recibidos:
        filas.append(_fila_recibido(recibido))
    if incluir_autogenerados:
        autogenerados = DocumentoECF.objects.filter(
            tenant=tenant,
            tipo_documento=41,
            estado=EstadoDocumento.ACEPTADO,
            fecha_emision__year=anio,
            fecha_emision__month=mes,
        )
        for doc in autogenerados:
            fila = _fila_autogenerado(doc)
            if fila is not None:
                filas.append(fila)
    filas.sort(key=lambda f: (f["fecha_comprobante"], f["numero_comprobante"]))
    return filas


def _serializar_encabezado(rnc, periodo, cantidad, total):
    valores = {
        "codigo_informacion": CODIGO_FORMATO_606,
        "rnc_cedula": rnc,
        "periodo": periodo,
        "cantidad_registros": str(cantidad),
        "total_monto_facturado": _monto_dgii(total),
    }
    return "".join(
        _alinear(valores.get(campo), longitud, relleno)
        for campo, longitud, relleno in ENCABEZADO_606
    )


def _serializar_fila(fila):
    partes = []
    for campo, longitud, relleno in COLUMNAS_DETALLE_606:
        valor = fila.get(campo)
        if valor is not None and campo in _CAMPOS_DECIMALES:
            valor = _monto_dgii(valor)
        partes.append(_alinear(valor, longitud, relleno))
    return "".join(partes)


def generar_reporte_606_txt(tenant, periodo, *, incluir_autogenerados=True) -> str:
    """Genera el contenido TXT del Formato 606 para el tenant y período dado.

    El período se recibe como 'AAAAMM'. Lanza PeriodoInvalido si el formato
    no es válido y ValueError si algún campo excede la longitud del layout.
    """
    anio, mes = _validar_periodo(periodo)
    filas = _colectar_registros(tenant, anio, mes, incluir_autogenerados=incluir_autogenerados)
    total = sum((f["monto_facturado"] or Decimal("0")) for f in filas)
    lineas = [_serializar_encabezado(tenant.rnc, periodo, len(filas), total)]
    lineas.extend(_serializar_fila(fila) for fila in filas)
    return "\n".join(lineas) + "\n"


def generar_reporte_606(tenant, periodo, *, incluir_autogenerados=True) -> HttpResponse:
    """Devuelve el reporte 606 como respuesta HTTP de descarga de archivo."""
    contenido = generar_reporte_606_txt(
        tenant, periodo, incluir_autogenerados=incluir_autogenerados,
    )
    response = HttpResponse(contenido, content_type="text/plain; charset=utf-8")
    response["Content-Disposition"] = (
        f'attachment; filename="606_{tenant.rnc}_{periodo}.txt"'
    )
    return response


__all__ = [
    "CODIGO_FORMATO_606",
    "PeriodoInvalido",
    "generar_reporte_606",
    "generar_reporte_606_txt",
]
