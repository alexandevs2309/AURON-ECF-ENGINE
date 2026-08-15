"""
Validación de un elemento lxml contra el XSD oficial de la DGII.
Los XSD se cargan una sola vez por tipo y se cachean en memoria.

Nota: los XSD de la DGII incluyen <xs:any minOccurs="1"/> al final del
elemento ECF para el slot de <Signature>. Como el builder genera XML
sin firmar, modificamos esa restricción a minOccurs="0" en memoria
antes de validar.
"""
import copy
import os
from functools import lru_cache
from lxml import etree
from .exceptions import ECFValidationError

_XSD_DIR = os.path.join(os.path.dirname(__file__), "..", "xsd")


@lru_cache(maxsize=None)
def _schema(tipo: int) -> etree.XMLSchema:
    path = os.path.join(_XSD_DIR, f"e-CF {tipo} v.1.0.xsd")
    if not os.path.exists(path):
        raise FileNotFoundError(f"XSD no encontrado: {path}")
    with open(path, "rb") as f:
        tree = etree.parse(f)

    _relax_signature_slot(tree)
    return etree.XMLSchema(tree)


def _relax_signature_slot(tree: etree._ElementTree) -> None:
    """Hace opcional el <xs:any> (slot de Signature) en el XSD."""
    ns_xs = "http://www.w3.org/2001/XMLSchema"
    root_el = tree.getroot()
    for any_el in tree.iter(f"{{{ns_xs}}}any"):
        parent = any_el.getparent()
        if parent is None or etree.QName(parent).localname != "sequence":
            continue
        ct = parent.getparent()
        if ct is None or etree.QName(ct).localname != "complexType":
            continue
        elem = ct.getparent()
        if (
            elem is not None
            and etree.QName(elem).localname == "element"
            and elem.getparent() is root_el
        ):
            any_el.set("minOccurs", "0")


@lru_cache(maxsize=None)
def _schema_anulacion() -> etree.XMLSchema:
    """XSD oficial ANECF v.1.0 (anulación de rangos), con slot de firma opcional."""
    path = os.path.join(_XSD_DIR, "ANECF v.1.0.xsd")
    if not os.path.exists(path):
        raise FileNotFoundError(f"XSD no encontrado: {path}")
    with open(path, "rb") as f:
        tree = etree.parse(f)
    _relax_signature_slot(tree)
    return etree.XMLSchema(tree)


@lru_cache(maxsize=None)
def _schema_acuse() -> etree.XMLSchema:
    """XSD oficial ARECF v1.0 (Acuse de Recibo).

    El slot <xs:any processContents="skip"/> ya viene con minOccurs="0" en el
    oficial, por lo que no requiere relajación.
    """
    path = os.path.join(_XSD_DIR, "ARECF v1.0.xsd")
    if not os.path.exists(path):
        raise FileNotFoundError(f"XSD no encontrado: {path}")
    with open(path, "rb") as f:
        tree = etree.parse(f)
    _relax_signature_slot(tree)
    return etree.XMLSchema(tree)


@lru_cache(maxsize=None)
def _schema_acecf() -> etree.XMLSchema:
    """XSD oficial ACECF v.1.0 (Aprobación Comercial).

    El slot <xs:any processContents="skip"/> ya viene con minOccurs="0" en el
    oficial (local parcheado en regex, ver xsd/patches.json).
    """
    path = os.path.join(_XSD_DIR, "ACECF v.1.0.xsd")
    if not os.path.exists(path):
        raise FileNotFoundError(f"XSD no encontrado: {path}")
    with open(path, "rb") as f:
        tree = etree.parse(f)
    _relax_signature_slot(tree)
    return etree.XMLSchema(tree)


@lru_cache(maxsize=None)
def _schema_rfce() -> etree.XMLSchema:
    """XSD oficial RFCE 32 v.1.0 (Resumen Factura de Consumo < DOP 250 mil).

    El slot <xs:any processContents="skip"/> (Signature) se relaja a opcional
    para poder validar el XML sin firmar.
    """
    path = os.path.join(_XSD_DIR, "RFCE 32 v.1.0.xsd")
    if not os.path.exists(path):
        raise FileNotFoundError(f"XSD no encontrado: {path}")
    with open(path, "rb") as f:
        tree = etree.parse(f)
    _relax_signature_slot(tree)
    return etree.XMLSchema(tree)


def validate(root: etree._Element, tipo: int) -> None:
    """
    Valida root contra el XSD del tipo indicado.
    Lanza ECFValidationError con el primer error si no es válido.
    """
    schema = _schema(tipo)
    if not schema.validate(root):
        errors = schema.error_log
        msg = errors[0].message if errors else "Error de validación XSD desconocido."
        raise ECFValidationError(msg)


def validate_anulacion(root: etree._Element) -> None:
    """Valida un <ANECF> contra el XSD oficial ANECF v.1.0."""
    schema = _schema_anulacion()
    if not schema.validate(root):
        errors = schema.error_log
        msg = errors[0].message if errors else "Error de validación XSD desconocido."
        raise ECFValidationError(msg)


def validate_arecf(root: etree._Element) -> None:
    """Valida un <ARECF> contra el XSD oficial ARECF v1.0."""
    schema = _schema_acuse()
    if not schema.validate(root):
        errors = schema.error_log
        msg = errors[0].message if errors else "Error de validación XSD desconocido."
        raise ECFValidationError(msg)


def validate_acecf(root: etree._Element) -> None:
    """Valida un <ACECF> contra el XSD oficial ACECF v.1.0."""
    schema = _schema_acecf()
    if not schema.validate(root):
        errors = schema.error_log
        msg = errors[0].message if errors else "Error de validación XSD desconocido."
        raise ECFValidationError(msg)


def validate_rfce(root: etree._Element) -> None:
    """Valida un <RFCE> contra el XSD oficial RFCE 32 v.1.0."""
    schema = _schema_rfce()
    if not schema.validate(root):
        errors = schema.error_log
        msg = errors[0].message if errors else "Error de validación XSD desconocido."
        raise ECFValidationError(msg)


__all__ = [
    "validate",
    "validate_anulacion",
    "validate_arecf",
    "validate_acecf",
    "validate_rfce",
]
