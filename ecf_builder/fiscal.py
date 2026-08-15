"""
Cálculo fiscal República Dominicana para e-CF.

Reglas DGII:
- ITBIS: 18% sobre el monto gravado (bienes y servicios gravados).
- Propina Legal (restaurantes): 10% sobre el subtotal.
- ITBIS y Propina NO se cobran sobre sí mismos (son sobre subtotal base).
- Total = MontoGravadoTotal + MontoExento + TotalITBIS + MontoImpuestoAdicional.

IndicadorMontoGravado (spec DGII "Monto Gravado ITBIS Tasa 1"):
- 0 / ausente: los montos de items NO incluyen ITBIS → ITBIS = gravado * 18%.
- 1: los montos de items INCLUYEN ITBIS (precios todo-incluido). El campo
  MontoGravadoTotal debe reportarse como base NETA (dividida entre 1+tasa),
  por lo que el ITBIS también se calcula como gravado * 18%. Ej. base 1000.00
  con ITBIS incluido → MontoGravadoTotal=847.46, TotalITBIS=152.54,
  MontoTotal=1000.00.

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
    """ITBIS sobre un monto, según como esté expresado el monto.

    - indicador_monto_gravado == 1: el monto es BRUTO (incluye ITBIS) → extrae
      el ITBIS contenido con tasa 18/118. Útil para derivar el ITBIS de un
      precio todo-incluido, NO para validar Totales (ver validar_totales).
    - En cualquier otro caso: el monto es base → ITBIS = monto * 18%.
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
    1. TotalITBIS debe ser MontoGravadoTotal * 18%. MontoGravadoTotal se
       reporta SIEMPRE como base: si IndicadorMontoGravado=1 los montos de
       items incluyen ITBIS y el monto gravado a reportar ya debe venir
       dividido entre (1+tasa) (spec DGII "Monto Gravado ITBIS Tasa 1").
    2. MontoTotal = MontoGravadoTotal + MontoExento + TotalITBIS +
       ImpuestoAdicional, vigente también con IndicadorMontoGravado=1
       (spec DGII "Monto Total").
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
        esperado = redondear2(gravado * ITBIS_RATE)
        if abs(itbis - esperado) > TOLERANCIA:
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


def validar_totales_gastos_menores(
    *,
    monto_total,
    monto_exento=None,
    monto_periodo=None,
    saldo_anterior=None,
    monto_avance_pago=None,
    valor_pagar=None,
) -> None:
    """Valida la coherencia aritmética del bloque Totales del e-CF 43
    (Gastos Menores Electrónico), exclusivo para tipo 43.

    NO modifica validar_totales(): el 43 no tiene MontoGravadoTotal/ITBIS y
    la DGII define otras reglas (Descripción Técnica, Formato 2):

    1. Campo 110 (MontoTotal) = MontoGravadoTotal + MontoExento + TotalITBIS +
       ImpuestoAdicional. Para 43, sin gravado/ITBIS/adicional →
       MontoTotal = MontoExento.
    2. Campo 112 (MontoPeriodo) = MontoTotal + MontoNoFacturable. El campo 111
       (MontoNoFacturable) es 0 para 43 → MontoPeriodo = MontoTotal.
    3. Campo 115 (ValorPagar) = MontoTotal - MontoAvancePago ± SaldoAnterior.
       (A diferencia de 31-41, donde ValorPagar = MontoTotal.)

    Solo valida los campos presentes (no fuerza campos opcionales).
    Lanza ValueError con el detalle si hay inconsistencia.
    """
    monto_total_dec = to_decimal(monto_total)
    exento = to_decimal(monto_exento)
    periodo = to_decimal(monto_periodo)
    saldo = to_decimal(saldo_anterior)
    avance = to_decimal(monto_avance_pago)
    valor = to_decimal(valor_pagar)

    if monto_total_dec is not None and exento is not None:
        if abs(monto_total_dec - exento) > TOLERANCIA:
            raise ValueError(
                f"MontoTotal ({monto_total_dec}) debe ser igual a MontoExento ({exento}) "
                f"en un e-CF 43 (no hay gravado ni ITBIS; campo 110 DGII)."
            )

    if periodo is not None and monto_total_dec is not None:
        if abs(periodo - monto_total_dec) > TOLERANCIA:
            raise ValueError(
                f"MontoPeriodo ({periodo}) debe ser igual a MontoTotal ({monto_total_dec}) "
                f"en un e-CF 43 (MontoNoFacturable = 0; campo 112 DGII)."
            )

    if valor is not None and monto_total_dec is not None:
        esperado = monto_total_dec - (avance or Decimal("0")) + (saldo or Decimal("0"))
        if abs(valor - esperado) > TOLERANCIA:
            raise ValueError(
                f"ValorPagar ({valor}) debe ser igual a MontoTotal - MontoAvancePago ± "
                f"SaldoAnterior = {esperado} (campo 115 DGII)."
            )


__all__ = [
    "ITBIS_RATE",
    "PROPINA_LEGAL_RATE",
    "TOLERANCIA",
    "to_decimal",
    "redondear2",
    "fmt",
    "calcular_total_itbis",
    "calcular_propina_legal",
    "validar_totales",
    "validar_totales_gastos_menores",
]
