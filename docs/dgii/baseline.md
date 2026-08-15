# Baseline — Estado actual del motor (Fase 0 · Auditoría)

> Fecha: 2026-08-11 · Rama: `main` · Commit: `6c6bfa6` · Working tree: limpio

Documento de referencia que fija el punto de partida antes de cualquier cambio.
Define el inventario de código, pruebas, XSD y servicios para que las matrices
de cumplimiento sean verificables.

---

## 1. Suite de pruebas

| Métrica | Valor |
|---------|-------|
| Resultado | **343 passed, 0 failed, 2 skipped, 1 xfailed** |
| Duración | ~4m38s (PostgreSQL explícito) |
| Backend | PostgreSQL 16 (docker `auron-ecf-engine-db-1`) |
| Test files | 27 + `conftest.py` (raíz y `tests/`) |

**Comando reproducible:**

```bash
export DJANGO_SECRET_KEY=<clave>
export DB_ENGINE=django.db.backends.postgresql
export DB_NAME=auron_ecf_test DB_USER=auron DB_PASSWORD=auron_dev_2026 \
       DB_HOST=localhost DB_PORT=5432
.venv/bin/pytest -q
```

**Quirk de entorno (documentado):** `auron_ecf/settings.py:16-34` sondea PostgreSQL
con `DB_PASSWORD=""` cuando `DB_ENGINE` no está definido. Como el contenedor exige
contraseña, el probe falla y el motor cae a SQLite (`settings.py:113`). Sin las
variables `DB_*` la suite corre sobre SQLite y el test de concurrencia de secuencias
`tests/test_data_models.py:191` falla por lock de tabla. **Siempre ejecutar con las
variables de entorno explícitas.**

---

## 2. Inventario de módulos

| Módulo | Responsabilidad | Archivos clave |
|--------|-----------------|----------------|
| `ecf_data/` | Modelos multi-tenant, cifrado Fernet, lógica de negocio | `models.py` (877 líneas), migraciones |
| `ecf_builder/` | Construcción/validación XML e-CF, ARECF, ANECF | `builder.py`, `models.py`, `validator.py`, `fiscal.py`, `validators.py`, `acuse.py`, `anulacion.py`, `dms_catalog.py` |
| `ecf_signing/` | Firma XMLDSIG enveloped (RSA-SHA256), PKCS12 | `signer.py`, `certificate_loader.py` |
| `ecf_dgii_client/` | Comunicación HTTP con servicios DGII | `client.py`, `retry.py`, `rate_limiter.py`, `exceptions.py` |
| `ecf_api/` | API REST, permisos, webhooks, reportes, health | `views.py` (2251 líneas), `serializers.py`, `urls.py`, `reports.py`, `views_*.py` |
| `auron_ecf/` | Settings del proyecto | `settings.py` (251 líneas), `urls.py` |

**Decisiones de diseño ya confirmadas (ver `NOTES.md`):**
- La DGII usa **XMLDSIG enveloped puro, NO XAdES-BES**. El `DigestValue` exige los
  atributos `xmlns` de la raíz ordenados alfabéticamente (`_sort_xmlns_attrs()`,
  `ecf_signing/signer.py`).
- `signxml` quedó descartado (sigue en deps sin uso — limpiar).

---

## 3. Modelos de datos (`ecf_data/models.py`)

| Modelo | Propósito | Notas |
|--------|-----------|-------|
| `Tenant` | Empresa contribuyente | RNC único, `ambiente` (1 Testecf, 2 Certecf, 3 eCF), caché `dgii_token` + expiración |
| `CertificadoDigital` | Certificado .p12 por tenant | Bytes y contraseña cifrados con Fernet (`ECF_CERT_ENCRYPTION_KEY`); rotación con un solo `activo` por tenant |
| `SecuenciaNCF` | Rango e-NCF autorizado | `reservar_siguiente_numero()` con `select_for_update()` (ROW lock PG) |
| `DocumentoECF` | e-CF emitido | Máquina de estados `borrador→firmado→enviado→aceptado/rechazado/observado`, `pendiente_verificar`, `anulado`, `en_contingencia`; XML unsigned/signed en BinaryField |
| `UserProfile` | Usuario ↔ tenant + rol | Roles: super_admin, tenant_admin, emisor, lector |
| `AuditLog` | Auditoría | acción, recurso, IP, user-agent, cambios JSON |
| `Alert` | Alertas | tipos: cert expiring/expired, dgii_down, retry_exhausted, contingencia vencida, errores repetitivos |
| `WebhookSubscription` | Notificaciones POST | Firma HMAC-SHA256 |
| `DocumentoECFRecibido` | e-CF recibido | Campos de ARECF: `acuse_estado`, `acuse_xml`, `acuse_respuesta` |
| `RegistroContingencia` | Entrada/salida contingencia | Modalidad total/parcial; constraint: una activa por tenant |

`TipoDocumento` ya declara los choices 31–47 (compatible con el `TipoeCFType` de la
DGII); los campos de documento aceptan cualquier entero 1-99 sin migración.

---

## 4. API REST

Proyecto (`auron_ecf/urls.py`): `admin/`, `api/`, `login/`, `ui/dashboard/`,
`ui/certificados/`, `ui/historial/`, `ui/alertas/`.

`ecf_api/urls.py` (router): `tenants`, `certificados`, `secuencias`, `documentos`,
`webhooks`; más `schema/`, `docs/`, `redoc/`, `auth/`, `recibir/` (+`{id}/acuse/`),
`build/{tipo}/`, `anulaciones/`, `catalogos/`, `export/{id}/`, `export/historial/{tenant_id}/`,
y health: `/api/health/`, `/ready/`, `/live/`, `/metrics/`.

Acciones destacadas de `DocumentoECF` (`ecf_api/views.py`): firmar, enviar,
consultar-estado, rechazar, anular, contingencia, reenvío (simple y directo, `reenvio.py`).

---

## 5. XSD (verificación contra DGII oficial — 2026-08-11)

Se descargaron los XSD desde la página oficial
[Documentación Técnica (XSD)](https://dgii.gov.do/cicloContribuyente/facturacion/comprobantesFiscalesElectronicosE-CF/Paginas/documentacionSobreE-CF.aspx)
y se compararon SHA256 con los archivos locales.

**Trazabilidad (Fase 1):** `xsd/checksums.txt` registra los **15 hashes oficiales**;
`xsd/patches.json` documenta cada archivo **parcheado** (hash oficial, hash efectivo y
motivo); `scripts/check_dgii_schema.py` distingue XSD oficial / parcheado / local
sin parche / compilación (ver `docs/dgii/phase-1-report.md`).

| Archivo local | Hash local (efectivo) | Hash oficial DGII | checksums.txt | Estado |
|---------------|-----------------------|-------------------|---------------|--------|
| `e-CF 31 v.1.0.xsd` | `58b1b933…` | `6f2909a9…` | `6f2909a9…` | **PARCHEADO¹** |
| `e-CF 32 v.1.0.xsd` | `151676df…` | `151676df…` | `151676df…` | ✓ Idéntico |
| `e-CF 33 v.1.0.xsd` | `087cd71b…` | `087cd71b…` | `087cd71b…` | ✓ Idéntico |
| `e-CF 34 v.1.0.xsd` | `6c62ebab…` | `6c62ebab…` | `6c62ebab…` | ✓ Idéntico |
| `e-CF 41 v.1.0.xsd` | `eae1993c…` | `eae1993c…` | `eae1993c…` | ✓ Idéntico (nuevo) |
| `e-CF 43 v.1.0.xsd` | `776f0309…` | `776f0309…` | `776f0309…` | ✓ Idéntico (nuevo) |
| `e-CF 44 v.1.0.xsd` | `19834f37…` | `19834f37…` | `19834f37…` | ✓ Idéntico (nuevo) |
| `e-CF 45 v.1.0.xsd` | `030492cc…` | `030492cc…` | `030492cc…` | ✓ Idéntico (nuevo) |
| `e-CF 46 v.1.0.xsd` | `e7f8613a…` | `e7f8613a…` | `e7f8613a…` | ✓ Idéntico (nuevo) |
| `e-CF 47 v.1.0.xsd` | `14daf18f…` | `14daf18f…` | `14daf18f…` | ✓ Idéntico (checksum añadido) |
| `RFCE 32 v.1.0.xsd` | `e942feda…` | `6aad5358…` | `6aad5358…` | **PARCHEADO²** |
| `ARECF v1.0.xsd` | `c6d18616…` | `c6d18616…` | `c6d18616…` | ✓ Idéntico (nuevo) |
| `ACECF v.1.0.xsd` | `5a8b9d13…` | `072f65de…` | `072f65de…` | **PARCHEADO³** |
| `Semilla v.1.0.xsd` | `bebef203…` | `bebef203…` | `bebef203…` | ✓ Idéntico (nuevo) |
| `ANECF v.1.0.xsd` | `af2e6a16…` | `af2e6a16…` | `af2e6a16…` | ✓ Idéntico |

**Notas de parches (detalle en `xsd/patches.json`):**

¹ **e-CF 31:** el archivo oficial tiene el typo `name=" IndicadorServicioTodoIncluidoType"`
(espacio inicial), que impide compilar el esquema con lxml. El archivo local corrige el nombre.

² **RFCE 32:** el oficial usa regex inválidas para XML Schema 1.0: `$` sin escapar en
`[$0-9]` y grupos no capturantes `(?:…)` (4 ocurrencias). El parche elimina `$` y
convierte los grupos a capturantes, preservando la semántica.

³ **ACECF:** el oficial usa `(?:20|20)` (grupo no capturante con alternativa duplicada).
El parche lo normaliza a `20\d{2}` (años 2000–2099); si la intención era 1900–2099,
ajustar a `(19|20)\d{2}` al implementar ACECF.

**Nota sobre `check_dgii_schema.py`:** la versión original comparaba solo el hash
descargado contra `checksums.txt`; la versión de Fase 1 además verifica que los
archivos locales parcheados coincidan con su hash efectivo y que todos los XSD compilen.

---

## 6. Servicios DGII integrados (`ecf_dgii_client/client.py`)

| Servicio | Función | Endpoint | Estado |
|----------|---------|----------|--------|
| Semilla | `_fetch_seed` | `/autenticacion/api/autenticacion/semilla` | ✓ |
| Validar semilla (token) | `_validate_seed` → `get_access_token(_with_expiry)` | `/autenticacion/api/autenticacion/validarsemilla` | ✓ |
| Recepción e-CF | `submit_ecf` | `/recepcion/api/facturaselectronicas` | ✓ |
| Anulación de rangos | `anular_ecf` | `/anulacionrangos/api/operaciones/anularrango` | ✓ |
| Consulta resultado (trackid) | `query_result_by_trackid` | `/consultaresultado/api/consultas/estado` | ✓ |
| Consulta trackids | `query_trackids` | `/consultatrackids/api/trackids/consulta` | ✓ |
| Consulta estado | `query_status` | `/consultaestado/api/consultas/estado` | ✓ |
| RFCE | `submit_rfce` | `/recepcionfc/api/recepcion/ecf` (base `fc.dgii.gov.do`) | ✓ |
| ARECF (al emisor) | `submit_arecf` | `/fe/recepcion/api/ecf` (base `emisorreceptor`) | ✓ |

Bases: `testecf`/`certecf`/`ecf` en `ecf.dgii.gov.do` + `fc.dgii.gov.do`.

**Servicios oficiales NO integrados:** Consulta Directorio de emisores, Timbre Fiscal,
Timbre Fiscal FC, Estatus de Servicios, ACECF (Aprobación Comercial).

---

## 7. Cobertura de tipos e-CF

| Tipo | XSD local | Builder | Modelo dataclass | Tests | Estado |
|------|-----------|---------|------------------|-------|--------|
| 31 Factura de Crédito Fiscal | ✓ (patcheado) | `build_ecf31` | `ECF31` | ✓ | Implementado |
| 32 Factura de Consumo | ✓ | `build_ecf32` | `ECF32` | ✓ | Implementado |
| 33 Nota de Débito | ✓ | `build_ecf33` | `ECF33` | ✓ | Implementado |
| 34 Nota de Crédito | ✓ | `build_ecf34` | `ECF34` | ✓ | Implementado |
| 41 Compras | ✗ | — | — | — | **Falta** |
| 43 Gastos Menores | ✗ | — | — | — | **Falta** |
| 44 Regímenes Especiales | ✗ | — | — | — | **Falta** |
| 45 Gubernamental | ✗ | — | — | — | **Falta** |
| 46 Exportaciones | ✗ | — | — | — | **Falta** |
| 47 Pagos al Exterior | ✓ (oficial, sin checksum) | — | — | — | **Solo XSD** |

Ver `docs/dgii/ecf-types-matrix.md`.

---

## 8. Limitaciones conocidas (documentadas en código)

- **Idempotencia** (`ecf_api/idempotency.py`): dict en memoria con TTL 3600.
- **Batch** (`ecf_api/batch_tasks.py`): resúmenes de envío en memoria.
- **Métricas** (`ecf_api/health.py`): contadores en memoria (thread-safe).
- Todos los docstrings indican que en producción deberían migrar a Redis/DB.
