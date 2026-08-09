# auron-ecf-engine

Motor de facturación electrónica (e-CF) para la República Dominicana. API REST multi-tenant construida con Django REST Framework que gestiona el ciclo de vida completo de comprobantes fiscales electrónicos: construcción XML, firma digital XMLDSIG, envío a DGII, y recepción.

Soporta tipos de documento 31 (Factura Crédito Fiscal), 32 (Factura de Consumo), 33 (Nota de Débito) y 34 (Nota de Crédito), con integración a los servicios de la DGII (autenticación, recepción, consulta, RFCE, anulación).

---

## Quick Start

### Prerequisitos

- Python >= 3.12
- Docker (opcional, para PostgreSQL)

### Instalación

```bash
git clone https://github.com/alexandevs2309/AURON-ECF-ENGINE.git
cd auron-ecf-engine
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

### Base de datos

**PostgreSQL (recomendado):**

```bash
docker compose up -d          # Levanta PostgreSQL 16 en puerto 5432
```

El sistema auto-detecta PostgreSQL al iniciar. Si no está disponible, usa SQLite automáticamente.

**Variables de entorno para DB:**

```bash
export DB_ENGINE=django.db.backends.postgresql
export DB_NAME=auron_ecf
export DB_USER=auron
export DB_PASSWORD=auron_dev_2026
export DB_HOST=localhost
export DB_PORT=5432
```

### Migraciones y superusuario

```bash
python manage.py migrate
python manage.py createsuperuser
```

### Correr el servidor

```bash
python manage.py runserver
```

La API estará disponible en `http://localhost:8000/api/`. Swagger UI en `http://localhost:8000/api/docs/`.

---

## Arquitectura

El sistema está compuesto por 5 módulos principales:

```
┌─────────────────────────────────────────────────────────┐
│                      ecf_api (REST)                     │
│   Views, serializers, permissions, middleware, webhooks │
├──────────────┬──────────────┬──────────────┬────────────┤
│  ecf_data    │ ecf_builder  │ ecf_signing  │ecf_dgii_   │
│  (Django ORM │ (XML Build + │ (XMLDSIG     │client      │
│   models)    │  XSD Valid.) │  signing)    │(DGII HTTP) │
└──────────────┴──────────────┴──────────────┴────────────┘
```

| Módulo | Responsabilidad |
|--------|----------------|
| `ecf_data/` | Modelos Django multi-tenant: Tenant, CertificadoDigital, SecuenciaNCF, DocumentoECF, UserProfile, AuditLog, Alert, WebhookSubscription. Cifrado Fernet de certificados. |
| `ecf_builder/` | Construcción de XML para tipos 31-34. Validación contra XSD oficial de la DGII. Modelos Pydantic-like para cada tipo. |
| `ecf_signing/` | Firma digital XMLDSIG enveloped (RSA-SHA256 + C14N). Implementación manual con `lxml` + `cryptography`. Carga y validación de certificados .p12. |
| `ecf_dgii_client/` | Cliente HTTP para los 5 endpoints de la DGII: autenticación (semilla), recepción, consulta por trackId, consulta por eNCF, RFCE. Retry, rate limiting. |
| `ecf_api/` | API REST completa: CRUD, ciclo de vida de documentos, webhooks, reportes, alertas, renovación de certificados, health checks, métricas Prometheus. |

Ver [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) para detalles completos.

---

## Máquina de Estados — DocumentoECF

```
                              ┌──────────────┐
                              │   BORRADOR   │
                              └──────┬───────┘
                                     │
                    ┌────────────────┼────────────────┐
                    │ firmar         │                │ contingencia
                    ▼                │                ▼
            ┌──────────────┐        │       ┌──────────────────┐
            │   FIRMADO    │        │       │ EN_CONTINGENCIA  │
            └──────┬───────┘        │       └────────┬─────────┘
                   │                │                │
                   │ enviar         │                │ enviar
                   ▼                │                ▼
           ┌──────────────┐        │       ┌──────────────┐
           │   ENVIADO    │◄───────┘       │   ENVIADO    │
           └──┬───┬───┬───┘               └──┬───┬───┬───┘
              │   │   │                      │   │   │
    ┌─────────┘   │   └──────────┐   ┌──────┘   │   └──────┐
    │ aceptar     │ observar     │   │          │          │
    │             │              │   │          │          │
    ▼             ▼              ▼   │          │          │
┌────────┐  ┌──────────┐  ┌─────────┐│          │          │
│ACEPTADO│  │OBSERVADO │  │RECHAZADO││          │          │
└───┬────┘  └──────────┘  └────┬────┘│          │          │
    │                          │     │          │          │
    │ anular                   │     │          │          │
    │                    reenviar     │          │          │
    │                   (re-firma)    │          │          │
    ▼                          │      │          │          │
┌──────────┐                   ▼      │          │          │
│ ANULADO  │            ┌──────────┐  │          │          │
└──────────┘            │  FIRMADO │◄─┘          │          │
                        └──────────┘             │          │
                                                 │          │
                              reenviar-directo────┘          │
                              (sin re-firma)                 │
                                ◄────────────────────────────┘
```

**Transiciones:**

| Desde | Hacia | Acción | Requisitos |
|-------|-------|--------|-----------|
| BORRADOR | FIRMADO | firmar | XML unsigned + certificado |
| BORRADOR | EN_CONTINGENCIA | contingencia | — |
| FIRMADO | ENVIADO | enviar | Token DGII |
| EN_CONTINGENCIA | ENVIADO | enviar | Token DGII |
| RECHAZADO | ENVIADO | reenviar-directo | XML signed + token DGII |
| RECHAZADO | FIRMADO | reenviar | Re-firmar con certificado |
| ENVIADO | ACEPTADO | aceptar / consultar-estado | — |
| ENVIADO | RECHAZADO | rechazar / consultar-estado | — |
| ENVIADO | OBSERVADO | observar / consultar-estado | — |
| ACEPTADO | ANULADO | anular | Motivo obligatorio |

Ver [docs/STATE_MACHINE.md](docs/STATE_MACHINE.md) para documentación completa.

---

## Roles

| Rol | Permisos |
|-----|----------|
| `super_admin` | Acceso a todos los tenants. CRUD tenants, certificados, secuencias. Gestión completa. |
| `tenant_admin` | Gestión completa de su propio tenant. Certificados, secuencias, webhooks. |
| `emisor` | Crear/firmar/enviar documentos. Reservar NCF. Recibir e-CFs. |
| `lector` | Solo lectura. Todos los usuarios autenticados pueden leer. |

---

## API Endpoints

Base URL: `http://localhost:8000/api/`

### Auth

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| POST | `/auth/login/` | Login JWT (access + refresh tokens) |
| POST | `/auth/refresh/` | Refresh access token |
| GET | `/auth/me/` | Usuario autenticado actual |

### Tenants

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| GET | `/tenants/` | Listar tenants |
| POST | `/tenants/` | Crear tenant |
| GET | `/tenants/{id}/` | Detalle tenant |
| PUT | `/tenants/{id}/` | Actualizar tenant |
| DELETE | `/tenants/{id}/` | Eliminar tenant |

### Certificados

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| GET | `/certificados/` | Listar certificados |
| POST | `/certificados/` | Subir certificado .p12 (cifrado Fernet) |
| GET | `/certificados/{id}/` | Detalle certificado |
| PUT | `/certificados/{id}/` | Actualizar certificado |
| DELETE | `/certificados/{id}/` | Eliminar certificado |

### Secuencias NCF

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| GET | `/secuencias/` | Listar secuencias |
| POST | `/secuencias/` | Crear secuencia NCF |
| GET | `/secuencias/{id}/` | Detalle secuencia |
| PUT | `/secuencias/{id}/` | Actualizar secuencia |
| DELETE | `/secuencias/{id}/` | Eliminar secuencia |
| POST | `/secuencias/{id}/reservar/` | Reservar siguiente NCF (lock de fila) |

### Documentos e-CF

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| GET | `/documentos/` | Listar documentos |
| POST | `/documentos/` | Crear documento |
| GET | `/documentos/{id}/` | Detalle documento |
| PUT | `/documentos/{id}/` | Actualizar documento |
| DELETE | `/documentos/{id}/` | Eliminar documento |
| POST | `/documentos/{id}/firmar/` | Firmar (BORRADOR → FIRMADO) |
| POST | `/documentos/{id}/enviar/` | Enviar a DGII (FIRMADO → ENVIADO) |
| POST | `/documentos/{id}/aceptar/` | Marcar aceptado |
| POST | `/documentos/{id}/rechazar/` | Marcar rechazado |
| POST | `/documentos/{id}/observar/` | Marcar observado |
| POST | `/documentos/{id}/contingencia/` | Poner en contingencia |
| POST | `/documentos/{id}/anular/` | Anular (ACEPTADO → ANULADO) |
| POST | `/documentos/{id}/consultar-estado/` | Consultar estado en DGII |
| POST | `/documentos/{id}/rfce/` | Enviar tipo 32 como RFCE |
| POST | `/documentos/batch-enviar/` | Envío batch a DGII |
| POST | `/documentos/{id}/reenviar/` | Reenviar (re-firmar) |
| POST | `/documentos/{id}/reenviar-directo/` | Reenviar sin re-firmar |

### Build XML

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| POST | `/build/31/` | Construir XML tipo 31 |
| POST | `/build/32/` | Construir XML tipo 32 |
| POST | `/build/33/` | Construir XML tipo 33 |
| POST | `/build/34/` | Construir XML tipo 34 |

### Contingencia FE (Instructivo DGII)

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| GET | `/tenants/{id}/contingencia-activa/` | Registro de contingencia activo o `null` |
| GET | `/tenants/{id}/contingencia-historico/` | Histórico de contingencias declaradas |
| POST | `/tenants/{id}/contingencia-entrada/` | Declarar entrada (Total/Parcial + motivo + descripción) |
| POST | `/tenants/{id}/contingencia-salida/` | Declarar salida; responde `pendientes_reenvio` |

Con la contingencia activa, el motor **fuerza `IndicadorEnvioDiferido=1`** al construir
los e-CF (emisión offline) y la Representación Impresa muestra la **leyenda oficial DGII**.
Para reenviar los e-CF emitidos en contingencia: `POST /documentos/batch-enviar/` (acepta
estados `FIRMADO` y `EN_CONTINGENCIA`). Plazos DGII (Decreto 587-24): envío ≤72h tras
restablecer la conexión; reemplazo de comprobantes no electrónicos ≤30 días.

### Receptor

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| POST | `/recibir/` | Recibir e-CF de otro contribuyente |
| POST | `/recibir/{id}/acuse/` | **Acuse de Recibo (ARECF)**: construye, firma y envía al emisor la constancia de recepción |

El ARECF confirma al emisor la recepción de su e-CF (Estado 0) o su no recepción
(Estado 1 con motivo: 1 Error de especificación, 2 Error de Firma Digital,
3 Envío duplicado, 4 RNC Comprador no corresponde). Se firma con el .p12 del
tenant receptor. Body: `estado` ("0"/"1"), `motivo_no_recibido` (obligatorio si
estado="1"), `url_receptor` (URL del emisor; en testecf usa el servicio
Emisor-Receptor si se omite) y `enviar` (bool; con `enviar=false` solo genera
el XML firmado y responde `acuse_xml_b64`). Estado del acuse se persiste en el
e-CF recibido (`acuse_estado`).

### Export

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| GET | `/export/{id}/` | Descargar XML de un documento |
| GET | `/export/{id}/representacion/` | **Representación Impresa** del e-CF en PDF |
| GET | `/export/historial/{tenant_id}/` | Historial de documentos como JSON |

### Reportes

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| GET | `/reportes/documentos/csv/` | Exportar documentos CSV |
| GET | `/reportes/documentos/xlsx/` | Exportar documentos Excel |
| GET | `/reportes/documentos/pdf/` | Exportar documentos PDF |
| GET | `/reportes/certificados/csv/` | Exportar certificados CSV |
| GET | `/reportes/errores/csv/` | Exportar reporte de errores CSV |
| GET | `/reportes/stats/` | Estadísticas de reportes |

### Alertas

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| GET | `/alertas/` | Listar alertas activas |
| POST | `/alertas/{id}/acknowledge/` | Confirmar alerta |
| POST | `/alertas/check/` | Ejecutar chequeo de alertas (cron) |

### Renovación de Certificados

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| POST | `/renovacion/validate/` | Validar nuevo certificado .p12 |
| POST | `/renovacion/activate/` | Activar nuevo / desactivar anterior |
| GET | `/renovacion/history/` | Historial de rotaciones |

### Health / Metrics

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| GET | `/health/` | Health check básico |
| GET | `/health/ready/` | Readiness probe (verifica DB) |
| GET | `/health/live/` | Liveness probe |
| GET | `/metrics/` | Métricas Prometheus |

### UI API

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| GET | `/ui/dashboard/` | Estadísticas del dashboard |
| GET | `/ui/certificados/` | Datos de certificados para UI |
| GET | `/ui/historial/` | Historial completo paginado |

### Webhooks

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| GET | `/webhooks/` | Listar suscripciones |
| POST | `/webhooks/` | Crear suscripción |
| GET | `/webhooks/{id}/` | Detalle suscripción |
| PUT | `/webhooks/{id}/` | Actualizar suscripción |
| DELETE | `/webhooks/{id}/` | Eliminar suscripción |

### Documentación OpenAPI

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| GET | `/schema/` | OpenAPI 3.0 schema (JSON) |
| GET | `/docs/` | Swagger UI |
| GET | `/redoc/` | ReDoc |

---

## Variables de Entorno

| Variable | Default | Descripción |
|----------|---------|-------------|
| `DJANGO_SECRET_KEY` | `django-insecure-dev-only...` | Clave secreta Django |
| `DJANGO_DEBUG` | `1` | Modo debug (0/1) |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1` | Hosts permitidos (comma-separated) |
| `DB_ENGINE` | `django.db.backends.sqlite3` | Backend de base de datos |
| `DB_NAME` | `db.sqlite3` | Nombre de la DB |
| `DB_USER` | (vacío) | Usuario DB |
| `DB_PASSWORD` | (vacío) | Password DB |
| `DB_HOST` | (vacío) | Host DB |
| `DB_PORT` | (vacío) | Puerto DB |
| `ECF_CERT_ENCRYPTION_KEY` | (requerida) | Llave Fernet para cifrar certificados .p12 |
| `CORS_ALLOWED_ORIGINS` | `http://localhost:3000,...` | Orígenes CORS permitidos |
| `CSRF_TRUSTED_ORIGINS` | `http://localhost:3000,...` | Orígenes CSRF permitidos |
| `SECURE_SSL_REDIRECT` | `0` | Redirect a HTTPS en producción |
| `DRFBrowsable` | `0` | Habilitar Browsable API (1) |

---

## Flujo DGII

```
1. Autenticación
   GET  /autenticacion/api/autenticacion/semilla       → XML semilla
   Firmar semilla con ecf_signing.sign_ecf()
   POST /autenticacion/api/autenticacion/validarsemilla → Token

2. Envío e-CF
   POST /recepcion/api/facturaselectronicas (xml + token) → TrackId

3. Consulta resultado
   GET  /consultaresultado/api/consultas/estado?trackid=X → Estado

4. Consulta por eNCF
   GET  /consultaestado/api/consultas/estado?rncemisor=X&ncfelectronico=Y → Estado

5. RFCE (facturas < $250k)
   POST /recepcionfc/api/recepcion/ecf (xml + token) → TrackId

6. Anulación de rangos (e-NCF no usados)
   POST /anulacionrangos/api/operaciones/anularrango (XML firmado + token) → {rnc, codigo, nombre, mensajes}

   El XML de anulación cumple el XSD oficial `ANECF v.1.0` (raíz `<ANECF>`,
   disponible en `xsd/ANECF v.1.0.xsd`); el motor lo construye en
   `ecf_builder/anulacion.py` y lo valida con `validate_anulacion`.

> Un e-CF aceptado NO se anula por este servicio: se anula emitiendo una
> Nota de Crédito Electrónica (tipo 34). El motor lo hace automáticamente
> en `POST /api/documentos/{id}/anular/`.
```

---

## Pruebas

```bash
# Todas las pruebas
pytest

# Sin tests de integración (red)
pytest -m "not integration"

# Con verbose
pytest -v

# Un archivo específico
pytest tests/test_api.py -v
```

Los tests auto-detectan PostgreSQL y levantan Docker si es necesario. Se genera una llave Fernet temporal para tests.

---

## Antes de cada deploy a producción

Verificar que los XSD oficiales de la DGII no cambiaron:

```bash
python scripts/check_dgii_schema.py
```

El script descarga los XSD vigentes desde la documentación oficial de la DGII
y compara su hash SHA256 contra `xsd/checksums.txt`. Si la DGII publicó un
cambio de esquema, imprime `⚠ ALERTA: El XSD de la DGII cambió. Revisar
builder.py y validator.py.` y sale con código 1 (bloqueando el deploy).
Si todo está sin cambios, imprime `✓ XSD sin cambios` y sale con 0.

Al adoptar un nuevo XSD publicado por la DGII, actualizar los archivos en
`xsd/` y el hash correspondiente en `xsd/checksums.txt`.

---

## Validación de DigestValue contra DGII

El DigestValue con xmlns ordenados de nuestro `sign_ecf()` fue validado
contra el repo Node.js de referencia (`victors1681/dgii-ecf`) pero **no**
contra el ambiente real de la DGII. Si hay discrepancia en la
canonicalización, todas las firmas serán rechazadas en Testecf.

Para resolver esa incógnita **antes de pedir el certificado real**, correr:

```bash
python tests/validate_digest.py
```

Este comando:
1. Genera `tests/fixtures/test_digest_input.xml` (e-CF tipo 31 mínimo
   válido, sin firmar) si no existe.
2. Calcula el `DigestValue` con `_compute_digest()` + `_sort_xmlns_attrs()`
   de nuestro signer.
3. Imprime el XML serializado, el `DigestValue` en base64 y el SHA256 en hex.
4. Imprime las instrucciones para firmar **ese mismo archivo** con la
   **App Firma Digital** de la DGII y comparar el `<DigestValue>` del exe.

Cuando tengas el `DigestValue` del exe oficial, validarlo
automáticamente:

```bash
python tests/validate_digest.py --xml tests/fixtures/test_digest_input.xml \
  --expected-digest "kh7ZqzHnibO46Bok0f4LimX4Pqg0+DTketi5FrSp2GY="
```

Imprime `PASS ✓` (exit 0) o `FAIL ✗` (exit 1) con ambos valores. Si hay
diferencia, la discrepancia está en la canonicalización de atributos/xmlns
de `ecf_signing/signer.py`. El script no requiere certificado ni variables
de entorno (el digest se calcula antes de la firma).

### Validación automática contra el repo de referencia (Node.js)

El script principal ejecuta automáticamente la comparación contra el
algoritmo `Digest.ts` del repo `victors1681/dgii-ecf` (el mismo que usa la
App Firma Digital) cuando Node.js está disponible:

```bash
python tests/validate_digest.py            # incluye la comparación Node
python tests/validate_digest.py --no-node  # omite la comparación Node
```

La comparación corre `tests/validate_digest_node.sh`, que clona el repo en
`/tmp/dgii-ecf-ref` (si no existe), instala dependencias con `npm install`,
compila a `dist`, crea `/tmp/compute_digest.mjs`, calcula el `DigestValue`
con el algoritmo del repo sobre el mismo `tests/fixtures/test_digest_input.xml`
y lo compara con nuestro `_compute_digest()`. Imprime `PASS`/`FAIL` con
ambos valores.

**Hallazgo relevante:** xmldom (usado por el repo) conserva la declaración
XML como primer nodo y el `getHash` del repo asume que el root es
`childNodes[0]`; por eso el `.mjs` elimina la declaración `<?xml ...?>`
antes de digerir, igual que nuestro `_compute_digest` (que serializa con
`etree.tostring`, sin declaración).

---

## Stack

- Python >= 3.12
- Django 6.0 + DRF 3.17
- PostgreSQL 16 (SQLite fallback)
- lxml + cryptography (firma XMLDSIG)
- httpx (cliente HTTP DGII)
- drf-spectacular (OpenAPI 3.0)
- SimpleJWT (autenticación)
- openpyxl + reportlab (reportes Excel/PDF)
- pytest + pytest-django

## Limitaciones

- **Pre-certificación**: validación XSD interna. No probado contra Testecf real.
- **Certificado de prueba**: el de `tests/fixtures/` es autofirmado. DGII requiere certificado de PSC autorizada para producción.
- **XSD**: tipos 41, 43, 44, 45, 46, 47 no implementados aún.
