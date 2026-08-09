from lxml import etree
from .builder import build_ecf31, build_ecf32, build_ecf33, build_ecf34
from .validator import validate, validate_anulacion
from .fiscal import (
    ITBIS_RATE, PROPINA_LEGAL_RATE,
    calcular_total_itbis, calcular_propina_legal, validar_totales,
    to_decimal, redondear2, fmt,
)
from .validators import validar_rnc, validar_encf, validar_fecha_dd_mm_yyyy
from .models import ECF31, ECF32, ECF33, ECF34
from .anulacion import (
    build_solicitud_anulacion_xml,
    solicitud_anulacion_to_xml,
    SolicitudAnulacion,
    RangoAnulacion,
)
from .acuse import (
    build_acuse_xml,
    acuse_to_xml,
    AcuseRecibo,
)
from .exceptions import ECFBuilderError, ECFValidationError, ECFMissingFieldError


def ecf31_to_xml(doc: ECF31, *, skip_validation: bool = False) -> bytes:
    """Construye y valida un e-CF tipo 31. Devuelve XML en bytes."""
    root = build_ecf31(doc)
    if not skip_validation:
        validate(root, 31)
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8")


def ecf32_to_xml(doc: ECF32, *, skip_validation: bool = False) -> bytes:
    """Construye y valida un e-CF tipo 32. Devuelve XML en bytes."""
    root = build_ecf32(doc)
    if not skip_validation:
        validate(root, 32)
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8")


def ecf33_to_xml(doc: ECF33, *, skip_validation: bool = False) -> bytes:
    """Construye y valida un e-CF tipo 33 (Nota de Débito). Devuelve XML en bytes."""
    root = build_ecf33(doc)
    if not skip_validation:
        validate(root, 33)
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8")


def ecf34_to_xml(doc: ECF34, *, skip_validation: bool = False) -> bytes:
    """Construye y valida un e-CF tipo 34 (Nota de Crédito). Devuelve XML en bytes."""
    root = build_ecf34(doc)
    if not skip_validation:
        validate(root, 34)
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8")


def solicitud_anulacion_xml(solicitud: SolicitudAnulacion) -> bytes:
    """Construye y serializa una Solicitud de Anulación de Rangos. XML sin firmar."""
    return solicitud_anulacion_to_xml(solicitud)


def acuse_recibo_xml(acuse: AcuseRecibo) -> bytes:
    """Construye y serializa un Acuse de Recibo (ARECF). XML sin firmar."""
    return acuse_to_xml(acuse)


__all__ = [
    "ecf31_to_xml", "ecf32_to_xml", "ecf33_to_xml", "ecf34_to_xml",
    "solicitud_anulacion_xml", "acuse_recibo_xml",
    "ECF31", "ECF32", "ECF33", "ECF34",
    "SolicitudAnulacion", "RangoAnulacion", "AcuseRecibo",
    "ECFBuilderError", "ECFValidationError", "ECFMissingFieldError",
    "validate", "validate_anulacion",
    "ITBIS_RATE", "PROPINA_LEGAL_RATE",
    "calcular_total_itbis", "calcular_propina_legal", "validar_totales",
    "to_decimal", "redondear2", "fmt",
    "validar_rnc", "validar_encf", "validar_fecha_dd_mm_yyyy",
]
