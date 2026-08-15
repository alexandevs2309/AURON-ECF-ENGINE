"""
Aprobación Comercial de e-CF (ACECF).

Formato DGII "Formato Aprobación Comercial (ACECF) v.1.0": el receptor responde
al emisor si ACEPTA o RECHAZA comercialmente el e-CF recibido. A diferencia del
ARECF (que solo confirma recepción), el ACECF expresa la decisión comercial.

Estructura del XML (ortografía exacta de DGII; fuente: "Formato Aprobación
Comercial (ACECF) v.1.0"):

  <ACECF>
    <DetalleAprobacionComercial>
      <Version>1.0</Version>
      <RNCEmisor>...</RNCEmisor>                  (RNC del emisor del e-CF)
      <eNCF>E310000000001</eNCF>                  (13/11/9 chars)
      <FechaEmision>dd-MM-AAAA</FechaEmision>     (fecha del e-CF original)
      <MontoTotal>1000.00</MontoTotal>            (2 decimales)
      <RNCComprador>...</RNCComprador>            (RNC del receptor)
      <Estado>1</Estado>                          (1: Aceptado, 2: Rechazado)
      <DetalleMotivoRechazo>...</DetalleMotivoRechazo>  (condicional si Estado=2)
      <FechaHoraAprobacionComercial>dd-MM-AAAA HH:mm:ss</FechaHoraAprobacionComercial>
    </DetalleAprobacionComercial>
  </ACECF>

Este XML se firma con `ecf_signing.sign_ecf(..., inject_fecha_hora_firma=False)`
(no es un e-CF de ingreso, no lleva FechaHoraFirma en el detalle).
"""
from __future__ import annotations
from dataclasses import dataclass

from lxml import etree

from .exceptions import ECFMissingFieldError
from .fiscal import fmt, to_decimal
from .validator import validate_acecf

# Nombre del elemento raíz — confirmado por el formato DGII "ACECF v.1.0".
ACECF_ROOT_ELEMENT = "ACECF"

VERSION = "1.0"

ESTADO_ACEPTADO = "1"
ESTADO_RECHAZADO = "2"


@dataclass
class AprobacionComercial:
    """Datos para construir una Aprobación Comercial (ACECF).

    rnc_emisor:   RNC del contribuyente que emitió el e-CF.
    encf:         e-NCF del e-CF (13/11/9 chars, E + tipo + secuencia).
    fecha_emision: Fecha de emisión del e-CF en formato "dd-MM-AAAA".
    monto_total:   Monto total del e-CF (2 decimales).
    rnc_comprador: RNC del receptor (quien aprueba/rechaza).
    estado:        "1" = Aceptado, "2" = Rechazado.
    detalle_motivo_rechazo: Motivo de rechazo (obligatorio si estado == "2",
                   máx. 250 chars).
    fecha_hora_aprobacion: Fecha y hora en formato "dd-MM-AAAA HH:mm:ss".
    """
    rnc_emisor: str
    encf: str
    fecha_emision: str
    monto_total: str | float
    rnc_comprador: str
    estado: str = ESTADO_ACEPTADO
    detalle_motivo_rechazo: str | None = None
    fecha_hora_aprobacion: str = ""


def _validate(aprobacion: AprobacionComercial) -> None:
    aprobacion.rnc_emisor = str(aprobacion.rnc_emisor).strip()
    aprobacion.rnc_comprador = str(aprobacion.rnc_comprador).strip()
    aprobacion.encf = str(aprobacion.encf).strip()
    aprobacion.estado = str(aprobacion.estado).strip()

    if aprobacion.estado not in (ESTADO_ACEPTADO, ESTADO_RECHAZADO):
        raise ECFMissingFieldError(
            f"Estado inválido: {aprobacion.estado!r}. Debe ser 1 (Aceptado) o 2 (Rechazado)."
        )

    if aprobacion.estado == ESTADO_RECHAZADO:
        if not aprobacion.detalle_motivo_rechazo:
            raise ECFMissingFieldError(
                "DetalleMotivoRechazo es obligatorio cuando Estado=2 (Rechazado)."
            )
        if len(str(aprobacion.detalle_motivo_rechazo)) > 250:
            raise ECFMissingFieldError(
                "DetalleMotivoRechazo no puede superar los 250 caracteres."
            )
    else:
        aprobacion.detalle_motivo_rechazo = None

    if not aprobacion.rnc_emisor or not aprobacion.rnc_comprador:
        raise ECFMissingFieldError("RNCEmisor y RNCComprador son obligatorios.")

    if len(aprobacion.encf) not in (9, 11, 13):
        raise ECFMissingFieldError(
            f"e-NCF inválido: {aprobacion.encf!r}. Debe tener 9, 11 o 13 caracteres."
        )

    if not aprobacion.fecha_emision:
        raise ECFMissingFieldError("FechaEmision es obligatoria.")

    if not aprobacion.fecha_hora_aprobacion:
        raise ECFMissingFieldError("FechaHoraAprobacionComercial es obligatoria.")


def _fmt(value) -> str:
    """Formatea un monto a 2 decimales (acepta str/Decimal/float)."""
    decimal = to_decimal(value)
    if decimal is None:
        decimal = 0
    return fmt(decimal)


def build_acecf_xml(aprobacion: AprobacionComercial) -> etree._Element:
    """Construye el árbol lxml de la Aprobación Comercial.

    Raises:
        ECFMissingFieldError: Si la aprobación no pasa la validación.
    """
    _validate(aprobacion)

    root = etree.Element(ACECF_ROOT_ELEMENT)
    detalle = etree.SubElement(root, "DetalleAprobacionComercial")
    etree.SubElement(detalle, "Version").text = VERSION
    etree.SubElement(detalle, "RNCEmisor").text = aprobacion.rnc_emisor
    etree.SubElement(detalle, "eNCF").text = aprobacion.encf
    etree.SubElement(detalle, "FechaEmision").text = aprobacion.fecha_emision
    etree.SubElement(detalle, "MontoTotal").text = _fmt(aprobacion.monto_total)
    etree.SubElement(detalle, "RNCComprador").text = aprobacion.rnc_comprador
    etree.SubElement(detalle, "Estado").text = aprobacion.estado
    if aprobacion.detalle_motivo_rechazo:
        etree.SubElement(detalle, "DetalleMotivoRechazo").text = (
            aprobacion.detalle_motivo_rechazo
        )
    etree.SubElement(detalle, "FechaHoraAprobacionComercial").text = (
        aprobacion.fecha_hora_aprobacion
    )

    return root


def acecf_to_xml(aprobacion: AprobacionComercial, *, skip_validation: bool = False) -> bytes:
    """Construye, valida y serializa la Aprobación Comercial. Devuelve XML en bytes.

    Por defecto valida el XML contra el XSD oficial ACECF v.1.0
    (usa `skip_validation=True` si quieres omitirlo).
    El resultado NO está firmado; firmar con
    `ecf_signing.sign_ecf(xml_bytes, p12, password, inject_fecha_hora_firma=False)`.
    """
    root = build_acecf_xml(aprobacion)
    if not skip_validation:
        validate_acecf(root)
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8")


__all__ = [
    "AprobacionComercial",
    "build_acecf_xml",
    "acecf_to_xml",
    "ACECF_ROOT_ELEMENT",
    "ESTADO_ACEPTADO",
    "ESTADO_RECHAZADO",
]


__all__ = ["AprobacionComercial", "build_acecf_xml", "acecf_to_xml"]
