# Reporte de Fase 1 — Trazabilidad y XSD

> Fecha: 2026-08-11 · Rama: `main` · Commit base: `6c6bfa6`
> Alcance: XSD completos y trazables. **Sin tocar** builders 31-34, firma XMLDSIG,
> autenticación, cliente DGII, secuencias, contingencia, modelos ni APIs existentes.

---

## 1. Resumen

Fase 1 ejecutada sin regresiones. Se incorporaron y versionaron los **9 XSD oficiales
que faltaban**, se registró el checksum oficial de **e-CF 47**, se formalizó el **patch
del XSD 31** y se reescribió el verificador para distinguir de forma explícita:
XSD oficial DGII / XSD local parcheado / motivo del patch / hash oficial / hash
efectivo usado por el engine / estado de compilación.

**Resultado final:** suite **343 passed, 0 failed, 2 skipped, 1 xfailed** (idéntico al
baseline) y verificador `check_dgii_schema.py` con **exit 0** (los 15 XSD oficiales
sin cambios, 3 parches aplicados y verificados, 15/15 compilando).

---

## 2. Archivos añadidos

| Archivo | Descripción |
|---------|-------------|
| `xsd/e-CF 41 v.1.0.xsd` | XSD oficial Comprobante de Compras |
| `xsd/e-CF 43 v.1.0.xsd` | XSD oficial Gastos Menores |
| `xsd/e-CF 44 v.1.0.xsd` | XSD oficial Regímenes Especiales |
| `xsd/e-CF 45 v.1.0.xsd` | XSD oficial Gubernamental |
| `xsd/e-CF 46 v.1.0.xsd` | XSD oficial Exportaciones |
| `xsd/RFCE 32 v.1.0.xsd` | XSD Resumen Factura de Consumo **parcheado** (ver §5) |
| `xsd/ARECF v1.0.xsd` | XSD oficial Acuse de Recibo |
| `xsd/ACECF v.1.0.xsd` | XSD Aprobación Comercial **parcheado** (ver §5) |
| `xsd/Semilla v.1.0.xsd` | XSD oficial Semilla (autenticación) |
| `xsd/patches.json` | Manifest estructurado de parches (oficial/efectivo/motivo) |
| `docs/dgii/phase-1-report.md` | Este reporte |

`docs/dgii/` (baseline + matrices, de Fase 0) también queda en el repo.

## 3. Archivos modificados

| Archivo | Cambio |
|---------|--------|
| `xsd/checksums.txt` | Pasó de 5 a **15** entradas (oficiales); nueva cabecera explicando la distinción oficial/parcheado; fecha de verificación 2026-08-11 |
| `scripts/check_dgii_schema.py` | Reescrito con 4 secciones y 3 archivos parcheados verificados (ver §6) |
| `docs/dgii/baseline.md` | Sección §5 reescrita con la tabla de trazabilidad de 15 XSD y notas de parches |
| `docs/dgii/ecf-types-matrix.md` | Columna XSD actualizada: 41-46 con XSD listo; RFCE/ARECF/ACECF/Semilla incorporados |

**Sin cambios de código de runtime:** `ecf_builder/*`, `ecf_signing/*`,
`ecf_dgii_client/*`, `ecf_api/*`, `ecf_data/*` intactos.

## 4. XSD incorporados y hashes

| Archivo | Hash oficial DGII | Hash local efectivo | checksums.txt | patches.json | Estado |
|---------|-------------------|---------------------|---------------|--------------|--------|
| e-CF 31 v.1.0.xsd | `6f2909a9…` | `58b1b933…` | ✓ | ✓ | PARCHEADO |
| e-CF 32 v.1.0.xsd | `151676df…` | `151676df…` | ✓ | — | Idéntico |
| e-CF 33 v.1.0.xsd | `087cd71b…` | `087cd71b…` | ✓ | — | Idéntico |
| e-CF 34 v.1.0.xsd | `6c62ebab…` | `6c62ebab…` | ✓ | — | Idéntico |
| e-CF 41 v.1.0.xsd | `eae1993c…` | `eae1993c…` | ✓ (nuevo) | — | Idéntico |
| e-CF 43 v.1.0.xsd | `776f0309…` | `776f0309…` | ✓ (nuevo) | — | Idéntico |
| e-CF 44 v.1.0.xsd | `19834f37…` | `19834f37…` | ✓ (nuevo) | — | Idéntico |
| e-CF 45 v.1.0.xsd | `030492cc…` | `030492cc…` | ✓ (nuevo) | — | Idéntico |
| e-CF 46 v.1.0.xsd | `e7f8613a…` | `e7f8613a…` | ✓ (nuevo) | — | Idéntico |
| e-CF 47 v.1.0.xsd | `14daf18f…` | `14daf18f…` | ✓ (añadido) | — | Idéntico |
| RFCE 32 v.1.0.xsd | `6aad5358…` | `e942feda…` | ✓ (nuevo) | ✓ | PARCHEADO |
| ARECF v1.0.xsd | `c6d18616…` | `c6d18616…` | ✓ (nuevo) | — | Idéntico |
| ACECF v.1.0.xsd | `072f65de…` | `5a8b9d13…` | ✓ (nuevo) | ✓ | PARCHEADO |
| Semilla v.1.0.xsd | `bebef203…` | `bebef203…` | ✓ (nuevo) | — | Idéntico |
| ANECF v.1.0.xsd | `af2e6a16…` | `af2e6a16…` | ✓ | — | Idéntico |

Fuente de verificación: portal oficial DGII, sección "Documentación Técnica (XSD)",
descargado el 2026-08-11 (hashes completos en `xsd/checksums.txt`).

## 5. Parches documentados (`xsd/patches.json`)

| Archivo | Motivo | Cambio |
|---------|--------|--------|
| e-CF 31 | Typo oficial: `name=" IndicadorServicioTodoIncluidoType"` (espacio inicial) → el QName no resuelve y lxml no compila el esquema | Eliminar el espacio inicial |
| RFCE 32 | Regex oficiales inválidas para XML Schema 1.0: `$` sin escapar en `[$0-9]` y 4 grupos no capturantes `(?:…)` (no soportados en XSD 1.0) | `[$0-9]`→`[0-9]`; `(?:`→`(` (misma semántica) |
| ACECF | Grupo no capturante `(?:20|20)` con alternativa duplicada (inválido en XSD 1.0) | `(?:20|20)\d{2}`→`20\d{2}` (años 2000–2099) |

**Nota ACECF:** si la intención del esquema era permitir 1900–2099 debería usarse
`(19|20)\d{2}`; se conserva la semántica escrita (`20…`). Revisar al implementar ACECF (F3).

## 6. Cambios al verificador (`scripts/check_dgii_schema.py`)

El script ahora descarga cada archivo **una sola vez** y ejecuta 4 verificaciones:

1. **XSD OFICIALES** — hash descargado vs `checksums.txt` (detección de cambios DGII).
2. **CONSISTENCIA** — `oficial_sha256` de `patches.json` vs `checksums.txt`.
3. **XSD PARCHEADOS** — hash efectivo del archivo local vs `efectivo_sha256`.
4. **XSD LOCALES SIN PARCHE** — el archivo local debe ser idéntico al oficial.
5. **COMPILACIÓN** — los 15 XSD locales deben compilar con `lxml.XMLSchema`.

Códigos de salida conservados: `0` todo OK · `1` algún XSD cambió/parche no coincide/no
compila · `2` no verificable (red o archivo ausente).

## 7. Validación de infraestructura (validator.py)

`ecf_builder/validator.py` es genérico (`e-CF {tipo} v.1.0.xsd`) y el slot de firma
(`<xs:any>` como hijo directo del elemento raíz) está presente y con la misma forma en
los **10 tipos**. Verificado: `_schema(tipo)` compila sin errores para 31, 32, 33, 34,
41, 43, 44, 45, 46, 47 y ANECF. **No se requirió ningún cambio en `validator.py`.**

## 8. Tests ejecutados y resultado

| Comando | Resultado |
|---------|-----------|
| `.venv/bin/pytest -q` (PostgreSQL explícito, 4m47s) | **343 passed, 2 skipped, 1 xfailed** |
| `.venv/bin/python scripts/check_dgii_schema.py` | **exit 0** — 15 oficiales ✓, 3 parches ✓, 15 compilan ✓ |
| `_schema(tipo)` 31–47 + ANECF | 11/11 compilan sin errores |

**Regresiones: ninguna.** El conteo es idéntico al baseline (343 passed / 2 skipped /
1 xfailed). Los 2 skipped corresponden a los tests de integración `integration` y el
xfailed es preexistente.

## 9. Incompatibilidades documentadas (XSD oficiales DGII)

1. **e-CF 31** no compila con lxml (typo oficial) → **requiere parche** (ya existía, ahora formalizado).
2. **RFCE 32** no compila (regex XSD 1.0 inválidas: `$` y `(?:…)`) → **parcheado en F1**.
3. **ACECF** no compila (`(?:20|20)`) → **parcheado en F1** (semántica de años 2000–2099).
4. Los XSD 32, 33, 34, 41, 43, 44, 45, 46, 47, ARECF, ANECF y Semilla compilan **sin cambios**.

## 10. Riesgos restantes

- **ACECF `20\d{2}`:** posible intención `(19|20)`; confirmar contra la descripción
  técnica DGII al implementar ACECF en F3.
- **Dependencia de red:** `check_dgii_schema.py` requiere acceso al portal DGII;
  durante mantenimientos la DGII devuelve 502 (transitorio, re-ejecutar).
- **Parches como archivos en disco:** si se descargan XSD por encima de `xsd/` se
  perderían los parches; el verificador detecta la divergencia en la sección 3/4.

## 11. Conclusión

Fase 1 **completa y limpia**: XSD completos (15/15), trazabilidad explícita
(oficial/parcheado/hash/motivo), verificador ampliado y **cero regresiones**.
Sin modificaciones a builders 31–34, firma, autenticación, cliente DGII, secuencias,
contingencia, modelos ni APIs.

> Condición para F2 cumplida: **funcionalidad nueva + cero regresiones**.
