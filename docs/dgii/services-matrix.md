# Matriz de Servicios DGII (Fase 0 · Auditoría)

> Fecha: 2026-08-11 · Referencia: `Descripcion Tecnica Servicios DGII.pdf` y
> `Descripcion Tecnica Emisores Electronicos.pdf` (portal DGII, mod. 2026-05-29).
> Implementación en `ecf_dgii_client/client.py`. Bases: `https://ecf.dgii.gov.do/{testecf|certecf|ecf}`.

| # | Servicio DGII | Función cliente | Endpoint | Base | Estado | Evidencia |
|---|---------------|-----------------|----------|------|--------|-----------|
| 1 | Autenticación — Semilla | `_fetch_seed` | `GET /autenticacion/api/autenticacion/semilla` | ecf | **IMPLEMENTED** | `client.py:138` |
| 2 | Autenticación — Validar semilla (token) | `_validate_seed`, `get_access_token`, `get_access_token_with_expiry` | `POST /autenticacion/api/autenticacion/validarsemilla` | ecf | **IMPLEMENTED** | `client.py:172,91,121` |
| 3 | Recepción de e-CF | `submit_ecf` | `POST /recepcion/api/facturaselectronicas` | ecf | **IMPLEMENTED** | `client.py:274` |
| 4 | Anulación de rangos de e-CF | `anular_ecf` | `POST /anulacionrangos/api/operaciones/anularrango` | ecf | **IMPLEMENTED** | `client.py:345` |
| 5 | Consulta de Resultado por TrackId | `query_result_by_trackid` | `GET /consultaresultado/api/consultas/estado` | ecf | **IMPLEMENTED** | `client.py:419` |
| 6 | Consulta de TrackIds (por RNC+e-NCF) | `query_trackids` | `GET /consultatrackids/api/trackids/consulta` | ecf | **IMPLEMENTED** | `client.py:466` |
| 7 | Consulta de Estado | `query_status` | `GET /consultaestado/api/consultas/estado` | ecf | **IMPLEMENTED** | `client.py:514` |
| 8 | Recepción de Resumen Factura Consumo (RFCE) | `submit_rfce` | `POST /recepcionfc/api/recepcion/ecf` | fc.dgii.gov.do | **IMPLEMENTED** | `client.py:576` |
| 9 | Envío de ARECF al emisor (emisor→receptor) | `submit_arecf` | `POST /fe/recepcion/api/ecf` | ecf/emisorreceptor | **IMPLEMENTED** | `client.py:647` |
| 10 | **Consulta Directorio de Emisores** | — | — | ecf | **MISSING** | solo docstring (`client.py:659`, `serializers.py:583`) |
| 11 | **Timbre Fiscal** | — | — | ecf | **MISSING** | — |
| 12 | **Timbre Fiscal FC** | — | — | fc | **MISSING** | — |
| 13 | **Estatus de Servicios** (mantenimiento) | — | — | ecf | **MISSING** | — |
| 14 | **ACECF (Aprobación Comercial)** | — | — | ecf | **MISSING** | — |

## Robustez del cliente

| Capacidad | Detalle | Evidencia |
|-----------|---------|-----------|
| Retry con backoff exponencial | `MAX_RETRIES=3`, `BASE_DELAY=1.0`, `MAX_DELAY=10.0`, jitter 0.2; **sin** reintento en timeout de envío (resultado incierto → `PENDIENTE_VERIFICAR`) | `retry.py` |
| Rate limiting | Semáforo de 5 llamadas concurrentes | `rate_limiter.py` |
| Jerarquía de excepciones | `SeedFetchError`, `SeedSignError`, `ECFSubmitError`, etc. | `exceptions.py` |
| Caché de token DGII | `Tenant.dgii_token` + `dgii_token_expira_en` (`dgii_token_vigente()`) | `ecf_data/models.py:167` |
| Anti-duplicados | Idempotencia por `(document_id, tenant_id)` TTL 3600 (en memoria) | `ecf_api/idempotency.py` |
| Anti-doble-anulación | Revisión de estado + respuesta DGII antes de anular | `ecf_api/views.py` (acción anular) |

## Observaciones

- El **Directorio de Emisores** es la única vía oficial para obtener la `url_receptor`
  de un emisor al enviar ARECF; hoy se recibe como parámetro de entrada
  (`serializers.py:599`), lo que impide el envío automático de acuses sin configuración manual.
- **Timbre/Timbre FC/Estatus/ACECF** no tienen función ni endpoint definido en el cliente.
- El **ACECF** (Aprobación Comercial) tiene XSD oficial publicado por la DGII; su flujo
  complementa al ARECF en la recepción entre contribuyentes.
