"""
Validadores de campos DGII para e-CF: RNC, cédula, e-NCF, fechas y códigos DMS.

Fuentes:
  - RNC: DGII, algoritmo módulo-11 para 9 dígitos (personas jurídicas).
  - Cédula: JCE / Resolución 01-2007, módulo-10 con pesos alternados (11 dígitos).
  - e-NCF: formato DGII `E` + tipo (2 dígitos) + secuencia (10 dígitos) → 13 chars.
  - Código DMS (Municipio/Provincia del Emisor): enumeración del XSD oficial.
"""
import re
from datetime import datetime

_RNC_9_WEIGHTS = [7, 9, 8, 6, 5, 4, 3, 2]
_CEDULA_WEIGHTS = [1, 2, 1, 2, 1, 2, 1, 2, 1, 2]


def _validar_rnc_9(digits: list[int]) -> bool:
    suma = sum(d * w for d, w in zip(digits[:8], _RNC_9_WEIGHTS))
    resto = suma % 11
    check = (10 - resto) % 9 + 1
    return check == digits[8]


def _validar_cedula_11(digits: list[int]) -> bool:
    suma = 0
    for d, w in zip(digits[:10], _CEDULA_WEIGHTS):
        product = d * w
        if product >= 10:
            product -= 9
        suma += product
    check = (10 - (suma % 10)) % 10
    return check == digits[10]


def validar_rnc(rnc) -> bool:
    """Valida un RNC empresarial (9 dígitos, módulo 11) o cédula (11 dígitos).

    Acepta guiones ('1-30-02350-0'). Retorna True si es válido.
    """
    if not isinstance(rnc, str):
        return False
    rnc = rnc.replace("-", "").strip()
    if not rnc.isdigit():
        return False
    digits = [int(d) for d in rnc]
    if len(digits) == 9:
        return _validar_rnc_9(digits)
    if len(digits) == 11:
        return _validar_cedula_11(digits)
    return False


def validar_encf(encf, tipo: int | None = None) -> bool:
    """Valida el formato del e-NCF: `E` + tipo (2 dígitos) + secuencia (10).

    Si se pasa `tipo`, también verifica que el tipo del e-NCF coincida
    con el tipo de documento del e-CF (evita rechazo por inconsistencia).
    """
    if not isinstance(encf, str):
        return False
    encf = encf.strip()
    if not re.fullmatch(r"E\d{12}", encf):
        return False
    if tipo is not None:
        if encf[1:3] != f"{tipo:02d}":
            return False
    return True


def validar_fecha_dd_mm_yyyy(fecha) -> bool:
    """Valida una fecha en formato DD-MM-YYYY (el que exige la DGII)."""
    if not isinstance(fecha, str):
        return False
    try:
        datetime.strptime(fecha.strip(), "%d-%m-%Y")
    except ValueError:
        return False
    return True


def validar_codigo_dms(valor) -> bool:
    """Valida un código DMS de 6 dígitos (Municipio/Provincia) según el XSD.

    Acepta None/vacío (el campo es opcional en el XSD).
    """
    if valor is None or str(valor).strip() == "":
        return True
    from .dms_catalog import es_codigo_dms
    return es_codigo_dms(valor)


__all__ = [
    "validar_rnc",
    "validar_encf",
    "validar_fecha_dd_mm_yyyy",
    "validar_codigo_dms",
]
