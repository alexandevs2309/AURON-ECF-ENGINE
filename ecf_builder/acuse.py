"""
Acuse de Recibo de e-CF (ARECF).

Respuesta que el receptor envía al emisor como constancia de recepción del
Comprobante Fiscal Electrónico. No implica aceptación ni rechazo del e-CF,
solo indica si fue o no recibido (formato DGII "Formato Acuse de Recibo v1.0").

Estructura del XML (ortografía exacta de DGII; fuente: "Formato Acuse de
Recibo (ARECF) v1.0" de la página de documentación e-CF de la DGII):

  <ARECF>
    <DetalleAcusedeRecibo>
      <Version>1.0</Version>
      <RNCEmisor>...</RNCEmisor>          (RNC del emisor del e-CF)
      <RNCComprador>...</RNCComprador>    (RNC del que emite el acuse — receptor)
      <eNCF>E310000000001</eNCF>          (13 chars)
      <Estado>0</Estado>                  (0: e-CF Recibido, 1: e-CF No Recibido)
      <CodigoMotivoNoRecibido>...</CodigoMotivoNoRecibido>  (condicional si Estado=1)
      <FechaHoraAcuseRecibo>dd-MM-AAAA HH:mm:ss</FechaHoraAcuseRecibo>
    </DetalleAcusedeRecibo>
  </ARECF>

Motivos de No Recibido (CodigoMotivoNoRecibido, condicional a Estado=1):
  1: Error de especificación.
  2: Error de Firma Digital.
  3: Envío duplicado.
  4: RNC Comprador no corresponde.

Este XML se firma con `ecf_signing.sign_ecf(..., inject_fecha_hora_firma=False)`
(el bloque DetalleAcusedeRecibo ya lleva su propia fecha en FechaHoraAcuseRecibo).
"""
from __future__ import annotations
from dataclasses import dataclass

from lxml import etree

from .exceptions import ECFMissingFieldError
from .validator import validate_arecf

# Nombre del elemento raíz — confirmado por el formato DGII "ARECF v1.0".
ACUSE_ROOT_ELEMENT = "ARECF"

VERSION = "1.0"

ESTADO_RECIBIDO = "0"
ESTADO_NO_RECIBIDO = "1"

# Motivos de No Recibido (solo aplican si estado == ESTADO_NO_RECIBIDO).
MOTIVOS_NO_RECIBIDO = {
    1: "Error de especificación",
    2: "Error de Firma Digital",
    3: "Envío duplicado",
    4: "RNC Comprador no corresponde",
}


@dataclass
class AcuseRecibo:
    """Datos para construir un Acuse de Recibo (ARECF).

    rnc_emisor:      RNC del contribuyente que emitió el e-CF.
    rnc_comprador:   RNC del receptor (quien genera el acuse).
    encf:            e-NCF de 13 chars (E + tipo + secuencia).
    estado:          "0" = e-CF Recibido, "1" = e-CF No Recibido.
    motivo_no_recibido: Código del motivo de no recibo (obligatorio si
                       estado == "1"). Ver MOTIVOS_NO_RECIBIDO.
    fecha_hora_acuse: Fecha y hora en formato "dd-MM-AAAA HH:mm:ss".
    """
    rnc_emisor: str
    rnc_comprador: str
    encf: str
    estado: str = ESTADO_RECIBIDO
    motivo_no_recibido: int | None = None
    fecha_hora_acuse: str = ""


def _validar_encf(encf: str) -> str:
    encf = str(encf).strip()
    if len(encf) != 13 or not encf.startswith("E"):
        raise ECFMissingFieldError(
            f"e-NCF inválido: {encf!r}. Debe tener 13 chars (E + tipo + secuencia)."
        )
    return encf


def _validate(acuse: AcuseRecibo) -> None:
    acuse.rnc_emisor = str(acuse.rnc_emisor).strip()
    acuse.rnc_comprador = str(acuse.rnc_comprador).strip()
    acuse.encf = _validar_encf(acuse.encf)
    acuse.estado = str(acuse.estado).strip()

    if acuse.estado not in (ESTADO_RECIBIDO, ESTADO_NO_RECIBIDO):
        raise ECFMissingFieldError(
            f"Estado inválido: {acuse.estado!r}. Debe ser 0 (recibido) o 1 (no recibido)."
        )

    if acuse.estado == ESTADO_NO_RECIBIDO:
        if acuse.motivo_no_recibido is None:
            raise ECFMissingFieldError(
                "CodigoMotivoNoRecibido es obligatorio cuando Estado=1 (No Recibido)."
            )
        if int(acuse.motivo_no_recibido) not in MOTIVOS_NO_RECIBIDO:
            raise ECFMissingFieldError(
                f"Motivo de no recibo inválido: {acuse.motivo_no_recibido}. "
                f"Válidos: {sorted(MOTIVOS_NO_RECIBIDO)}."
            )
    else:
        acuse.motivo_no_recibido = None

    if not acuse.rnc_emisor or not acuse.rnc_comprador:
        raise ECFMissingFieldError("RNCEmisor y RNCComprador son obligatorios.")

    if not acuse.fecha_hora_acuse:
        raise ECFMissingFieldError("FechaHoraAcuseRecibo es obligatoria.")


def build_acuse_xml(acuse: AcuseRecibo) -> etree._Element:
    """Construye el árbol lxml del Acuse de Recibo.

    Raises:
        ECFMissingFieldError: Si el acuse no pasa la validación.
    """
    _validate(acuse)

    root = etree.Element(ACUSE_ROOT_ELEMENT)
    detalle = etree.SubElement(root, "DetalleAcusedeRecibo")
    etree.SubElement(detalle, "Version").text = VERSION
    etree.SubElement(detalle, "RNCEmisor").text = acuse.rnc_emisor
    etree.SubElement(detalle, "RNCComprador").text = acuse.rnc_comprador
    etree.SubElement(detalle, "eNCF").text = acuse.encf
    etree.SubElement(detalle, "Estado").text = acuse.estado
    if acuse.motivo_no_recibido is not None:
        etree.SubElement(detalle, "CodigoMotivoNoRecibido").text = str(
            acuse.motivo_no_recibido
        )
    etree.SubElement(detalle, "FechaHoraAcuseRecibo").text = (
        acuse.fecha_hora_acuse
    )

    return root


def acuse_to_xml(acuse: AcuseRecibo, *, skip_validation: bool = False) -> bytes:
    """Construye, valida y serializa el Acuse de Recibo. Devuelve XML en bytes.

    Por defecto valida el XML contra el XSD oficial ARECF v1.0
    (usa `skip_validation=True` si quieres omitirlo).
    El resultado NO está firmado; firmar con
    `ecf_signing.sign_ecf(xml_bytes, p12, password, inject_fecha_hora_firma=False)`.
    """
    root = build_acuse_xml(acuse)
    if not skip_validation:
        validate_arecf(root)
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8")


__all__ = [
    "AcuseRecibo",
    "build_acuse_xml",
    "acuse_to_xml",
    "ACUSE_ROOT_ELEMENT",
    "ESTADO_RECIBIDO",
    "ESTADO_NO_RECIBIDO",
    "MOTIVOS_NO_RECIBIDO",
]


__all__ = ["AcuseRecibo", "build_acuse_xml", "acuse_to_xml"]
