# Arquitectura — auron-ecf-engine

## Visión General

Sistema multi-tenant de facturación electrónica para la República Dominicana. Sigue la arquitectura de módulos Django con separación clara de responsabilidades.

## Módulos

### `ecf_data/` — Capa de Datos

Responsabilidad: Modelos Django, lógica de negocio, cifrado de certificados.

**Modelos principales:**

| Modelo | Descripción |
|--------|-------------|
| `Tenant` | Empresa contribuyente (RNC, razón social, ambiente DGII) |
| `CertificadoDigital` | Certificado .p12 cifrado con Fernet (AES-128-CBC + HMAC-SHA256) |
| `SecuenciaNCF` | Secuencia NCF autorizada por la DGII con control de concurrencia (`select_for_update`) |
| `DocumentoECF` | Documento fiscal con máquina de estados, XML unsigned/signed, track_id |
| `UserProfile` | Vincula usuario Django a tenant + rol |
| `AuditLog` | Registro de auditoría (quién, qué, cuándo, IP) |
| `Alert` | Alertas del sistema (certificados por vencer, errores repetitivos) |
| `WebhookSubscription` | Suscripciones a notificaciones de cambio de estado |
| `DocumentoECFRecibido` | e-CF recibidos de otros contribuyentes |

**Cifrado de certificados:**

Los bytes del .p12 y la contraseña se cifran con Fernet usando la llave `ECF_CERT_ENCRYPTION_KEY`. Nunca se almacena en texto plano. En `__str__`, admin y logs solo se exponen metadatos.

**Concurrencia:**

`SecuenciaNCF.reservar_siguiente_numero()` usa `select_for_update()` dentro de `transaction.atomic()` para garantizar que dos ventas simultáneas nunca reciban el mismo número NCF.

### `ecf_builder/` — Construcción XML

Responsabilidad: Construir y validar XML de e-CF contra el XSD oficial de la DGII.

**Componentes:**

| Archivo | Descripción |
|---------|-------------|
| `models.py` | Modelos de datos para cada tipo (ECF31, ECF32, ECF33, ECF34): IdDoc, Emisor, Comprador, Totales, Item, InformacionReferencia |
| `builder.py` | Funciones `build_ecf31()`, `build_ecf32()`, etc. que construyen el árbol lxml |
| `validator.py` | Validación contra XSD oficial usando `lxml.etree.XMLSchema` |
| `exceptions.py` | ECFBuilderError, ECFValidationError, ECFMissingFieldError |

**Flujo:**

```
Modelos Pydantic-like → build_ecf31() → etree (árbol XML) → validate(root, 31) → bytes XML
```

**Tipos soportados:**

| Tipo | Descripción | Campos obligatorios especiales |
|------|-------------|-------------------------------|
| 31 | Factura de Crédito Fiscal | `FechaVencimientoSecuencia` |
| 32 | Factura de Consumo | — |
| 33 | Nota de Débito | `FechaVencimientoSecuencia` + `InformacionReferencia` |
| 34 | Nota de Crédito | `IndicadorNotaCredito` + `InformacionReferencia` |

### `ecf_signing/` — Firma Digital

Responsabilidad: Firmar documentos e-CF con XMLDSIG enveloped (RSA-SHA256 + C14N).

**Componentes:**

| Archivo | Descripción |
|---------|-------------|
| `signer.py` | `sign_ecf(xml_bytes, p12_bytes, password)` — Implementación manual con lxml + cryptography |
| `certificate_loader.py` | `get_cert_info(p12_bytes, password)` — Extrae CN, serial, vencimiento, thumbprint |
| `exceptions.py` | ECFSigningError, InvalidCertificatePasswordError, ExpiredCertificateError, InvalidXMLError |

**Proceso de firma:**

1. Parsear XML con lxml
2. Crear elemento `<Signature>` XMLDSIG con URI vacía (enveloped)
3. Calcular digest SHA-256 del contenido
4. Firmar con RSA-SHA256 usando la clave privada del .p12
5. Aplicar C14N (canonicalización) al documento
6. Insertar `<Signature>` en el documento

### `ecf_dgii_client/` — Cliente DGII

Responsabilidad: Comunicación HTTP con los servicios de la DGII.

**Componentes:**

| Archivo | Descripción |
|---------|-------------|
| `client.py` | 7 funciones principales: `get_access_token`, `submit_ecf`, `anular_ecf`, `query_result_by_trackid`, `query_trackids`, `query_status`, `submit_rfce` |
| `retry.py` | Decorador `@retry_dgii()` con exponential backoff |
| `rate_limiter.py` | Context manager `dgii_rate_limit()` para limitar llamadas concurrentes |
| `exceptions.py` | Excepciones específicas: SeedFetchError, SeedSignError, ECFSubmitError, etc. |

**Endpoints DGII:**

| Función | Endpoint DGII | Método |
|---------|---------------|--------|
| `_fetch_seed` | `/autenticacion/api/autenticacion/semilla` | GET |
| `_validate_seed` | `/autenticacion/api/autenticacion/validarsemilla` | POST |
| `submit_ecf` | `/recepcion/api/facturaselectronicas` | POST |
| `anular_ecf` | `/anulacionrangos/api/operaciones/anularrango` | POST (XML firmado multipart) |
| `query_result_by_trackid` | `/consultaresultado/api/consultas/estado` | GET |
| `query_trackids` | `/consultatrackids/api/trackids/consulta` | GET |
| `query_status` | `/consultaestado/api/consultas/estado` | GET |
| `submit_rfce` | `/recepcionfc/api/recepcion/ecf` | POST |

**Autenticación DGII (3 pasos):**

1. `GET /semilla` → XML con valor semilla
2. Firmar XML semilla con `ecf_signing.sign_ecf()`
3. `POST /validarsemilla` → Token de autenticación

### `ecf_api/` — API REST

Responsabilidad: Endpoints REST, autenticación, permisos, middleware, webhooks, reportes.

**Componentes:**

| Archivo | Descripción |
|---------|-------------|
| `views.py` | ViewSets y APIViews principales (Auth, Tenant, Certificado, Secuencia, Documento, Build, Receptor, Export, Webhooks) |
| `views_alerts.py` | Endpoints de alertas (activas, acknowledge, check) |
| `views_reports.py` | Export CSV/XLSX/PDF y estadísticas |
| `views_renewal.py` | Flujo de renovación de certificados (validate, activate, history) |
| `reenvio.py` | Reenvío inteligente (re-firma y directo) |
| `permissions.py` | Permisos: IsSuperAdmin, IsTenantAdmin, IsEmisor, IsLector, TenantObjectPermission |
| `middleware.py` | TenantMiddleware, AuditContextMiddleware, RequestLoggingMiddleware, MetricsMiddleware |
| `serializers.py` | Serializadores DRF para todos los modelos y acciones |
| `webhooks.py` | Dispatch de notificaciones POST a URLs suscritas |
| `alerts.py` | Lógica de chequeo de alertas (vencimiento certificados, errores repetitivos) |
| `health.py` | Health checks (basic, ready, live) y métricas Prometheus |
| `api_ui.py` | Endpoints optimizados para dashboard, certificados, historial |
| `frontend_views.py` | Vistas HTML (dashboard, certificados, historial, alertas, login) |
| `audit.py` | Helper `log_action()` para registrar en AuditLog |
| `idempotency.py` | Prevención de envíos duplicados |

**Middleware pipeline:**

```
Request → SecurityMiddleware → SessionMiddleware → CorsMiddleware
       → CommonMiddleware → CsrfViewMiddleware → AuthenticationMiddleware
       → AuditContextMiddleware (IP + user-agent)
       → TenantMiddleware (tenant_id + user_profile)
       → RequestLoggingMiddleware (correlation_id, structured logs)
       → MetricsMiddleware (Prometheus counters)
       → View
```

## Flujo de Datos Completo

### Crear y enviar un e-CF

```
1. POST /api/build/31/          → ecf_builder construye XML unsigned
2. POST /api/documentos/        → ecf_data crea DocumentoECF (estado: BORRADOR)
3. POST /api/documentos/{id}/firmar/
   → ecf_signing firma el XML con .p12 del tenant
   → DocumentoECF.marcar_firmado() → estado: FIRMADO
4. POST /api/documentos/{id}/enviar/
   → ecf_dgii_client.submit_ecf() → obtiene TrackId
   → DocumentoECF.marcar_enviado() → estado: ENVIADO
5. POST /api/documentos/{id}/consultar-estado/
   → ecf_dgii_client.query_result_by_trackid()
   → Actualiza estado: ACEPTADO / RECHAZADO / OBSERVADO
```

### Flujo de rechazo y reenvío

```
1. Documento en estado RECHAZADO
2. Opción A: POST /reenviar/ → RECHAZADO → FIRMADO → re-firmar → re-enviar
3. Opción B: POST /reenviar-directo/ → RECHAZADO → ENVIADO (sin re-firma)
```

### Recepción de e-CF

```
1. POST /api/recibir/ (XML firmado de otro contribuyente)
2. Parsea XML → extrae encf, RNC emisor, montos
3. Crea DocumentoECFRecibido (estado: recibido)
```

## Seguridad Multi-Tenant

- **Aislamiento**: Todos los viewsets filtran por `request.tenant_id` (inyectado por TenantMiddleware)
- **Super admin**: Puede acceder a cualquier tenant via `?tenant=X`
- **Cifrado en reposo**: Certificados .p12 cifrados con Fernet (AES-128-CBC + HMAC-SHA256)
- **Audit log**: Registra quién hizo qué, cuándo, y desde qué IP
- **Rate limiting**: DRF throttling (100/hour anon, 1000/hour user) + rate limit para llamadas DGII
- **Idempotency**: Prevención de envíos duplicados a DGII
- **JWT**: Access token (1h) + refresh token (7d) con rotación

## Despliegue

### Docker Compose (solo DB)

```yaml
services:
  db:
    image: postgres:16-alpine
    environment:
      POSTGRES_DB: auron_ecf
      POSTGRES_USER: auron
      POSTGRES_PASSWORD: auron_dev_2026
    ports:
      - "5432:5432"
```

### Producción

- PostgreSQL 16+
- WSGI server (gunicorn)
- Certificado de PSC autorizada por la DGII
- `DJANGO_DEBUG=0`
- `ECF_CERT_ENCRYPTION_KEY` con llave Fernet segura
- HTTPS obligatorio (`SECURE_SSL_REDIRECT=1`)
