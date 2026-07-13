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
    for any_el in tree.iter(f"{{{ns_xs}}}any"):
        parent = any_el.getparent()
        if parent is not None and etree.QName(parent).localname == "sequence":
            grandparent = parent.getparent()
            if grandparent is not None and etree.QName(grandparent).localname == "complexType":
                ggp = grandparent.getparent()
                if ggp is not None and ggp.get("name") == "ECF":
                    any_el.set("minOccurs", "0")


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
