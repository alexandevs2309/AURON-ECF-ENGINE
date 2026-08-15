"""
Catálogo de códigos DMS (Distrito/Municipio/Sección) de la DGII.

Se extrae de la enumeración `ProvinciaMunicipioType` de los XSD oficiales
(e-CF 31/32/33/34 v.1.0.xsd). Son códigos de 6 dígitos donde:
  - `XX0000` = provincia
  - `XXXX00` = municipio
  - `XXXXXX` = sección municipal (municipio completo)

El XSD usa esta misma enumeración para `Emisor/Municipio` y
`Emisor/Provincia`, así que un valor solo se acepta si está en el catálogo
(no se admiten nombres en texto libre; eso provocaría un rechazo local en la
validación XSD, previo al envío a la DGII).
"""
import os
import re
from functools import lru_cache

_XSD_DIR = os.path.join(os.path.dirname(__file__), "..", "xsd")
_XSD_FILES = [f"e-CF {tipo} v.1.0.xsd" for tipo in (31, 32, 33, 34)]

_ENUM_RE = re.compile(
    r'<xs:simpleType name="ProvinciaMunicipioType">(.*?)</xs:simpleType>',
    re.S,
)
_VALOR_RE = re.compile(r'<xs:enumeration value\s*=\s*"([^"]+)"')


@lru_cache(maxsize=1)
def codigos_dms() -> frozenset[str]:
    """Conjunto de códigos DMS válidos según los XSD oficiales de la DGII."""
    valores: set[str] = set()
    for fname in _XSD_FILES:
        path = os.path.join(_XSD_DIR, fname)
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as f:
            contenido = f.read()
        m = _ENUM_RE.search(contenido)
        if not m:
            continue
        valores.update(_VALOR_RE.findall(m.group(1)))
    return frozenset(valores)


def es_codigo_dms(valor: str | None) -> bool:
    """True si `valor` es None/vacío (opcional) o está en el catálogo DMS."""
    if valor is None or str(valor).strip() == "":
        return True
    return str(valor).strip() in codigos_dms()


__all__ = ["codigos_dms", "es_codigo_dms"]
