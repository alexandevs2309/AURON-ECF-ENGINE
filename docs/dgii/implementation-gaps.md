# Brechas de Implementación y Plan por Fases (Fase 0 · Auditoría)

> Fecha: 2026-08-11 · Derivado de `baseline.md`, `compliance-matrix.md`,
> `ecf-types-matrix.md`, `services-matrix.md`.

## Brechas clasificadas

### CRITICAL

| ID | Brecha | Detalle | Impacto |
|----|--------|---------|---------|
| G1 | **Tipos 41–46 sin implementar** | Sin XSD local, builder, modelo ni tests (Compras, Gastos Menores, Regímenes Especiales, Gubernamental, Exportaciones) | Un emisor habilitado para esos comprobantes no puede emitirlos; cobertura DGII incompleta |
| G2 | **Tipo 47 sin builder** | XSD oficial presente pero sin builder/modelo/tests | No se puede emitir Pagos al Exterior (retención ISR obligatoria) |
| G3 | **XSD 47 fuera de trazabilidad** | No está en `xsd/checksums.txt` ni cubierto por `scripts/check_dgii_schema.py` | Un cambio de la DGII pasaría inadvertido y rompería validación |
| G4 | **XSD 31 patcheado sin registro** | El hash local (`58b1b933…`) difiere de `checksums.txt`; el patch (typo oficial) no está documentado ni cubierto por el script | `check_dgii_schema.py` da OK pero el archivo en uso no es el verificado; riesgo de sobrescritura del patch |

### HIGH

| ID | Brecha | Detalle |
|----|--------|---------|
| G5 | **Servicios DGII faltantes** | Directorio de Emisores, Timbre Fiscal, Timbre Fiscal FC, Estatus de Servicios, ACECF |
| G6 | **Estado en memoria** | Idempotencia (`idempotency.py`), batch (`batch_tasks.py`) y métricas (`health.py`) en dicts en memoria: se pierden al reiniciar y no son coherentes multi-worker |
| G7 | **Auto-detección de DB frágil** | `settings.py:16-34` sondea PG con `DB_PASSWORD=""`; si falla, la suite corre en SQLite y el test de concurrencia de secuencias falla (`test_data_models.py:191`) |

### MEDIUM

| ID | Brecha | Detalle |
|----|--------|---------|
| G8 | **Certificado de prueba no reproducible** | `tests/fixtures/test_certificate.p12` es local y gitignored; la CI no puede regenerarlo ni correr tests de firma |
| G9 | **Carrera en rotación de certificados** | `activate_renewal` (`views_renewal.py:81`) actualiza el activo sin `select_for_update()` |
| G10 | **Documentación técnica DGII no versionada** | Informe Técnico, Descripciones Técnicas (Servicios DGII / Emisores) e instructivos no están en el repo; los XSD oficiales de 41-46, RFCE, ARECF, ACECF y Semilla no están en `xsd/` |
| G11 | **ARECF/RFCE/Semilla sin XSD local** | La validación estructural depende del XSD; hoy solo se valida por estructura esperada en tests |

### LOW

| ID | Brecha | Detalle |
|----|--------|---------|
| G12 | **Dependencia muerta** | `signxml` sigue en deps sin usarse (decisión `NOTES.md`) |
| G13 | **Warnings de suite** | JWT con HMAC key corto (<32 bytes) en tests; sesión huérfana al teardown de DB de concurrencia |
| G14 | **PDF de reportes limitado** | `generate_documents_pdf` solo detalla 100 filas (`reports.py:198`) |

---

## Plan de implementación por fases

Cada fase respeta la regla de no romper contratos/firma/autenticación existentes:
todos los cambios llevan tests de regresión previos y verificación del baseline (343 passed).

| Fase | Objetivo | Alcance | Salidas |
|------|----------|---------|---------|
| **Fase 1** | Trazabilidad y XSD | Registrar checksum 47 + cobertura en `check_dgii_schema.py`; documentar el patch 31 (typo oficial); descargar y versionar XSD 41/43/44/45/46, RFCE 32, ARECF, ACECF y Semilla; versionar las descripciones técnicas DGII en `docs/dgii/ref/` | XSD completos + script actualizado + docs |
| **Fase 2** | Tipos e-CF faltantes | Builders + dataclasses para 41, 43, 44, 45, 46, 47 (`ecf_builder`), validación contra XSD local, tests por tipo. **Sin tocar 31-34 ni la firma** | 6 builders nuevos + tests |
| **Fase 3** | Servicios DGII faltantes | Directorio (consulta emisor por RNC → `url_receptor`), Timbre Fiscal, Timbre FC, Estatus de Servicios, ACECF. Cliente + endpoints + caché de token reutilizado | 5 servicios + tests + integración con ARECF |
| **Fase 4** | Persistencia distribuida | Migrar idempotencia, batch y métricas a Redis/DB | 3 módulos persistentes |
| **Fase 5** | Suite reproducible | Fix de auto-detección DB (env explícito o probe con contraseña de entornos), fixture de certificado regenerable vía script, limpieza de warnings y de `signxml` | CI verde sin quirks |
| **Fase 6** | Certificación real | Pruebas contra Testecf → Certecf con certificado de PSC autorizada; correr los 3 tests `integration` pendientes | Certificación e-CF completada |

> La **Fase 0 (auditoría) no modifica código**. La implementación comienza solo tras
> aprobar esta matriz y el plan de fases.
