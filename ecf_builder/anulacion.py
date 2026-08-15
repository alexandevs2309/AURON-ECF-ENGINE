"""
Solicitud de anulación de rangos de e-NCF no usados (Anulación de Rangos DGII).

Endpoint DGII: POST `anulacionrangos/api/operaciones/anularrango`
(Ver `NOTES.md` — Contrato: XML firmado vía multipart + Bearer token).

Estructura del XML (ortografía exacta de DGII, con acentos; fuente: XSD
oficial "ANECF v.1.0" de la página de documentación e-CF de la DGII):

  <ANECF>
    <Encabezado>
      <Version>1.0</Version>
      <RncEmisor>...</RncEmisor>
      <CantidadeNCFAnulados>N</CantidadeNCFAnulados>
      <FechaHoraAnulacioneNCF>dd-MM-AAAA HH:mm:ss</FechaHoraAnulacioneNCF>
    </Encabezado>
    <DetalleAnulacion>                      <!-- hasta 10 <Anulacion> -->
      <Anulacion>
        <NoLinea>1</NoLinea>
        <TipoeCF>31</TipoeCF>
        <TablaRangoSecuenciasAnuladaseNCF>
          <Secuencias>
            <SecuenciaeNCFDesde>E310000000001</SecuenciaeNCFDesde>
            <SecuenciaeNCFHasta>E310000000005</SecuenciaeNCFHasta>
          </Secuencias>
        </TablaRangoSecuenciasAnuladaseNCF>
        <CantidadeNCFAnulados>5</CantidadeNCFAnulados>
      </Anulacion>
    </DetalleAnulacion>
  </ANECF>

Detalles del XSD "ANECF v.1.0":
- Elemento raíz: `ANECF` (confirmado por el XSD oficial).
- `Version` = "1.0" (enumeración exacta del XSD).
- `SecuenciaeNCFDesde`/`SecuenciaeNCFHasta` van dentro de `<Secuencias>`
  (el XSD permite hasta 10000 bloques <Secuencias> por <Anulacion>).
- Tras <DetalleAnulacion> el XSD declara un <xs:any processContents="skip">
  (slot del <Signature> XMLDSIG que añade `ecf_signing.sign_ecf`).

Este XML se firma con `ecf_signing.sign_ecf(..., inject_fecha_hora_firma=False)`
(el bloque Encabezado ya lleva su propia fecha en FechaHoraAnulacioneNCF).
"""
from __future__ import annotations
from dataclasses import dataclass, field

from lxml import etree

from .exceptions import ECFMissingFieldError

# Nombre del elemento raíz — confirmado por el XSD oficial "ANECF v.1.0".
ANULACION_ROOT_ELEMENT = "ANECF"

# Tipos de e-NCF anulables vía este servicio (según catálogo DGII).
TIPOS_ANULABLES = {31, 32, 33, 34, 41, 43, 44, 45, 47}

MAX_ANULACIONES = 10


@dataclass
class RangoAnulacion:
    """Un rango de e-NCF consecutivos a anular.

    secuencia_desde / secuencia_hasta: e-NCF completo de 13 chars,
    formato `E` + tipo(2 dígitos) + secuencia(10 dígitos).
    """
    no_linea: int
    tipo_ecf: int
    secuencia_desde: str
    secuencia_hasta: str
    cantidad: int | None = None   # si None, se calcula como hasta - desde + 1


@dataclass
class SolicitudAnulacion:
    """Solicitud completa de anulación de rangos de e-NCF."""
    rnc_emisor: str
    fecha_hora_anulacion: str       # dd-MM-AAAA HH:mm:ss
    anulaciones: list[RangoAnulacion] = field(default_factory=list)


def _formatear_encf(tipo_ecf: int, numero: str | int) -> str:
    """Devuelve el e-NCF de 13 chars: E + tipo(2) + secuencia(10)."""
    numero_int = int(numero)
    if not (1 <= numero_int <= 9999999999):
        raise ECFMissingFieldError(
            f"Secuencia fuera de rango (1..9999999999): {numero}"
        )
    return f"E{tipo_ecf}{numero_int:010d}"


def _normalizar_encf(tipo_ecf: int, encf: str) -> str:
    """Acepta un e-NCF completo (13 chars) o solo el número de secuencia.

    Si es solo número, lo formatea con el tipo indicado.
    """
    encf = str(encf).strip()
    if len(encf) == 13 and encf.startswith("E"):
        tipo = int(encf[1:3])
        if tipo != tipo_ecf:
            raise ECFMissingFieldError(
                f"e-NCF {encf} no corresponde al tipo {tipo_ecf}."
            )
        return encf
    return _formatear_encf(tipo_ecf, encf)


def _cantidad_de(anulacion: RangoAnulacion) -> int:
    """Cantidad de e-NCF en el rango (hasta - desde + 1)."""
    desde = int(anulacion.secuencia_desde[3:])
    hasta = int(anulacion.secuencia_hasta[3:])
    return hasta - desde + 1


def _validate(anulaciones: list[RangoAnulacion]) -> None:
    if len(anulaciones) > MAX_ANULACIONES:
        raise ECFMissingFieldError(
            f"Máximo {MAX_ANULACIONES} rangos por solicitud; recibió {len(anulaciones)}."
        )
    if not anulaciones:
        raise ECFMissingFieldError("La solicitud debe incluir al menos un rango.")

    for a in anulaciones:
        if a.tipo_ecf not in TIPOS_ANULABLES:
            raise ECFMissingFieldError(f"Tipo e-CF no anulable: {a.tipo_ecf}")
        desde = _normalizar_encf(a.tipo_ecf, a.secuencia_desde)
        hasta = _normalizar_encf(a.tipo_ecf, a.secuencia_hasta)
        a.secuencia_desde = desde
        a.secuencia_hasta = hasta
        if int(desde[3:]) > int(hasta[3:]):
            raise ECFMissingFieldError(
                f"Rango inválido: desde {desde} es mayor que hasta {hasta}."
            )
        cantidad = a.cantidad if a.cantidad is not None else _cantidad_de(a)
        if cantidad != _cantidad_de(a):
            raise ECFMissingFieldError(
                f"CantidadeNCFAnulados {cantidad} no coincide con el rango "
                f"{desde}-{hasta} ({_cantidad_de(a)} e-NCF)."
            )
        a.cantidad = cantidad


def build_solicitud_anulacion_xml(solicitud: SolicitudAnulacion) -> etree._Element:
    """Construye el árbol lxml de la Solicitud de Anulación de Rangos.

    Raises:
        ECFMissingFieldError: Si la solicitud no pasa la validación.
    """
    _validate(solicitud.anulaciones)

    root = etree.Element(ANULACION_ROOT_ELEMENT)
    enc = etree.SubElement(root, "Encabezado")
    etree.SubElement(enc, "Version").text = "1.0"
    etree.SubElement(enc, "RncEmisor").text = solicitud.rnc_emisor
    total = sum(a.cantidad for a in solicitud.anulaciones)
    etree.SubElement(enc, "CantidadeNCFAnulados").text = str(total)
    etree.SubElement(enc, "FechaHoraAnulacioneNCF").text = (
        solicitud.fecha_hora_anulacion
    )

    detalle = etree.SubElement(root, "DetalleAnulacion")
    for a in solicitud.anulaciones:
        anul = etree.SubElement(detalle, "Anulacion")
        etree.SubElement(anul, "NoLinea").text = str(a.no_linea)
        etree.SubElement(anul, "TipoeCF").text = str(a.tipo_ecf)
        tabla = etree.SubElement(anul, "TablaRangoSecuenciasAnuladaseNCF")
        secuencias = etree.SubElement(tabla, "Secuencias")
        etree.SubElement(secuencias, "SecuenciaeNCFDesde").text = a.secuencia_desde
        etree.SubElement(secuencias, "SecuenciaeNCFHasta").text = a.secuencia_hasta
        etree.SubElement(anul, "CantidadeNCFAnulados").text = str(a.cantidad)

    return root


def solicitud_anulacion_to_xml(solicitud: SolicitudAnulacion) -> bytes:
    """Construye y serializa la solicitud de anulación. Devuelve XML en bytes.

    Valida el resultado contra el XSD oficial ANECF v.1.0 antes de
    serializar (lanza ECFValidationError si no cumple el esquema).

    El resultado NO está firmado; firmar con
    `ecf_signing.sign_ecf(xml_bytes, p12, password, inject_fecha_hora_firma=False)`.
    """
    from .validator import validate_anulacion

    root = build_solicitud_anulacion_xml(solicitud)
    validate_anulacion(root)
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8")


__all__ = [
    "SolicitudAnulacion",
    "RangoAnulacion",
    "build_solicitud_anulacion_xml",
    "solicitud_anulacion_to_xml",
    "ANULACION_ROOT_ELEMENT",
]


__all__ = [
    "SolicitudAnulacion",
    "RangoAnulacion",
    "build_solicitud_anulacion_xml",
    "solicitud_anulacion_to_xml",
]
