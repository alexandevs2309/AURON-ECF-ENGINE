"""Regresión fiscal e-CF conforme a la especificación oficial DGII.

Contrato aritmético del bloque Totales (todos los tipos 31-41):

- `MontoGravadoTotal` siempre se reporta como base (neto). Si
  `IndicadorMontoGravado=1` los montos de ítems incluyen ITBIS, por lo que el
  monto gravado a reportar debe dividirse entre (1+tasa): 1000.00/1.18 = 847.46
  (spec: MontoGravadoI1, "Si el indicador monto gravado es =1, se debe dividir
  la suma de valores del monto ítem ... entre (1+tasa ITBIS)").
- `TotalITBIS` = `MontoGravadoTotal` x 18% (spec: TotalITBIS Tasa1 = Monto
  Gravado ITBIS tasa1 * tasa).
- `MontoTotal` = `MontoGravadoTotal` + `MontoExento` + `TotalITBIS` +
  `MontoImpuestoAdicional` (spec: MontoTotal, vigente SIEMPRE, incluido IMG=1).

Caso canónico e-CF 41 (IMG=1): base gravada 1000.00 con ITBIS incluido ->
MontoGravadoTotal=847.46, TotalITBIS=152.54, MontoTotal=1000.00 (no 1152.54).
"""
from decimal import Decimal

import pytest

from ecf_builder.fiscal import (
    ITBIS_RATE,
    calcular_total_itbis,
    fmt,
    redondear2,
    validar_totales,
    validar_totales_gastos_menores,
)


def test_derivacion_oficial_itbis_incluido():
    gross = Decimal("1000.00")
    base = redondear2(gross / (Decimal("1") + ITBIS_RATE))
    itbis = redondear2(base * ITBIS_RATE)
    assert base == Decimal("847.46")
    assert itbis == Decimal("152.54")
    assert fmt(base) == "847.46"
    assert fmt(itbis) == "152.54"
    assert base + itbis == Decimal("1000.00")


def test_validar_totales_img1_contrato_oficial_pasa():
    validar_totales(
        monto_total="1000.00",
        monto_gravado_total="847.46",
        total_itbis="152.54",
        indicador_monto_gravado=1,
    )


def test_validar_totales_img1_rechaza_gravado_bruto():
    with pytest.raises(ValueError, match="TotalITBIS"):
        validar_totales(
            monto_total="1000.00",
            monto_gravado_total="1000.00",
            total_itbis="152.54",
            indicador_monto_gravado=1,
        )


def test_validar_totales_img1_rechaza_total_inflado():
    with pytest.raises(ValueError, match="MontoTotal"):
        validar_totales(
            monto_total="1152.54",
            monto_gravado_total="847.46",
            total_itbis="152.54",
            indicador_monto_gravado=1,
        )


def test_validar_totales_img1_con_exento_y_adicional():
    validar_totales(
        monto_total="1120.00",
        monto_gravado_total="847.46",
        monto_exento="100.00",
        total_itbis="152.54",
        monto_impuesto_adicional="20.00",
        indicador_monto_gravado=1,
    )


def test_validar_totales_img0_contrato_31_34_pasa():
    validar_totales(
        monto_total="1180.00",
        monto_gravado_total="1000.00",
        total_itbis="180.00",
        indicador_monto_gravado=0,
    )


def test_validar_totales_img_ausente_equivale_a_img0():
    validar_totales(
        monto_total="1180.00",
        monto_gravado_total="1000.00",
        total_itbis="180.00",
    )


def test_validar_totales_img0_rechaza_itbis_erroneo():
    with pytest.raises(ValueError, match="TotalITBIS"):
        validar_totales(
            monto_total="1179.00",
            monto_gravado_total="1000.00",
            total_itbis="179.00",
            indicador_monto_gravado=0,
        )


def test_validar_totales_rechaza_valor_pagar_inconsistente():
    with pytest.raises(ValueError, match="ValorPagar"):
        validar_totales(
            monto_total="1180.00",
            monto_gravado_total="1000.00",
            total_itbis="180.00",
            valor_pagar="1185.00",
        )


def test_validar_totales_valor_pagar_igual_pasa():
    validar_totales(
        monto_total="1000.00",
        monto_gravado_total="847.46",
        total_itbis="152.54",
        valor_pagar="1000.00",
        indicador_monto_gravado=1,
    )


def test_validar_totales_tolerancia_redondeo():
    validar_totales(
        monto_total="1000.00",
        monto_gravado_total="847.46",
        total_itbis="152.55",
        indicador_monto_gravado=1,
    )


def test_calcular_total_itbis_utilidad_extraccion_gross():
    assert calcular_total_itbis("1000.00", 1) == Decimal("152.54")
    assert calcular_total_itbis("1000.00", 0) == Decimal("180.00")


# ---------------------------------------------------------------------------
# e-CF 43 (Gastos Menores): contrato DGII Formato 2, campos 110/112/115
#
# - MontoTotal (110) = MontoGravadoTotal + MontoExento + TotalITBIS +
#   ImpuestoAdicional → para 43, sin gravado/ITBIS/adicional: = MontoExento.
# - MontoPeriodo (112) = MontoTotal + MontoNoFacturable; MontoNoFacturable=0
#   en 43 → MontoPeriodo = MontoTotal.
# - ValorPagar (115) = MontoTotal - MontoAvancePago ± SaldoAnterior.
# ---------------------------------------------------------------------------

def test_gastos_menores_total_igual_exento_pasa():
    validar_totales_gastos_menores(monto_total="1000.00", monto_exento="1000.00")


def test_gastos_menores_rechaza_total_distinto_de_exento():
    with pytest.raises(ValueError, match="MontoTotal"):
        validar_totales_gastos_menores(monto_total="1050.00", monto_exento="1000.00")


def test_gastos_menores_periodo_igual_total_pasa():
    validar_totales_gastos_menores(
        monto_total="1000.00", monto_exento="1000.00", monto_periodo="1000.00",
    )


def test_gastos_menores_rechaza_periodo_distinto_de_total():
    with pytest.raises(ValueError, match="MontoPeriodo"):
        validar_totales_gastos_menores(
            monto_total="1000.00", monto_exento="1000.00", monto_periodo="1200.00",
        )


def test_gastos_menores_valor_pagar_con_avance_y_saldo_pasa():
    validar_totales_gastos_menores(
        monto_total="1000.00",
        monto_exento="1000.00",
        saldo_anterior="50.00",
        monto_avance_pago="200.00",
        valor_pagar="850.00",
    )


def test_gastos_menores_valor_pagar_saldo_negativo():
    validar_totales_gastos_menores(
        monto_total="1000.00",
        monto_exento="1000.00",
        saldo_anterior="-50.00",
        valor_pagar="950.00",
    )


def test_gastos_menores_rechaza_valor_pagar_inconsistente():
    with pytest.raises(ValueError, match="ValorPagar"):
        validar_totales_gastos_menores(
            monto_total="1000.00",
            monto_exento="1000.00",
            monto_avance_pago="200.00",
            valor_pagar="1000.00",
        )


def test_gastos_menores_solo_valida_campos_presentes():
    """Con solo MontoTotal presente no debe exigir los demás campos."""
    validar_totales_gastos_menores(monto_total="1000.00")


def test_validar_totales_31_41_intacto_ignora_gastos_menores():
    """La regla 31-41 (MontoTotal = gravado + exento + ITBIS + adicional y
    ValorPagar = MontoTotal) sigue vigente y no se ve afectada por el 43."""
    validar_totales(
        monto_total="1000.00",
        monto_gravado_total="847.46",
        total_itbis="152.54",
        indicador_monto_gravado=1,
    )
