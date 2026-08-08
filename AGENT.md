# AGENT.md — auron-ecf-engine

## Qué es este proyecto
Motor de facturación electrónica (e-CF) para República Dominicana,
multi-tenant y autónomo. Este repositorio contiene exclusivamente lo
relevante a la DGII: construcción y validación de XML, firma digital,
cliente HTTP de los endpoints de la DGII, modelos multi-tenant
(tenant, certificados, secuencias, documentos) y una API REST que
exponen todo lo anterior. Es una plataforma independiente y
multi-tenant: cualquier sistema de facturación puede consumirla vía su
API. No depende de ningún otro proyecto ni cliente concreto.

## Estado actual del proyecto
**Última sesión — Flujo de contingencia DGII completo + Acuse de Recibo (ARECF) implementado. 327 tests verdes (PostgreSQL).**

- **Acuse de Recibo (ARECF)**: el receptor responde al emisor confirmando la
  recepción de su e-CF (formato DGII "Formato Acuse de Recibo v1.0").
  - `ecf_builder/acuse.py` — **nuevo**: builder `build_acuse_xml` / `acuse_to_xml`.
    Raíz **`ARECF`**, `<DetalleAcusedeRecibo>` con `Version`="1.0",
    `RNCEmisor`, `RNCComprador` (el receptor), `eNCF` (13 chars),
    `Estado` (0=recibido, 1=no recibido), `CodigoMotivoNoRecibido`
    (condicional a Estado=1: 1 Error de especificación, 2 Error de Firma
    Digital, 3 Envío duplicado, 4 RNC Comprador no corresponde) y
    `FechaHoraAcuseRecibo` (dd-MM-AAAA HH:mm:ss). Exportado como
    `ecf_builder.acuse_recibo_xml`. Se firma con
    `sign_ecf(inject_fecha_hora_firma=False)`.
  - `ecf_dgii_client/client.py::submit_arecf` — **nuevo**: envía el ARECF
    firmado al emisor. En testecf usa el servicio **Emisor-Receptor** de la
    DGII (`/testecf/emisorreceptor/fe/recepcion/api/ecf`); en certificación/
    producción requiere `url_receptor` (URL de recepción del emisor, del
    Directorio DGII) porque fuera de testecf no hay endpoint simulado.
  - `ecf_data/models.py::DocumentoECFRecibido` — nuevos campos `acuse_estado`
    (pendiente/enviado/error), `acuse_xml`, `acuse_enviado_en`, `acuse_respuesta`
    + métodos `marcar_acuse_enviado` / `marcar_acuse_error`.
    Migración `0009`.
  - Endpoint **`POST /api/recibir/{id}/acuse/`** — `EnviarAcuseView`
    (`ecf_api/views.py`): construye el ARECF con el RNC del tenant receptor
    y el certificado .p12 activo, lo firma y lo envía al emisor. Body:
    `estado` ("0"/"1"), `motivo_no_recibido` (obligatorio si estado="1"),
    `url_receptor` (opcional), `enviar` (bool, default true; si false solo
    genera+firma y devuelve `acuse_xml_b64`). Estado del acuse queda
    persistido en el e-CF recibido.
- **Contingencia FE (Instructivo DGII implementado)**: `ecf_data/models.py::RegistroContingencia` —
  declaración de entrada/salida de contingencia por tenant (modalidad Total/Parcial, motivo
  falta_conectividad/imposibilidad_emitir, único activo a la vez por constraint único). API en
  `ecf_api/views.py::TenantViewSet`:
  - `GET  /api/tenants/{id}/contingencia-activa/` — registro activo o `null`
  - `GET  /api/tenants/{id}/contingencia-historico/` — histórico de contingencias
  - `POST /api/tenants/{id}/contingencia-entrada/` — inicia contingencia (Total/Parcial + descripción)
  - `POST /api/tenants/{id}/contingencia-salida/` — cierra la activa y reporta `pendientes_reenvio`
  - Mientras la contingencia está activa, `POST /api/build/{tipo}/` **fuerza
    `IndicadorEnvioDiferido=1`** en el XML (flujo offline de la DGII) y responde
    `en_contingencia` + `indicador_envio_diferido`.
  - `Representación Impresa` incluye la **leyenda oficial DGII** en recuadro dorado:
    "e-CF emitido en modalidad de Contingencia..." cuando `IndicadorEnvioDiferido=1`
    o estado `EN_CONTINGENCIA`.
  - `batch-enviar` ahora acepta docs **FIRMADO y EN_CONTINGENCIA** (reenvío tras salir).
  - Alerta `CONTINGENCIA_VENCIDA` (crítica) si un e-CF lleva >72h en contingencia
    (`ecf_api/alerts.py::check_contingencia_vencida`, registrada en `/api/alertas/check/`).
  - Plazos DGII (Decreto 587-24 Art. 40): envío ≤72h tras restablecer conexión;
    reemplazo de comprobantes no electrónicos ≤30 días; contingencia máx 15 días calendario.
- `ecf_builder/` tipos 31, 32, 33, 34 — tests en verde.
- `ecf_builder/anulacion.py` — **nuevo**: builder `build_solicitud_anulacion_xml` /
  `solicitud_anulacion_to_xml` para el servicio DGII `anulacionrangos`
  (Encabezado + DetalleAnulacion, ≤10 rangos, ortografía exacta DGII).
  Raíz **`ANECF`** (constante `ANULACION_ROOT_ELEMENT`) y `Version` **"1.0"**
  **confirmadas por el XSD oficial "ANECF v.1.0"** descargado de la página de
  documentación e-CF de la DGII (guardado en `xsd/ANECF v.1.0.xsd`). Incluye el
  wrapper `<Secuencias>` (requerido por el XSD) alrededor de desde/hasta. XML se
  firma con `sign_ecf(inject_fecha_hora_firma=False)` (cae en el `<xs:any>`
  final del XSD). Validación XSD en `ecf_builder/validator.py::validate_anulacion`.
- `ecf_dgii_client/` — **contrato de anulación corregido**: `anular_ecf`
  ahora recibe `(signed_xml, token)` y envía **XML firmado vía multipart** a
  `/anulacionrangos/api/operaciones/anularrango` (antes: JSON inválido a
  `/recepcion/api/anulacion`). El servicio SOLO anula e-NCF no usados.
- `ecf_api/` — acción `anular` reescrita: un e-CF **aceptado** se anula emitiendo
  una **Nota de Crédito Electrónica (tipo 34)** que referencia al original
  (helper `_datos_nota_credito` parsea `xml_unsigned` del documento).
  Pipeline: reservar e-NCF 34 → construir → firmar → `submit_ecf` → persistir
  la NC como `DocumentoECF` tipo 34 → `marcar_anulado`. Respuesta incluye
  `nota_credito` con la NC emitida.
- **Representación Impresa**: `ecf_api/representacion.py` — genera el PDF del
  comprobante físico desde `doc.xml_unsigned` (SIEMPRE consistente con lo enviado
  a DGII, tipos 31/32/33/34). Incluye cabecera del emisor, datos del comprobante
  (e-NCF, fechas, estado, Track ID), comprador, detalle de bienes/servicios,
  totales (gravado, exento, ITBIS, Propina Legal como impuesto adicional) y
  referencia al original para ND/NC. Endpoint:
  `GET /api/export/{id}/representacion/` (PDF descargable, permisos IsLector).
  Usa reportlab (ya en requirements). No requiere internet (local-first).
- `ecf_data/` — Django models multi-tenant (6 modelos):
  - `Tenant`, `CertificadoDigital`, `SecuenciaNCF`, `DocumentoECF`
  - `DocumentoECFRecibido` — e-CFs recibidos de otros contribuyentes
  - `WebhookSubscription` — suscripciones a notificaciones de estado
  - Fernet encryption con soporte `memoryview` (PostgreSQL `BinaryField`)
  - `select_for_update()` con test de concurrencia real en PostgreSQL
  - Admin registrado, migraciones 0001 y 0002 aplicadas
- `ecf_api/` — API REST completa con DRF:
  - JWT Auth: `/api/auth/login/`, `/api/auth/refresh/`, `/api/auth/me/`
  - CRUD: `/api/tenants/`, `/api/certificados/`, `/api/secuencias/`, `/api/documentos/`
  - Acciones documentos: firmar, enviar, aceptar, rechazar, contingencia, consultar-estado
  - **RFCE**: `POST /api/documentos/{id}/rfce/` — envía tipo 32 como RFCE
  - **Batch enviar**: `POST /api/documentos/batch-enviar/` — envía múltiples docs firmados
  - **Receptor**: `POST /api/recibir/` — recibe e-CF de otros contribuyentes (XML o base64)
  - **Catálogos**: `GET /api/catalogos/`, `GET /api/catalogos/{nombre}/`
  - **Export XML**: `GET /api/export/{id}/` — descarga XML de un documento
  - **Historial**: `GET /api/export/historial/{tenant_id}/` — historial de docs como JSON
  - **Webhooks CRUD**: `/api/webhooks/` — suscripciones a notificaciones de estado
  - Build XML: `POST /api/build/{31,32,33,34}/` — JSON → XML sin firmar
  - Upload cert .p12 (base64) → cifrado Fernet automático
  - SecuenciaNCF: `POST /api/secuencias/{id}/reservar/` → número NCF
- `ecf_api/webhooks.py` — Dispatch de webhooks:
  - `dispatch_webhooks(doc, event)` — POST a URLs suscritas tras cambio de estado
  - Payload: evento + datos del documento + dgii_response
  - Firma HMAC-SHA256 via `X-Webhook-Signature` header
  - Manejo de timeout (5s) y errores, logging de fallos
  - Dispatch automático en: enviar, rfce, batch_enviar, aceptar, rechazar, consultar_estado
- OpenAPI 3.0.3 Schema (`drf-spectacular`):
  - `schema.json` + `schema.yaml` — 28 paths, 37 schemas, 0 errors
  - Swagger UI: `/api/docs/`, ReDoc: `/api/redoc/`
  - Todos los endpoints documentados con summaries, tags, descriptions
  - Tags: Auth, Tenants, Certificados, Secuencias NCF, Documentos e-CF,
    Receptor, Build XML, Catálogos, Export, Webhooks
  - Enum overrides: EstadoDocumento, EstadoCertificado, AmbienteDGII, TipoDocumento
- Tests: 327 passed, 1 skipped (en PostgreSQL via Docker).
  - `tests/test_anulacion_builder.py` — 15 tests del builder de anulación de rangos
    (incl. validación contra el XSD oficial `ANECF v.1.0`)
  - `tests/test_anulacion_observado.py` — anulación vía NC tipo 34 + observado
  - `tests/test_representacion.py` — 12 tests de la Representación Impresa (PDF),
    del endpoint `/api/export/{id}/representacion/` y de la leyenda de contingencia
  - `tests/test_contingencia.py` — 22 tests del flujo de contingencia DGII:
    modelo `RegistroContingencia`, API entrada/salida/activa/histórico,
    `IndicadorEnvioDiferido=1` forzado al construir, reenvío con batch-enviar,
    alerta `CONTINGENCIA_VENCIDA` (72h)
  - 13 tests de webhook dispatch (unit + integración con API)
  - 39 tests Fase 8 (receptor, catálogos, export, webhooks CRUD, RFCE, batch)
  - 1 skipped: `test_sign_ecf_produces_valid_structure` (certificado de test)
  - 2 deselected: tests de integración con DGII real (`-m "not integration"`)
- PostgreSQL 16 via Docker Compose (`docker-compose.yml` incluido).
- Auto-detection: `settings.py` detecta PG automáticamente, fallback a SQLite.

Pendiente:
- **CRÍTICO**: Implementar aislamiento multi-tenant (decidir diseño User→Tenant)
- Obtener certificado de PSC autorizada para probar flujo completo.
- Desarrollar frontend/POS que consuma la API.
- Exportar colección Postman desde schema OpenAPI

## Fase actual: Fase 8 ✅ Completa — Nuevos endpoints API + OpenAPI spec

## Auditoría de multi-tenancy (2026-07-11)

**Hallazgo CRÍTICO: NO existe aislamiento multi-tenant en la API.**

- No hay relación User → Tenant (sin campo FK, middleware, ni JWT claim)
- Todos los ViewSets exponen datos cross-tenant (13 vulnerabilidades):
  - TenantViewSet, CertificadoDigitalViewSet, SecuenciaNCFViewSet, DocumentoECFViewSet: listan todos los registros
  - Serializers接受 arbitrary `tenant` in body (puedes crear docs en cualquier tenant)
  - ExportDocumentoView/ExportHistorialView: sin filtrado de tenant
  - SSRF potencial via URLs de webhooks sin validación
- `dispatch_webhooks()` filtra correctamente por `doc.tenant`
- `CertificadoDigitalReadSerializer` omite cert content correctamente
- **Pendiente decisión del usuario**: FK simple User→Tenant vs tabla multi-tenant UserTenant

## Auditoría de fuentes de endpoints (2026-07-11)

Todos los endpoints provienen de `Descripcion Tecnica Servicios DGII.pdf`
(extraído con pdftotext). Las referencias son a la línea del archivo
de texto extraído y la sección del documento original.

| Función | Endpoint | Fuente: línea del txt / sección del PDF |
|---|---|---|
| `submit_ecf()` | `POST /recepcion/api/facturaselectronicas` | Línea 419 — sección "Recepción de e-CF" (pág. ~13) |
| `query_result_by_trackid()` | `GET /consultaresultado/api/consultas/estado?trackid=` | Línea 783 — sección "Consulta de resultado e-CF" (pág. ~22) |
| `query_trackids()` | `GET /consultatrackids/api/trackids/consulta?rncemisor=&encf=` | Línea 1106 — sección "Consulta de trackId e-CF" (pág. ~30) |
| `query_status()` | `GET /consultaestado/api/consultas/estado?rncemisor=&ncfelectronico=...` | Línea 958 — sección "Consulta de estado e-CF" (pág. ~27) |
| `submit_rfce()` | `POST fc.dgii.gov.do/.../recepcionfc/api/recepcion/ecf` | Línea 525 — sección "Recepción RFCE" (pág. ~16) |

**Nota sobre `query_status()` vs `query_result_by_trackid()`**: son
servicios distintos confirmados en secciones distintas del mismo PDF.
`consultaresultado` usa TrackId como parámetro; `consultaestado` usa
RNC emisor + eNCF. No es una variación fabricada.

## Reglas fijas del proyecto (no cambian entre fases)
- Stack: Python >=3.12, lxml, cryptography, pytest, httpx, Django 6.0.7, DRF 3.17, simplejwt 5.5, psycopg2-binary, drf-spectacular>=0.27.
- PostgreSQL 16 (Docker Compose) para tests y producción. SQLite como fallback automático.
- Nunca loguear, imprimir, ni exponer en mensajes de error: contraseñas
  de certificados, contenido de claves privadas, ni el .p12 en sí.
- Certificados .p12 cifrados con Fernet (ECF_CERT_ENCRYPTION_KEY) en reposo.
- Todo archivo de certificado (*.p12, *.pem) y cualquier .env va en
  .gitignore desde el primer commit.
- No inventar la estructura de firma ni del XML de e-CF basándose en
  estándares genéricos de otros países.
- Referencia externa permitida: github.com/victors1681/dgii-ecf (Node.js)
  — solo lectura, nunca como dependencia.

## Decisiones de diseño tomadas

- **Estructura de firma confirmada (no inventada)**: se extrajo del exe
  `App Firma Digital.exe` (strings del assembly .NET) y del `test.xml`
  del repo `victors1681/dgii-ecf`. La DGII usa XMLDSIG enveloped puro,
  **no XAdES-BES** — no hay `<SignedProperties>`. Algoritmos:
  RSA-SHA256 + C14N estándar + SHA256 digest.

- **Ordenamiento de `xmlns` para el DigestValue**: la DGII calcula el
  digest SHA-256 sobre el XML serializado con los atributos `xmlns` del
  elemento raíz ordenados alfabéticamente. **No está documentado** en el
  "Instructivo App Firma Digital" (que solo describe la UI: cargar XML,
  cargar cert, guardar firmado). Se descubrió por:
  1. Ingeniería inversa del exe .NET (strings de algoritmos).
  2. Comparación con `test.xml` del repo `victors1681/dgii-ecf`.
  3. El autor de ese repo documentó el descubrimiento en `Digest.ts`:
     "that trick took me three days to figure why the digested value
     did not match".
  Este ordenamiento es un paso **anterior** a C14N: normaliza el XML de
  entrada antes de calcular el digest. No reemplaza C14N — C14N se
  aplica después sobre `<SignedInfo>`. El ordenamiento solo afecta al
  elemento raíz (los xmlns del root). Si el `xml_builder` declara
  namespaces en otros niveles del árbol, no son afectados porque la
  DGII solo ordena los del root para el digest. Implementado en
  `_sort_xmlns_attrs()` en `signer.py`.

- **`signxml` no se usa en la implementación final**: la librería no
  permite controlar el orden de atributos xmlns ni la serialización
  exacta del DigestValue. Se implementó la firma manualmente con `lxml`
  + `cryptography`, que da control total sobre cada paso.

- **`FechaHoraFirma` inyectado automáticamente**: el exe de la DGII
  inserta este elemento antes de `<Signature>`. Si el XML de entrada no
  lo trae, `sign_ecf` lo agrega con la hora UTC-4 local de RD.
  Se puede desactivar con `inject_fecha_hora_firma=False` para XMLs
  que no lo requieren (ej: semilla de autenticación).

- **Certificado de prueba autogenerado**: el `SAMPLE_CERT.p12` del repo
  de referencia estaba vencido (2022). Se genera un certificado
  autofirmado válido hasta 2028 con contraseña `pass123`.

- **Estructura de carpetas plana**: `ecf_signing/` con 3 archivos de
  responsabilidad única. No se necesitó subdividir más para Fase 1.

- **`_relax_signature_slot()` en validator.py**: los XSD de la DGII
  incluyen `<xs:any minOccurs="1"/>` al final del elemento raíz (`ECF`,
  `ANECF`, ...) — es el slot donde va `<Signature>`. El builder genera
  XML sin firmar, así que `_relax_signature_slot()` relaja esa
  restricción a `minOccurs="0"` en memoria antes de validar. Relaja el
  `<xs:any>` de cualquier elemento declarado como hijo directo del
  `<xs:schema>` (cubre e-CF 31-34 y ANECF). Esto permite que el builder
  funcione independientemente del módulo de firma. **Verificado**: el
  XML firmado (resultado de build→sign) pasa la validación XSD original
  SIN relajación, porque `<Signature>` satisface el `<xs:any/>`.

- **`ecf_dgii_client/` módulo standalone**: separado de `ecf_signing` y
  `ecf_builder`, mismo patrón de responsabilidad única. Usa `httpx` para
  HTTP. Expone `get_access_token()` como API de alto nivel. Los tests
  de integración están marcados con `pytest.mark.integration` y se
  saltan sin red o certificado.

- **Django models multi-tenant (`ecf_data/`)**: Django 6.0.7 instalado.
  App `ecf_data` con 6 modelos:
  - `Tenant`: multi-tenant por RNC, con ambiente (PRUEBAS/PRODUCCION).
  - `CertificadoDigital`: .p12 y password cifrados con Fernet simétrico
    (`ECF_CERT_ENCRYPTION_KEY`). Helpers `encrypt_bytes`/`decrypt_bytes`.
  - `SecuenciaNCF`: secuencias de numeración NCF por tipo de documento.
    `reservar_siguiente_numero()` usa `select_for_update()` + `transaction.atomic()`.
    Validación: rango_inicio < rango_fin, proximo_numero dentro del rango
    (permite `rango_fin + 1` como sentinela de "agotada").
  - `DocumentoECF`: máquina de estados con transiciones explícitas.
    `xml_unsigned` y `xml_signed` como BinaryField (no se pierde encoding).
    `xml_signed` nunca se expone en `__str__`.
  - `DocumentoECFRecibido`: e-CF recibidos de otros contribuyentes.
    Parsea XML para extraer encf, rnc_emisor, monto_total, total_itbis.
    Estados: recibido → validado/rechazado. `unique_together = (tenant, encf)`.
  - `WebhookSubscription`: suscripciones a notificaciones de cambio de estado.
    `events` como JSONField, `sign_payload()` con HMAC-SHA256.
    `matches_event()` para verificar si un evento está suscrito.
  - `SecuenciaNCF.save()` llama `full_clean()` para validación en creación
    y actualización pública. `reservar_siguiente_numero()` bypassa esto con
    `update_fields` directo después de incrementar.

  **Concurrencia**: El test de concurrencia
  (`TestSecuenciaNCFConcurrency`) se salta automáticamente en SQLite
  (usa `os.environ["DB_ENGINE"]` para el check) y corre con
  PostgreSQL usando `SELECT ... FOR UPDATE` real con conexiones
  psycopg2 aisladas por proceso.

- **API REST completa (`ecf_api/`)**: Django REST Framework 3.17 con JWT
  (simplejwt 5.5). 5 ViewSets + 4 APIViews + 3 auth endpoints.
  - **JWT Auth**: Token de acceso (1h) + refresh (7d), sin blacklist.
  - **CertificadoDigital upload**: acepta .p12 en base64 + password plano.
    Se cifra inmediatamente con Fernet. El serializer de lectura NUNCA
    devuelve certificado ni contraseña.
  - **Build XML**: `POST /api/build/{tipo}/` construye XML desde JSON
    usando los builders existentes (ecf_builder). Retorna XML string +
    fecha_hora_firma.
  - **Acciones de documento**: firmar, enviar, aceptar, rechazar,
    contingencia, consultar-estado — cada una validando transiciones
    de estado antes de ejecutar.
  - **RFCE**: `POST /api/documentos/{id}/rfce/` — envía tipo 32 como RFCE
    (facturas de consumo < $250k) vía `submit_rfce()`.
  - **Batch enviar**: `POST /api/documentos/batch-enviar/` — envía múltiples
    documentos firmados a DGII. Retorna resultados por documento.
  - **Receptor**: `POST /api/recibir/` — recibe e-CF de otros contribuyentes.
    Parsea XML (o base64), extrae datos del emisor, almacena en
    `DocumentoECFRecibido`. Validación de duplicados por (tenant, encf).
  - **Catálogos**: `GET /api/catalogos/` (lista) y `GET /api/catalogos/{nombre}/`
    (detalle). Catálogos DGII: unidades_medida, tipos_pago, tipos_ingresos,
    indicador_facturacion, indicador_bien_servicio, codigo_modificacion.
  - **Export XML**: `GET /api/export/{id}/` — descarga el XML de un documento
    como archivo adjunto.
  - **Historial**: `GET /api/export/historial/{tenant_id}/` — historial
    completo de documentos de un tenant como JSON.
  - **Webhooks CRUD**: `/api/webhooks/` — suscripciones a notificaciones
    de cambio de estado. ModelSerializer con filtrado por tenant.
  - **Webhook dispatch**: `ecf_api/webhooks.py` — `dispatch_webhooks(doc, event)`
    envía POST con payload JSON + firma HMAC-SHA256 (`X-Webhook-Signature`).
    Se ejecuta automáticamente tras: enviar, rfce, batch_enviar, aceptar,
    rechazar, consultar_estado. Timeout 5s, manejo de errores con logging.
  - **SecuenciaNCF.reservar**: acción custom que llama `reservar_siguiente_numero()`
    y retorna el número reservado + si se agotó.
  - **DRFBrowsableAPI**: solo habilitable con env `DRFBrowsable=1`.
  - Tests en `tests/test_api.py`: 30 tests cubriendo auth CRUD, build
    XML, upload cert, reservar NCF, lifecycle de documento.
  - Tests en `tests/test_fase8.py`: 39 tests cubriendo receptor,
    catálogos, export, historial, webhooks, RFCE, batch.

- **PostgreSQL 16 (`Fase 7`)**: Docker Compose con `postgres:16-alpine`.
  - `docker-compose.yml` en raíz del proyecto. `docker compose up -d` arranca PG.
  - `psycopg2-binary` para el driver Python.
  - `settings.py` auto-detecta PostgreSQL al importar: si `DB_ENGINE` no
    está seteado y PG está disponible, lo configura automáticamente.
    Si PG no está disponible, fallback a SQLite.
  - **`memoryview` bug**: PostgreSQL `BinaryField` retorna `memoryview`
    en vez de `bytes`. Fernet no acepta `memoryview`. Solución:
    `decrypt_bytes()` y `decrypt_text()` convierten a `bytes` antes
    de descifrar.
  - **Concurrencia real**: `TestSecuenciaNCFConcurrency` ahora corre
    y pasa en PostgreSQL. Usa `multiprocessing.Process` con `fork()`
    y `psycopg2` raw (sin Django ORM) para total aislamiento de
    conexiones. Cada worker hace `SELECT ... FOR UPDATE` → verify
    que no hay números duplicados bajo carga paralela.
  - Tests se ejecutan contra `test_auron_ecf_test` (pytest-django
    crea/destruye la DB automáticamente).

## Preguntas abiertas / pendientes de validar con el humano

1. **[Bloqueante para producción] Certificado de PSC autorizada**: la
   DGII rechaza el certificado auto-firmado de test. Necesitamos un
   certificado de Procedimiento Tributario emitido por una PSC
   autorizada para avanzar a pre-certificación.

2. **[Resuelto 2026-07-11] Firma de semilla**: resuelto con
   `inject_fecha_hora_firma=False`. Ver `NOTES.md`.

3. **[Resuelto 2026-07-11] FechaHoraFirma timezone**: UTC-4 (hora local
   RD). Ver `NOTES.md`.

4. **[Resuelto] Certificado autofirmado**: solo para validación
   criptográfica. Ver `NOTES.md`.

5. **[Resuelto] Python 3.13 → 3.12**: bajado a `>=3.12`.
