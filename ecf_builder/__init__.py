from lxml import etree
from .builder import (
    build_ecf31, build_ecf32, build_ecf33, build_ecf34, build_ecf41, build_ecf43, build_ecf44, build_ecf45,
    build_ecf46, build_ecf47,
)
from .validator import validate, validate_anulacion
from .fiscal import (
    ITBIS_RATE, PROPINA_LEGAL_RATE,
    calcular_total_itbis, calcular_propina_legal, validar_totales,
    validar_totales_gastos_menores,
    to_decimal, redondear2, fmt,
)
from .validators import validar_rnc, validar_encf, validar_fecha_dd_mm_yyyy
from .models import ECF31, ECF32, ECF33, ECF34, ECF41, ECF43, ECF44, ECF45, IdDoc44, Comprador44, Item44, Transporte, ImpuestoAdicionalItem, IdDoc45, Comprador45, Item45, ECF46, IdDoc46, Comprador46, Item46, Transporte46, InformacionesAdicionales, Mineria, ECF47, IdDoc47, Comprador47, Item47, Transporte47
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
from .aprobacion import (
    build_acecf_xml,
    acecf_to_xml,
    AprobacionComercial,
)
from .resumen_consumo import (
    build_rfce_xml,
    rfce_to_xml,
    codigo_seguridad_cf,
    resumen_de_ecf32,
    ResumenFacturaConsumo,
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


def ecf41_to_xml(doc: ECF41, *, skip_validation: bool = False) -> bytes:
    """Construye y valida un e-CF tipo 41 (Comprobante de Compras). Devuelve XML en bytes."""
    root = build_ecf41(doc)
    if not skip_validation:
        validate(root, 41)
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8")


def ecf43_to_xml(doc: ECF43, *, skip_validation: bool = False) -> bytes:
    """Construye y valida un e-CF tipo 43 (Gastos Menores). Devuelve XML en bytes."""
    root = build_ecf43(doc)
    if not skip_validation:
        validate(root, 43)
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8")


def ecf44_to_xml(doc: ECF44, *, skip_validation: bool = False) -> bytes:
    """Construye y valida un e-CF tipo 44 (Regímenes Especiales). Devuelve XML en bytes."""
    root = build_ecf44(doc)
    if not skip_validation:
        validate(root, 44)
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8")


def ecf45_to_xml(doc: ECF45, *, skip_validation: bool = False) -> bytes:
    """Construye y valida un e-CF tipo 45 (Gubernamental). Devuelve XML en bytes."""
    root = build_ecf45(doc)
    if not skip_validation:
        validate(root, 45)
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8")


def ecf46_to_xml(doc: ECF46, *, skip_validation: bool = False) -> bytes:
    """Construye y valida un e-CF tipo 46 (Exportaciones). Devuelve XML en bytes."""
    root = build_ecf46(doc)
    if not skip_validation:
        validate(root, 46)
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8")


def ecf47_to_xml(doc: ECF47, *, skip_validation: bool = False) -> bytes:
    """Construye y valida un e-CF tipo 47 (Pagos al Exterior). Devuelve XML en bytes."""
    root = build_ecf47(doc)
    if not skip_validation:
        validate(root, 47)
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8")


def solicitud_anulacion_xml(solicitud: SolicitudAnulacion) -> bytes:
    """Construye y serializa una Solicitud de Anulación de Rangos. XML sin firmar."""
    return solicitud_anulacion_to_xml(solicitud)


def acuse_recibo_xml(acuse: AcuseRecibo) -> bytes:
    """Construye y serializa un Acuse de Recibo (ARECF). XML sin firmar."""
    return acuse_to_xml(acuse)


def aprobacion_comercial_xml(aprobacion: AprobacionComercial) -> bytes:
    """Construye y serializa una Aprobación Comercial (ACECF). XML sin firmar."""
    return acecf_to_xml(aprobacion)


def rfce_xml(resumen: ResumenFacturaConsumo) -> bytes:
    """Construye y serializa un Resumen de Factura de Consumo (RFCE). XML sin firmar."""
    return rfce_to_xml(resumen)


__all__ = [
    "ecf31_to_xml", "ecf32_to_xml", "ecf33_to_xml", "ecf34_to_xml", "ecf41_to_xml",
    "ecf43_to_xml", "ecf44_to_xml", "ecf45_to_xml",
    "ecf46_to_xml", "ecf47_to_xml",
    "solicitud_anulacion_xml", "acuse_recibo_xml", "aprobacion_comercial_xml", "rfce_xml",
    "ECF31", "ECF32", "ECF33", "ECF34", "ECF41", "ECF43", "ECF44", "ECF45",
    "IdDoc44", "Comprador44", "Item44", "Transporte", "ImpuestoAdicionalItem",
    "IdDoc45", "Comprador45", "Item45",
    "ECF46", "IdDoc46", "Comprador46", "Item46", "Transporte46",
    "InformacionesAdicionales", "Mineria",
    "ECF47", "IdDoc47", "Comprador47", "Item47", "Transporte47",
    "SolicitudAnulacion", "RangoAnulacion", "AcuseRecibo", "AprobacionComercial",
    "ResumenFacturaConsumo",
    "ECFBuilderError", "ECFValidationError", "ECFMissingFieldError",
    "validate", "validate_anulacion", "validate_arecf", "validate_acecf", "validate_rfce",
    "codigo_seguridad_cf", "resumen_de_ecf32",
    "ITBIS_RATE", "PROPINA_LEGAL_RATE",
    "calcular_total_itbis", "calcular_propina_legal", "validar_totales",
    "validar_totales_gastos_menores",
    "to_decimal", "redondear2", "fmt",
    "validar_rnc", "validar_encf", "validar_fecha_dd_mm_yyyy",
]
