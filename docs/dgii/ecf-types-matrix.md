# Matriz de Tipos e-CF (Fase 0 · Auditoría)

> Fecha: 2026-08-11 · Los 10 comprobantes del `TipoeCFType` de la DGII.
> XSD oficial descargable desde [Documentación Técnica (XSD)](https://dgii.gov.do/cicloContribuyente/facturacion/comprobantesFiscalesElectronicosE-CF/Paginas/documentacionSobreE-CF.aspx).
> Leyenda: **IMPLEMENTED** = XSD local ✓ + builder ✓ + modelo ✓ + validación ✓ + tests ✓

| Tipo | Descripción | XSD local | Hash (vs oficial) | Builder | Modelo | Validación XSD | Tests | Estado |
|------|-------------|-----------|-------------------|---------|--------|----------------|-------|--------|
| 31 | Factura de Crédito Fiscal | ✓ | `58b1b933…` (parcheado¹) | `build_ecf31` | `ECF31` | ✓ | ✓ | **IMPLEMENTED** |
| 32 | Factura de Consumo | ✓ | `151676df…` ✓ | `build_ecf32` | `ECF32` | ✓ | ✓ | **IMPLEMENTED** |
| 33 | Nota de Débito | ✓ | `087cd71b…` ✓ | `build_ecf33` | `ECF33` | ✓ | ✓ | **IMPLEMENTED** |
| 34 | Nota de Crédito | ✓ | `6c62ebab…` ✓ | `build_ecf34` | `ECF34` | ✓ | ✓ | **IMPLEMENTED** |
| 41 | Compras | ✓ (F1) | `eae1993c…` ✓ | `build_ecf41` | `ECF41` | ✓ | ✓ | **IMPLEMENTED** |
| 43 | Gastos Menores | ✓ (F1) | `776f0309…` ✓ | `build_ecf43` | `ECF43` | ✓ | ✓ | **IMPLEMENTED** |
| 44 | Regímenes Especiales | ✓ (F1) | `19834f37…` ✓ | `build_ecf44` | `ECF44` | ✓ | ✓ | **IMPLEMENTED** |
| 45 | Gubernamental | ✓ (F1) | `030492cc…` ✓ | `build_ecf45` | `ECF45` | ✓ | ✓ | **IMPLEMENTED** |
| 46 | Exportaciones | ✓ (F1) | `e7f8613a…` ✓ | `build_ecf46` | `ECF46` | ✓ | ✓ | **IMPLEMENTED** |
| 47 | Pagos al Exterior | ✓ | `14daf18f…` ✓ (checksum añadido) | `build_ecf47` | `ECF47` | ✓ | ✓ | **IMPLEMENTED** |

¹ **XSD 31 parcheado:** el archivo oficial DGII tiene el typo `name=" IndicadorServicioTodoIncluidoType"`
(espacio inicial), que impide compilar el esquema con lxml. El archivo local corrige el nombre.
Consecuencia: el hash local difiere de `checksums.txt` (que registra el oficial). Ver `baseline.md §5`.

² **(sin usar)** — la numeración de notas se conserva en `patches.json`.

³ **XSD 47:** oficial e idéntico al local (verificado 2026-08-11); registrado en
`xsd/checksums.txt` en Fase 1 y cubierto por `scripts/check_dgii_schema.py`.
El XSD 47 difiere de 31-34: `IdDoc` sin `IndicadorMontoGravado`/`IndicadorServicioTodoIncluido`
al inicio, con `TipoPago`, `FechaLimitePago`, `TerminoPago` y `TablaFormasPago` (hasta 7
`FormaDePago` con `FormaPago`+`MontoPago`).

⁴ **XSD RFCE 32 parcheado (F1):** el oficial usa regex inválidas para XML Schema 1.0
(`$` sin escapar en `[$0-9]`; grupos no capturantes `(?:…)` en 4 ocurrencias). El parche
preserva la semántica. Ver `xsd/patches.json`.

⁵ **XSD ACECF parcheado (F1):** el oficial usa `(?:20|20)` (grupo no capturante con
alternativa duplicada). El parche lo normaliza a `20\d{2}` (años 2000–2099). Ver
`xsd/patches.json`.

## Documentos complementarios

| Documento | XSD oficial publicado | XSD local | Builder | Tests | Estado |
|-----------|----------------------|-----------|---------|-------|--------|
| ANECF (Anulación) | ✓ | ✓ (`af2e6a16…` ✓ checksum) | `anulacion.py` | ✓ | **IMPLEMENTED** |
| ARECF (Acuse de Recibo) | ✓ | ✓ (F1, `c6d18616…` ✓) | `acuse.py` | ✓ | **PARTIAL** (sin validación estructural contra XSD aún) |
| RFCE 32 (Resumen Factura Consumo) | ✓ | ✓ (F1, parcheado⁴ `e942feda…`) | — | ✓ (client `submit_rfce`) | **PARTIAL** |
| ACECF (Aprobación Comercial) | ✓ | ✓ (F1, parcheado⁵ `5a8b9d13…`) | — | — | **MISSING** |
| Semilla | ✓ | ✓ (F1, `bebef203…` ✓) | (se firma dinámicamente en `client.py`) | ✓ | **PARTIAL** (XSD ahora versionado) |

## Observaciones por tipo

- **31:** Campo `FechaVencimientoSecuencia` obligatorio. Es el único XSD con patch local.
- **32:** Factura de Consumo; RFCE aplica al resumen menor a DOP 250 mil.
- **33/34:** Requieren `InformacionReferencia`; 34 además `IndicadorNotaCredito`.
- **41:** Compras — implementado en F2 (ver `phase-2-report.md`). Retención ITBIS
  obligatoria por ítem (`Retencion` minOccurs=1); `IndicadorMontoGravado` del XSD
  41 exige ≥1 (siempre ITBIS incluido); ISR retenido solo si `IndicadorBienoServicio=2`.
- **43:** Gastos Menores — implementado (F3, ver `ecf43-analysis.md`). **Sin** sección
  Comprador (no existe en el XSD); ítems 100% exentos (`IndicadorFacturacion=4`, nota DGII
  43/44/47); Totales sin gravado/ITBIS → `MontoTotal = MontoExento`, `MontoPeriodo =
  MontoTotal`, `ValorPagar = MontoTotal - MontoAvancePago ± SaldoAnterior` (campos
  110/112/115). `FechaVencimientoSecuencia` obligatoria.
- **44:** Regímenes Especiales — implementado (F4). Comprador obligatorio con RNC opcional + IdentificadorExtranjero. Incluye Transporte opcional. Ítems 100% exentos (IF=4). Totales con ImpuestoAdicional. Subtotales/Paginación con SubTotalImpuestoAdicional. DescuentosORecargos sin IndicadorNorma1007.
- **45:** Gubernamental — implementado (F4). Comprador obligatorio con RNC. Ítems con Retencion obligatoria. Subtotales/Paginación con gravado/ITBIS/ImpuestoAdicional completos. DescuentosORecargos con IndicadorNorma1007.
- **46:** Exportaciones — implementado (F5). Comprador obligatorio con RNC opcional **o** `IdentificadorExtranjero` (al menos uno); `InformacionesAdicionales` de exportación (fecha/numero embarque, contenedor, FOB/CIF, pesos, bultos/volumen, `CondicionesEntrega`); Transporte con `ViaTransporte` (`01`=Terrestre, `02`=Marítimo, `03`=Aérea); Totales con **ITBIS3** (`MontoGravadoI3`/`ITBIS3`/`TotalITBIS3`, sin ITBIS1/2) más `MontoNoFacturable`; ítems sin Retencion ni ImpuestoAdicional, con `Mineria` opcional; DescuentosORecargos sin `IndicadorNorma1007`; `TipoIngresos` obligatorio.
- **47:** Pagos al Exterior — implementado (F5). DGII: retención **total del ISR** sobre rentas de fuente dominicana pagadas a no residentes (arts. 297/305 Código Tributario). Comprador opcional (solo `IdentificadorExtranjero` + `RazonSocialComprador`); Transporte solo `PaisDestino`; ítems exentos (IF=4, nota DGII 43/44/47), **solo servicios** (`IndicadorBienoServicio=2`), con `Retencion` de ISR **obligatoria**; Totales `MontoTotal = MontoExento` con `TotalISRRetencion` **informativo** (no reduce `ValorPagar`; cuadratura = regla 43: `MontoTotal = MontoExento`, `MontoPeriodo = MontoTotal`, `ValorPagar = MontoTotal - MontoAvancePago ± SaldoAnterior`).
- **Nota de diseño:** `ecf_data/models.py:66-82` ya declara los choices 41–47 y los
  campos de documento aceptan cualquier entero 1-99, por lo que **no hará falta migración**
  para incorporar los tipos faltantes.
