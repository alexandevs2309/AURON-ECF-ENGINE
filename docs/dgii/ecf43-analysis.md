# Análisis e-CF 43 — Gastos Menores Electrónico

> Fecha: 2026-08-11 · Fuentes: XSD oficial `xsd/e-CF 43 v.1.0.xsd` (1345 líneas)
> + Descripción Técnica DGII "Formato 2" (descarga oficial, extraída a
> `/tmp/opencode/dgii_ecf_formato2.txt`).
> Propósito: matriz campo por campo ANTES de implementar, sin derivar reglas
> por analogía con 31/32/41.

## 1. Hallazgos de la mini-auditoría

| Componente | Estado |
|-----------|--------|
| XSD `e-CF 43 v.1.0.xsd` | Presente, hash oficial `776f0309…` ✓, compila con `_schema(43)` ✓ |
| Modelos | **NO existen** (`IdDoc43`, `Item43`, `ECF43` ausentes en `ecf_builder/models.py`) |
| Builder | **NO existe** `build_ecf43` |
| Serializer | **NO existe** `BuildECF43Serializer` |
| `_construir_xml` | Sin rama para 43 |
| BUILDERS (views) | Sin 43 (líneas 993 y 1694) |
| `fiscal.py` | Regla 31–41 intacta; 43 requiere regla aislada (ver §6) |
| Validators | `validar_encf(..., 43)` ya soporta `E43…` (genérico); `validar_rnc` listo |
| Modelos DB (`ecf_data`) | `TipoDocumento.GASTOS_MENORES = 43` ya existe → sin migración |
| Tests | Ninguno del 43 |
| `anulacion.py` | `TIPOS_ANULABLES` ya incluye 43 (línea 54) |

## 2. Estructura del XSD 43 (raíz `ECF`)

```
ECF
├─ Encabezado (1)
│  ├─ Version (1, = "1.0")
│  ├─ IdDoc (1)
│  │  ├─ TipoeCF (1, = 43)
│  │  ├─ eNCF (1)
│  │  ├─ FechaVencimientoSecuencia (1)
│  │  ├─ TipoPago (0-1)          ← 1=Contado, 2=Crédito, 3=Gratuito
│  │  └─ TotalPaginas (0-1)      ← solo > 1
│  ├─ Emisor (1)
│  ├─ Totales (1)
│  │  ├─ MontoExento (0-1)
│  │  ├─ MontoTotal (1)          ← OBLIGATORIO
│  │  ├─ MontoPeriodo (0-1)
│  │  ├─ SaldoAnterior (0-1)
│  │  ├─ MontoAvancePago (0-1)
│  │  └─ ValorPagar (0-1)
│  └─ OtraMoneda (0-1)
│     ├─ TipoMoneda (0-1)
│     ├─ TipoCambio (0-1)
│     ├─ MontoExentoOtraMoneda (0-1)
│     └─ MontoTotalOtraMoneda (0-1)
├─ DetallesItems (1)
│  └─ Item (1-1000)
│     ├─ NumeroLinea (1)
│     ├─ TablaCodigosItem (0-1) → CodigosItem (1-5) {TipoCodigo, CodigoItem}
│     ├─ IndicadorFacturacion (1)
│     ├─ NombreItem (1)
│     ├─ IndicadorBienoServicio (1)
│     ├─ DescripcionItem (0-1)
│     ├─ CantidadItem (1)
│     ├─ UnidadMedida (0-1)
│     ├─ PrecioUnitarioItem (1)
│     ├─ OtraMonedaDetalle (0-1) {PrecioOtraMoneda, DescuentoOtraMoneda,
│     │                          RecargoOtraMoneda, MontoItemOtraMoneda}
│     └─ MontoItem (1)
├─ Subtotales (0-1) → Subtotal (1-20) {NumeroSubTotal, DescripcionSubtotal,
│                         Orden, SubTotalExento, MontoSubTotal, Lineas}
├─ Paginacion (0-1) → Pagina (1-1000) {PaginaNo, NoLineaDesde, NoLineaHasta,
│                         SubtotalExentoPagina, MontoSubtotalPagina}
├─ InformacionReferencia (0-1) {NCFModificado, RNCOtroContribuyente,
│                         FechaNCFModificado, CodigoModificacion}
├─ FechaHoraFirma (1)
└─ <xs:any> (1, slot Signature — se relaja a 0 en validator.py)
```

## 3. Matriz campo por campo

Leyenda estados: **NUEVO** = crear · **REUSAR** = clase existente, emitir solo campos válidos · **OMITIR** = no existe en XSD 43.

### 3.1 IdDoc

| Campo XML | Tipo | Oblig. | Condic. | Regla DGII | Modelo actual | Builder actual | Estado | Test requerido |
|-----------|------|--------|---------|------------|---------------|----------------|--------|----------------|
| `TipoeCF` | int | 1 | — | Debe ser 43 | — | — | NUEVO | sí |
| `eNCF` | string13 | 1 | — | Formato `E`+`43`+10 dígitos | — | — | NUEVO | sí |
| `FechaVencimientoSecuencia` | date | 1 | — | DD-MM-YYYY | — | — | NUEVO | sí |
| `TipoPago` | int | 0 | — | 1=Contado,2=Crédito,3=Gratuito | — | — | NUEVO | sí |
| `TotalPaginas` | int | 0 | sí | Solo >1 (XSD minExclusive=1) | — | — | NUEVO | sí |

Diferencias vs 41: **SIN** `IndicadorMontoGravado`, **SIN** `IndicadorServicioTodoIncluido`,
**SIN** FechaLimitePago/TerminoPago/TablaFormasPago/TipoCuentaPago/NumeroCuentaPago/BancoPago
(solo TipoPago + TotalPaginas).

### 3.2 Emisor

| Campo XML | Tipo | Oblig. | Regla DGII | Modelo actual | Builder actual | Estado |
|-----------|------|--------|------------|---------------|----------------|--------|
| `RNCEmisor` | string | 1 | RNC/cédula DGII válido | `Emisor.rnc_emisor` | `_build_emisor41` | REUSAR |
| `RazonSocialEmisor` | string150 | 1 | — | `Emisor.razon_social_emisor` | ídem | REUSAR |
| `NombreComercial` | string150 | 0 | — | `Emisor.nombre_comercial` | ídem | REUSAR |
| `Sucursal` | string20 | 0 | — | `Emisor.sucursal` | ídem | REUSAR |
| `DireccionEmisor` | string100 | 1 | — | `Emisor.direccion_emisor` | ídem | REUSAR |
| `Municipio` | code6 | 0 | Código DMS | `Emisor.municipio` | ídem | REUSAR |
| `Provincia` | code6 | 0 | Código DMS | `Emisor.provincia` | ídem | REUSAR |
| `TablaTelefonoEmisor` | — | 0 | máx 3 | `Emisor.telefonos` | ídem | REUSAR |
| `CorreoEmisor` | email | 0 | — | `Emisor.correo_emisor` | ídem | REUSAR |
| `WebSite` | string50 | 0 | — | `Emisor.web_site` | ídem | REUSAR |
| `ActividadEconomica` | string100 | 0 | — | `Emisor.actividad_economica` | ídem | REUSAR |
| `NumeroFacturaInterna` | string20 | 0 | — | `Emisor.numero_factura_interna` | ídem | REUSAR |
| `NumeroPedidoInterno` | int | 0 | — | `Emisor.numero_pedido_interno` | ídem | REUSAR |
| `InformacionAdicionalEmisor` | string250 | 0 | — | `Emisor.informacion_adicional_emisor` | ídem | REUSAR |
| `FechaEmision` | date | 1 | DD-MM-YYYY | `Emisor.fecha_emision` | ídem | REUSAR |

OMITIR para 43: `CodigoVendedor`, `ZonaVenta`, `RutaVenta` (no existen en XSD 43; `_build_emisor41` ya los omite).

### 3.3 Comprador

| Campo XML | Oblig. | Regla DGII | Estado |
|-----------|--------|------------|--------|
| `Comprador` | — | **NO EXISTE en el XSD 43.** La matriz DGII marca "Dirección del comprador" = 0 (No corresponde) para 43. Gastos Menores se emite sin identificación del proveedor (compras ≤ cierto monto a proveedores informales sin RNC). | OMITIR |

### 3.4 Totales

| Campo XML | Tipo | Oblig. | Regla DGII (Formato 2) | Modelo actual | Builder actual | Estado |
|-----------|------|--------|------------------------|---------------|----------------|--------|
| `MontoExento` | dec18 | 0 | Exento del e-CF (43 es 100% exento) | `Totales.monto_exento` | — | REUSAR |
| `MontoTotal` | dec18 | 1 | Campo 110: = MontoGravadoTotal + MontoExento + TotalITBIS + ImpAdicional. Para 43 (sin gravado/ITBIS/adicional) → **= MontoExento** | `Totales.monto_total` | — | REUSAR + regla |
| `MontoPeriodo` | dec18 | 0 | Campo 112: = MontoTotal + MontoNoFacturable; para 43 MontoNoFacturable=0 → = MontoTotal | `Totales.monto_periodo` | — | REUSAR + regla |
| `SaldoAnterior` | dec18 | 0 | Campo 113: solo ilustrativo, puede ser negativo | `Totales.saldo_anterior` | — | REUSAR |
| `MontoAvancePago` | dec18 | 0 | Campo 114: >0 | `Totales.monto_avance_pago` | — | REUSAR |
| `ValorPagar` | dec18 | 0 | Campo 115: = MontoTotal − MontoAvancePago ± SaldoAnterior | `Totales.valor_pagar` | — | REUSAR + regla |

OMITIR para 43: `MontoGravadoTotal/I1/I2/I3`, `ITBIS1/2/3`, `TotalITBIS(1/2/3)`,
`MontoImpuestoAdicional`, `ImpuestosAdicionales`, `MontoNoFacturable` (campo 111: 43 = 0
"No corresponde"), retenciones/percepciones (no existen en XSD 43).

### 3.5 OtraMoneda

| Campo XML | Oblig. | Modelo actual | Estado |
|-----------|--------|---------------|--------|
| `TipoMoneda` | 0 | `OtraMoneda.tipo_moneda` (Tabla I, ISO) | REUSAR (emitir solo 4 campos) |
| `TipoCambio` | 0 | `OtraMoneda.tipo_cambio` | REUSAR |
| `MontoExentoOtraMoneda` | 0 | `OtraMoneda.monto_exento_otra_moneda` | REUSAR |
| `MontoTotalOtraMoneda` | 0 | `OtraMoneda.monto_total_otra_moneda` | REUSAR |

OMITIR: campos de gravado/ITBIS de OtraMoneda (41) — no existen en 43.

### 3.6 DetallesItems / Item

| Campo XML | Oblig. | Modelo actual | Estado |
|-----------|--------|---------------|--------|
| `NumeroLinea` | 1 | — | NUEVO (`Item43`) |
| `TablaCodigosItem` → `CodigosItem{TipoCodigo,CodigoItem}` (1-5) | 0 | `CodigosItem` | REUSAR |
| `IndicadorFacturacion` | 1 | — | NUEVO — **regla DGII: debe ser = 4 (Exento)** (nota 50) |
| `NombreItem` | 1 | — | NUEVO |
| `IndicadorBienoServicio` | 1 | — | NUEVO (1=Bien, 2=Servicio) |
| `DescripcionItem` | 0 | — | NUEVO |
| `CantidadItem` | 1 | — | NUEVO |
| `UnidadMedida` | 0 | — | NUEVO |
| `PrecioUnitarioItem` | 1 | — | NUEVO |
| `OtraMonedaDetalle` (0-1) | 0 | `OtraMonedaDetalle` | REUSAR |
| `MontoItem` | 1 | — | NUEVO |

OMITIR para 43: `Retencion` (NO existe en XSD 43 — a diferencia de 41), `PrecioUnitarioReferencia`,
`DescuentoMonto`, `RecargoMonto`, `TablaSubDescuento`, `TablaSubRecargo`, `FechaElaboracion`,
`FechaVencimientoItem`, impuestos adicionales.

### 3.7 Subtotales / Paginacion / InformacionReferencia

| Sección | Campos en XSD 43 | Oblig. | Modelo actual | Estado |
|---------|------------------|--------|---------------|--------|
| `Subtotales` (0-1) | `Subtotal` (1-20): NumeroSubTotal, DescripcionSubtotal, Orden, SubTotalExento, MontoSubTotal, Lineas | 0 | `Subtotal` | REUSAR (emitir solo 6 campos) |
| `Paginacion` (0-1) | `Pagina` (1-1000): PaginaNo, NoLineaDesde, NoLineaHasta, SubtotalExentoPagina, MontoSubtotalPagina | 0 | `Pagina` | REUSAR (emitir solo 5 campos) |
| `InformacionReferencia` (0-1) | NCFModificado, RNCOtroContribuyente, FechaNCFModificado, CodigoModificacion | 0 (sección condicional) | `InformacionReferencia` | REUSAR (todos opcionales) |

OMITIR en Subtotales: campos de gravado/ITBIS/impuesto adicional (no existen en 43).
OMITIR en Paginacion: campos de gravado/ITBIS (no existen en 43).
OMITIR en InformacionReferencia: `RazonModificacion` (no existe en 43).

### 3.8 Raíz

| Campo XML | Oblig. | Estado |
|-----------|--------|--------|
| `Version` | 1 | "1.0" |
| `FechaHoraFirma` | 1 | DD-MM-YYYY HH:MM:SS |
| `<Signature>` (xs:any) | 1 | se relaja a 0 en `validator.py` |

## 4. Reglas fiscales del 43 (DGII)

1. **Nota 50:** "El valor del indicador de facturación para los tipos de e-CF 43,
   44 y 47 debe ser igual a **4 (Exento)**." → todos los ítems exentos.
2. **Nota (Formato 2, campos ITBIS):** "Los montos sustentados en Comprobantes de
   Gastos Menores Electrónicos, **no podrán ser utilizados como adelanto del ITBIS**."
3. **MontoTotal (campo 110)** = MontoGravadoTotal + MontoExento + TotalITBIS +
   ImpuestoAdicional → para 43 (sin gravado/ITBIS/adicional): **MontoTotal = MontoExento**.
4. **MontoPeriodo (campo 112)** = MontoTotal + MontoNoFacturable; MontoNoFacturable = 0
   para 43 → **MontoPeriodo = MontoTotal**.
5. **ValorPagar (campo 115)** = **MontoTotal − MontoAvancePago ± SaldoAnterior**.
6. **MontoNoFacturable (campo 111):** columna 43 = **0 (No corresponde)**.
7. **Descuentos o Recargos:** la matriz marca la sección como condicional (2), pero el
   XSD 43 **NO incluye** la sección `DescuentosORecargos` ni descuentos por ítem → no se
   emite. Cualquier ajuste de monto se refleja en MontoItem/MontoTotal.

## 5. Definición de componentes a implementar

| Componente | Decisión |
|-----------|----------|
| Modelos | **Nuevos**: `IdDoc43`, `Item43`, `ECF43`. **Reutilizados**: `Emisor`, `Totales`, `CodigosItem`, `OtraMoneda`, `OtraMonedaDetalle`, `Subtotal`, `Pagina`, `InformacionReferencia` |
| Builder | **Nuevo** `build_ecf43` + `_require_43` + helpers `_build_id_doc43`, `_build_items43`, `_build_subtotales43`, `_build_paginacion43`, `_build_otra_moneda43`. Reutiliza `_t`, `_build_emisor41`, `_build_informacion_referencia41` |
| `fiscal.py` | **NO se toca `validar_totales`** (regla 31–41 intacta). Se añade **función nueva aislada** `validar_totales_gastos_menores()` (ver §6) |
| Serializer | **Nuevo** `BuildECF43Serializer` + `Item43Serializer`, `Totales43Serializer`, `Subtotal43Serializer`. Reutiliza `EmisorSerializer`, `CodigosItemSerializer`, `OtraMonedaDetalleSerializer`, `OtraMonedaSerializer` (4 campos), `PaginaSerializer` (5 campos), `InformacionReferenciaSerializer` |
| `_construir_xml` | Nueva rama `elif tipo == 43:` + entrada en dict `builders` |
| BUILDERS (2 rutas) | Agregar `43: BuildECF43Serializer` y actualizar mensajes de error |
| Tests | `test_builder.py` (+43), `test_build_action.py` (+43), `test_fiscal.py` (regla gastos menores) |

## 6. Justificación del cambio aislado en `fiscal.py` (REGLA DE SEGURIDAD)

- **Qué cambia:** se AÑADE la función `validar_totales_gastos_menores(...)`; no se
  modifica ninguna función existente.
- **Por qué cambia:** `validar_totales()` exige `monto_gravado_total` para validar
  `MontoTotal`, y exige `ValorPagar == MontoTotal`. El 43 no tiene gravado/ITBIS y la
  DGII define `ValorPagar = MontoTotal − MontoAvancePago ± SaldoAnterior` (campo 115).
- **Qué exige DGII:** MontoTotal = MontoExento (campo 110 con 43 100% exento);
  MontoPeriodo = MontoTotal (campo 112); ValorPagar con fórmula de avance/saldo (campo 115).
- **Qué tipos afecta:** solo 43. 31/32/33/34/41 siguen usando `validar_totales()` sin cambios.
- **Qué tests lo protegen:** casos en `tests/test_fiscal.py` (clase/agrupación de gastos
  menores) + tests de builder/API 43 que pasan por la validación.

## 7. Definición de DONE (checkpoint 43)

XSD ✓ (existe) · Modelo ✓ · Builder ✓ · Serializer ✓ · API ✓ · Validación XML ✓ ·
Validación fiscal ✓ · Tests ✓ · Fixtures ✓ (payloads de test) · Documentación ✓
(este análisis + `phase-2-report.md`) · ecf-types-matrix 43 → IMPLEMENTED ·
regresión completa 31–41 sin cambios.
