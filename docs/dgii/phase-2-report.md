# Reporte de Fase 2 — e-CF 41 (Comprobante de Compras)

> Fecha: 2026-08-11 · Alcance: implementación completa del e-CF 41 + corrección
> de la regla fiscal compartida `IndicadorMontoGravado` validada contra la
> especificación oficial DGII.

---

## 1. Resumen

Se implementó el **e-CF 41 (Comprobante de Compras)** de punta a punta:
modelo, builder XML, serializer de construcción, endpoint `build/<tipo>/`,
validación XSD y aritmética fiscal. Durante la revisión del checkpoint de la
regla compartida se detectó y corrigió un error de interpretación de
`IndicadorMontoGravado` en `ecf_builder/fiscal.py` que hubiera producido
montos no conformes a la DGII para precios con ITBIS incluido.

**Resultado:** suite **362 passed, 3 skipped, 1 xfailed** (350 → 362, +12
tests nuevos de regresión fiscal; cero regresiones).

---

## 2. Archivos añadidos

| Archivo | Descripción |
|---------|-------------|
| `ecf_builder/models.py` | Modelos `ECF41`, `IdDoc41`, `Comprador41`, `Item41`, `Retencion`, `CodigosItem`, `SubDescuento`, `SubRecargo`, `OtraMonedaDetalle`, `Pagina`, `OtraMoneda`, `Subtotal`, `DescuentoORecargo`, `InformacionReferencia` (reutilizados por 41) |
| `ecf_api/serializers.py` | `BuildECF41Serializer` (validación RNC/cédula, retención por ítem, montos) |
| `tests/test_fiscal.py` | Regresión del contrato aritmético DGII (12 tests) |
| `docs/dgii/phase-2-report.md` | Este reporte |

## 3. Archivos modificados

| Archivo | Cambio |
|---------|--------|
| `ecf_builder/fiscal.py` | **Corrección fiscal (checkpoint):** `TotalITBIS = MontoGravadoTotal × 18%` siempre; `MontoTotal = gravado + exento + ITBIS + adicional` siempre (incl. IMG=1). Ver §5 |
| `ecf_builder/__init__.py` | Exports de modelos/builders del 41 |
| `ecf_builder/builder.py` | `build_ecf41`, `_require_41` (encf, fecha_vencimiento_secuencia, comprador), construcción de retención/códigos/sub-descuentos/sub-recargos/otra-moneda por ítem |
| `ecf_api/views.py` | Rama `elif tipo == 41` en `_construir_xml` (antes del `else` de 34); `BUILDERS` con `41` en `DocumentoECFViewSet.build` y `BuildXMLView`; mensajes de error 31–41; docstring de `_validar_fiscal_totales` |
| `tests/test_builder.py` | +6 tests ECF41 (build/XSD, subtotales, comprador requerido, retención requerida, encf) |
| `tests/test_build_action.py` | +2 tests del endpoint `build/` con `_build_41_payload()` |
| `docs/dgii/ecf-types-matrix.md` | Fila 41 → **IMPLEMENTED** |

## 4. Detalle de la implementación del 41

- **Rama de construcción** `_construir_xml` (`ecf_api/views.py`): la rama
  `elif tipo == 41` va **antes** del `else` (que corresponde a 34). Construye
  `IdDoc41`, `OtraMoneda`, `Subtotal`, `DescuentoORecargo`, `Pagina`,
  `InformacionReferencia` y `ECF41`.
- **Ítems por tipo:** la construcción del `Item`/`Item41` se movió a cada rama;
  para 41 se mapean `retencion → Retencion`, `codigos_item → CodigosItem`,
  `sub_descuentos`, `sub_recargos` y `otra_moneda_detalle`, filtrando valores `None`.
- **Campos obligatorios** (`_require_41`): `eNCF`, `fecha_vencimiento_secuencia`
  y `comprador` (RNC/cédula válidos según checksum DGII).
- **Validación XSD:** `ecf_builder.validate(root, 41)` — el XSD e-CF 41 exige
  `Comprador`, bloque `Retencion` en cada ítem (`minOccurs=1`) y
  `IndicadorMontoGravado ≥ 1`. La validación directa con lxml falla por el slot
  `<xs:any>` de FirmaElectrónica; `_relax_signature_slot` lo mitiga.

## 5. Corrección fiscal — `IndicadorMontoGravado` (checkpoint)

### El problema

`validar_totales` usaba, cuando `IndicadorMontoGravado=1`, la tasa **18/118**
sobre `MontoGravadoTotal` y **no sumaba el ITBIS** a `MontoTotal`. Eso es
incorrecto según la spec oficial DGII (formato 2, extraído de la descarga
`dgii_ecf_formato2.pdf`):

- **`IndicadorMontoGravado`** (campo 7): `0` = los montos de ítems NO incluyen
  ITBIS; `1` = los montos SÍ incluyen ITBIS. En el XSD 41 es `minInclusive=1`.
- **`MontoGravadoI1`** (campo 93): "Si el indicador monto gravado es =1, se
  debe **dividir** la suma de valores del monto ítem ... **entre (1+tasa ITBIS
  tasa 1)**". Es decir, el `MontoGravadoTotal` a reportar ya es **base neta**.
- **`TotalITBIS1`** (campo 101): `= MontoGravadoI1 × tasa ITBIS` (18%).
- **`MontoTotal`** (campo 110): `= MontoGravadoTotal + MontoExento + TotalITBIS +
  Monto del Impuesto Adicional`, vigente **siempre** (obligatorio en los 10 tipos).
- Nota 11: se aplica la regla de redondeo (2 decimales) en todos los montos.

### La corrección

```python
# ITBIS esperado: siempre sobre la base (MontoGravadoTotal ya es neto si IMG=1)
esperado = redondear2(gravado * ITBIS_RATE)
# MontoTotal: siempre suma el ITBIS
esperado_total = gravado + (exento or 0) + itbis + adicional
```

`calcular_total_itbis(monto, 1)` se conserva como utilidad (extrae el ITBIS
contenido en un monto bruto, ×18/118) pero **ya no se usa para validar Totales**.

### Caso canónico (contrato de tests)

Base gravada **1000.00** con ITBIS incluido (IMG=1):

| Campo | Valor |
|-------|-------|
| MontoGravadoTotal | 847.46 (1000/1.18) |
| TotalITBIS | 152.54 (847.46×0.18) |
| MontoTotal | 1000.00 (847.46+152.54) |

Valores 31–34 (IMG=0) intactos: 1000.00 gravado, 180.00 ITBIS, 1180.00 total.

## 6. Reglas fiscales del e-CF 41 (resumen spec DGII)

- **`IndicadorFacturacion`**: `0` No Facturable · `1` ITBIS tasa 1 (18%) ·
  `2` ITBIS tasa 2 (16%) · `3` ITBIS tasa 3 (0%) · `4` Exento.
- **Retención por ítem (obligatoria):** `IndicadorAgenteRetencionoPercepcion`
  (`1`="R" agente retenedor, `2`="P" percepción, no vigente). Si el ítem es
  exento (`IF=4`) y el agente es retenedor, `MontoITBISRetenido` = 0 (nota 53).
- **`MontoISRRetenido`:** aplica solo si existe retención **y**
  `IndicadorBienoServicio = 2` (servicio).
- **`IndicadorBienoServicio`**: `1` Bien · `2` Servicio (obligatorio en 41).
- **Totales:** `TotalITBISRetenido` = Σ `MontoITBISRetenido`;
  `TotalISRRetencion` = Σ `MontoISRRetenido`.
- **`ValorPagar`**: no aplica al 41 (matriz DGII), igual a `MontoTotal` cuando se reporta.

## 7. Tests ejecutados y resultado

| Comando | Resultado |
|---------|-----------|
| `pytest -q tests/test_fiscal.py` | **12 passed** |
| `pytest -q test_fiscal test_audit_fixes test_builder test_build_action` | **61 passed** |
| `pytest -q` (suite completa, ~5min) | **362 passed, 3 skipped, 1 xfailed, 8 warnings** |
| `scripts/check_dgii_schema.py` | exit 0 (XSD 41 `eae1993c…` idéntico al oficial) |

La advertencia de hilo ("database table is locked") proviene de
`test_data_models.py::test_concurrent_reserves_no_duplicates` y es **preexistente**
(no relacionada con este cambio).

## 8. Riesgos restantes

- **Montos con impuestos adicionales** (códigos 002/004, norma 10-07): la spec
  define cálculos específicos para `MontoGravadoI1` cuando existe
  `IndicadorNorma10-07`; no cubierto aún en `validar_totales` (no reportado por
  los tipos implementados).
- **e-CF 41 con múltiples tasas** (ITBIS 1 + ITBIS 2): `validar_totales` asume
  tasa única 18%. Cubrir cuando se agregue soporte multi-tasa.
- **`IndicadorFacturacion` 0/4 (exento)**: la retención exenta → 0 está
  documentada pero no validada de forma activa.

## 9. Conclusión

Checkpoint **limpio**: la regla fiscal compartida quedó conforme a la
especificación oficial DGII, el e-CF 41 quedó implementado de punta a punta y
el contrato aritmético 31–34 (IMG=0) permanece idéntico, con **cero
regresiones** (362 passed). Siguiente hito propuesto: e-CF 43 (Gastos Menores).
