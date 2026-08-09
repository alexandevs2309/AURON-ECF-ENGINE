"""
Cálculo fiscal República Dominicana para e-CF.

Reglas DGII:
- ITBIS: 18% sobre el monto gravado (bienes y servicios gravados).
- Propina Legal (restaurantes): 10% sobre el subtotal.
- ITBIS y Propina NO se cobran sobre sí mismos (son sobre subtotal base).
- Total = MontoGravadoTotal + MontoExento + TotalITBIS + MontoImpuestoAdicional.

IndicadorMontoGravado:
- 0 / ausente: los montos de items NO incluyen ITBIS → ITBIS = gravado * 18%.
- 1: los montos de items INCLUYEN ITBIS (precios todo-incluido, común en
  retail/RD) → ITBIS = gravado * 18 / 118.

Tolerancia de ±0.02 en validaciones por acumulación de redondeos.
"""
from decimal import Decimal, ROUND_HALF_UP

ITBIS_RATE = Decimal("0.18")
PROPINA_LEGAL_RATE = Decimal("0.10")
TOLERANCIA = Decimal("0.02")


def to_decimal(value) -> Decimal | None:
    """Convierte a Decimal de 2 decimales; None si está vacío/no es numérico."""
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value))
    except (ValueError, ArithmeticError):
        return None


def redondear2(value: Decimal) -> Decimal:
    """Redondea a 2 decimales (regla DGII: montos en Decimal18)."""
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def fmt(value: Decimal) -> str:
    """Formatea un Decimal a string con 2 decimales ('1234.50')."""
    return f"{redondear2(value):.2f}"


def calcular_total_itbis(monto_gravado, indicador_monto_gravado) -> Decimal | None:
    """ITBIS a pagar sobre el monto gravado.

    Si indicador_monto_gravado == 1, el monto incluye ITBIS → tasa 18/118.
    En cualquier otro caso, ITBIS = monto * 18%.
    """
    gravado = to_decimal(monto_gravado)
    if gravado is None:
        return None
    if indicador_monto_gravado == 1:
        return redondear2(gravado * ITBIS_RATE / (Decimal("1") + ITBIS_RATE))
    return redondear2(gravado * ITBIS_RATE)


def validar_totales(
    *,
    monto_total,
    monto_gravado_total=None,
    monto_exento=None,
    total_itbis=None,
    monto_impuesto_adicional=None,
    valor_pagar=None,
    indicador_monto_gravado=None,
) -> None:
    """Valida la coherencia aritmética del bloque Totales ante la DGII.

    Lanza ValueError con el detalle si hay inconsistencia. Reglas:
    1. TotalITBIS debe ser gravado * 18% (o * 18/118 si IndicadorMontoGravado=1).
    2. MontoTotal = MontoGravadoTotal + MontoExento + TotalITBIS + ImpuestoAdicional.
    3. ValorPagar debe ser igual a MontoTotal.

    Solo valida los campos presentes (no fuerza campos opcionales).
    """
    monto_total_dec = to_decimal(monto_total)
    gravado = to_decimal(monto_gravado_total)
    exento = to_decimal(monto_exento)
    itbis = to_decimal(total_itbis)
    adicional = to_decimal(monto_impuesto_adicional)
    valor = to_decimal(valor_pagar)

    if gravado is not None and itbis is not None:
        esperado = calcular_total_itbis(gravado, indicador_monto_gravado)
        if esperado is not None and abs(itbis - esperado) > TOLERANCIA:
            raise ValueError(
                f"TotalITBIS ({itbis}) inconsistente con MontoGravadoTotal ({gravado}) "
                f"y IndicadorMontoGravado={indicador_monto_gravado}; se esperaba {esperado}."
            )

    if monto_total_dec is not None and gravado is not None:
        esperado_total = gravado + (exento or Decimal("0"))
        if itbis is not None:
            esperado_total += itbis
        if adicional is not None:
            esperado_total += adicional
        if abs(monto_total_dec - esperado_total) > TOLERANCIA:
            raise ValueError(
                f"MontoTotal ({monto_total_dec}) inconsistente con la suma "
                f"MontoGravadoTotal + MontoExento + TotalITBIS + MontoImpuestoAdicional "
                f"({esperado_total})."
            )

    if valor is not None and monto_total_dec is not None:
        if abs(valor - monto_total_dec) > TOLERANCIA:
            raise ValueError(
                f"ValorPagar ({valor}) debe ser igual a MontoTotal ({monto_total_dec})."
            )


def calcular_propina_legal(subtotal) -> Decimal:
    """Propina Legal (10%) sobre el subtotal base."""
    base = to_decimal(subtotal)
    if base is None:
        raise ValueError("Subtotal inválido para calcular Propina Legal.")
    return redondear2(base * PROPINA_LEGAL_RATE)
