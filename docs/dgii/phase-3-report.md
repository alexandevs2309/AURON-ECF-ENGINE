# Reporte de Fase 3 — e-CF 43 (Gastos Menores Electrónico)

> Fecha: 2026-08-11 · Alcance: implementación completa del e-CF 43 sin tocar la
> regla fiscal compartida 31–41 (se añade una función aislada exclusiva para 43).

---

## 1. Resumen

Se implementó el **e-CF 43 (Gastos Menores Electrónico)** de punta a punta:
modelos, builder XML, serializer de construcción, endpoints `build/<tipo>/` y
`documentos/build/`, validación XSD y aritmética fiscal específica.

La regla fiscal 43 se añadió como **función nueva aislada**
(`validar_totales_gastos_menores`) y **no se modificó** `validar_totales()`:
el 43 no tiene `MontoGravadoTotal`/ITBIS y la DGII define un contrato distinto
(campos 110/112/115). La rama 31–41 queda intacta y cubierta por tests.

**Resultado:** suite **384 passed, 2 skipped, 1 xfailed** (362 → 384, +22
tests; cero regresiones). La única advertencia/falla en el run completo
(`test_concurrent_reserves_no_duplicates`) es **preexistente** y dependiente
del entorno (SQLite/threads), ajena a este cambio.

---

## 2. Archivos añadidos

| Archivo | Descripción |
|---------|-------------|
| `docs/dgii/ecf43-analysis.md` | Matriz campo por campo del XSD 43 vs DGII (Fase 0 antes de codificar) |
| `docs/dgii/phase-3-report.md` | Este reporte |

## 3. Archivos modificados

| Archivo | Cambio |
|---------|--------|
| `ecf_builder/models.py` | Dataclasses `IdDoc43`, `Item43`, `ECF43` (reutilizan `Emisor`, `Totales`, `CodigosItem`, `OtraMoneda`, `OtraMonedaDetalle`, `Subtotal`, `Pagina`, `InformacionReferencia`) |
| `ecf_builder/builder.py` | `build_ecf43`, `_require_43` (eNCF, `FechaVencimientoSecuencia`, `IndicadorFacturacion=4` → `ECFValidationError`), `_build_id_doc43`, `_build_items43`, `_build_subtotales43`, `_build_paginacion43`, `_build_otra_moneda43`; reutiliza `_build_emisor41`, `_build_informacion_referencia41` |
| `ecf_builder/fiscal.py` | **Función nueva aislada** `validar_totales_gastos_menores` (no toca `validar_totales`): `MontoTotal=MontoExento`, `MontoPeriodo=MontoTotal`, `ValorPagar=MontoTotal−MontoAvancePago±SaldoAnterior` |
| `ecf_builder/__init__.py` | Exports `ecf43_to_xml`, `build_ecf43`, `ECF43`, `validar_totales_gastos_menores` |
| `ecf_api/serializers.py` | `BuildECF43Serializer`, `Item43Serializer` (valida IF=4), `Totales43Serializer` (solo 6 campos), `Subtotal43Serializer` |
| `ecf_api/views.py` | Rama `elif tipo == 43` en `_construir_xml` (antes del `else` de 34); `BUILDERS` con `43` en `DocumentoECFViewSet.build` y `BuildXMLView`; despacho de `_validar_fiscal_totales` para 43; mensajes de error 31–43 |
| `tests/test_builder.py` | +8 tests ECF43 (build/XSD, sin Comprador, Totales sin gravado/ITBIS, secciones opcionales, IF=4, fecha venc., encf) |
| `tests/test_fiscal.py` | +9 tests de `validar_totales_gastos_menores` (exento=total, periodo, valor a pagar, tolerancia) + 1 guard de regresión 31–41 |
| `tests/test_build_action.py` | +4 tests API `build/` con `_build_43_payload()` |
| `tests/test_api.py` | +1 test `POST /api/build/43/` |
| `docs/dgii/ecf-types-matrix.md` | Fila 43 → **IMPLEMENTED** + observación |

## 4. Diferencias estructurales del 43 (fuente: XSD 43 + Formato 2 DGII)

- **SIN sección `Comprador`** (no existe en el XSD; matriz DGII marca el
  comprador = 0 "No corresponde"). El builder nunca emite el nodo.
- **IdDoc** minimalista: solo `TipoeCF`, `eNCF`, `FechaVencimientoSecuencia`
  (obligatorios) + `TipoPago`, `TotalPaginas` (opcionales). Sin
  `IndicadorMontoGravado`, sin formas de pago, sin cuenta/banco.
- **Totales** sin gravado/ITBIS/retenciones/percepciones: solo `MontoExento`,
  `MontoTotal`, `MontoPeriodo`, `SaldoAnterior`, `MontoAvancePago`, `ValorPagar`.
- **Ítems** sin `Retencion`, sin `PrecioUnitarioReferencia`, sin
  `DescuentoMonto`/`RecargoMonto`, sin fechas de elaboración/vencimiento.
- **Subtotales/Paginacion** reducidos a los campos exento/monto.
- **InformacionReferencia** sin `RazonModificacion` (idéntico al 41).

## 5. Regla fiscal exclusiva 43 (función aislada, campos 110/112/115)

| Campo DGII | Regla en 43 |
|-----------|-------------|
| 110 `MontoTotal` | = `MontoGravadoTotal + MontoExento + TotalITBIS + ImpuestoAdicional` → sin gravado/ITBIS/adicional, **= MontoExento** |
| 112 `MontoPeriodo` | = `MontoTotal + MontoNoFacturable`; `MontoNoFacturable` = 0 en 43 → **= MontoTotal** |
| 115 `ValorPagar` | **= MontoTotal − MontoAvancePago ± SaldoAnterior** (a diferencia de 31–41 donde = MontoTotal) |

Nota DGII adicional: los montos de Gastos Menores **no pueden usarse como
adelanto del ITBIS**. `IndicadorFacturacion` debe ser **4 (Exento)** en todos
los ítems (nota 50 para 43/44/47), validado en serializer y en `_require_43`.

## 6. Tests ejecutados y resultado

| Comando | Resultado |
|---------|-----------|
| `pytest -q tests/test_builder.py` | **31 passed** |
| `pytest -q tests/test_fiscal.py` | **21 passed** |
| `pytest -q tests/test_build_action.py` | **15 passed** |
| `pytest -q tests/test_api.py` | **31 passed** |
| `pytest -q` (suite completa, ~4.5min) | **384 passed, 2 skipped, 1 xfailed, 8 warnings** |

## 7. Riesgos restantes

- **Multi-tasa / norma 10-07**: pendiente para 31–41 (sin cambios; ver F2 §8).
- **43 con `TipoPago` crédito**: la DGII no define tabla de plazos para 43;
  `SaldoAnterior`/`MontoAvancePago` se validan solo si el usuario los reporta
  (filosofía "validar solo campos presentes").
- **43 sin `MontoExento` pero con `MontoTotal`**: XSD válido; la regla 110 solo
  se verifica cuando ambos están presentes (no se fuerza un campo opcional).

## 8. Conclusión

Checkpoint **limpio**: e-CF 43 implementado de punta a punta con su propia
regla fiscal aislada, sin regresiones en 31–41. Siguiente hito propuesto:
e-CF 44 (Regímenes Especiales) o 45 (Gubernamental).
