# Auditoría Técnica Completa — AURON-ECF

> **Fecha**: 2026-07-12
> **Versión auditada**: 0.1.0 (commit `07f097f23b7aa8af6da8a1b5f9ad4be7d64ae125`)
> **Scope**: Código fuente completo, no documentación externa ni roadmap comercial.

---

# 1. Arquitectura General

## Tipo

Arquitectura **modular monolítica** con separación estricta por responsabilidad. No es un monolito acoplado: cada módulo (`ecf_signing`, `ecf_builder`, `ecf_dgii_client`, `ecf_data`, `ecf_api`) es un paquete Python independiente con su propio `__init__.py`, sus propias excepciones, y sin dependencias circulares.

```
┌─────────────────────────────────────────────────────┐
│                     ecf_api                         │
│   DRF ViewSets · Serializers · JWT Auth · URLs      │
│   Dependencias: ecf_data, ecf_builder, ecf_signing, │
│                 ecf_dgii_client                      │
├─────────────────────────────────────────────────────┤
│                   ecf_data                          │
│   Django ORM · 6 modelos · Fernet encryption        │
│   select_for_update · transiciones de estado         │
│   Dependencias: django (settings.ECF_CERT_ENCRYPTION_KEY) │
├───────────────────┬─────────────────────────────────┤
│   ecf_builder     │         ecf_signing             │
│   lxml tree       │   XMLDSIG enveloped RSA-SHA256  │
│   XSD validation  │   C14N 1.0 · SHA-256 digest     │
│   models (datacl.)│   certificate_loader · Fernet   │
│   Dependencias:   │   Dependencias:                  │
│   lxml, xsd/      │   lxml, cryptography            │
├───────────────────┴─────────────────────────────────┤
│                ecf_dgii_client                       │
│   httpx · 6 endpoints DGII · semilla → token → e-CF │
│   Dependencias: ecf_signing (para firmar semilla)   │
└─────────────────────────────────────────────────────┘
```

## Dependencias

| Paquete | Versión | Rol |
|---|---|---|
| Python | >=3.12 | Runtime |
| Django | 6.0.7 | ORM, admin, middleware, auth |
| djangorestframework | 3.17.1 | API REST |
| djangorestframework-simplejwt | 5.5.1 | JWT auth |
| lxml | 6.1.1 | XML parsing, C14N, XSD validation |
| cryptography | 49.0.0 | PKCS12 loading, RSA signing, Fernet |
| httpx | 0.28.1 | HTTP client para DGII |
| psycopg2-binary | 2.9.12 | PostgreSQL driver |
| xmlsec | (declared) | No se usa — firma manual con lxml+cryptography |

## Flujo Completo: Solicitud → Respuesta

**Solicitud típica** (firmar un documento):

```
1. HTTP POST /api/documentos/{id}/firmar/
   └─ DRF Router → DocumentoECFViewSet.firmar()
       ├─ Deserialize request (FirmarDocumentoSerializer)
       ├─ Validate: certificado belongs to same tenant
       ├─ Check doc.xml_unsigned exists
       ├─ ecf_signing.sign_ecf(xml_unsigned, p12_bytes, password)
       │   ├─ lxml.etree.fromstring(xml_bytes)           ← parse XML
       │   ├─ load_p12(p12_bytes, password)              ← extract key+cert
       │   │   └─ cryptography.pkcs12.load_key_and_certificates()
       │   ├─ _ensure_fecha_hora_firma(root)             ← inject timestamp
       │   ├─ _compute_digest(root)                      ← C14N 1.0 → SHA-256
       │   │   └─ etree.ElementTree(root).write_c14n(buf)
       │   ├─ _build_signed_info(digest_value)           ← build <SignedInfo>
       │   ├─ _compute_signature(signed_info, key_pem)   ← RSA-SHA256
       │   │   └─ private_key.sign(c14n_bytes, PKCS1v15, SHA256)
       │   ├─ _cert_pem_to_b64(cert_pem)                ← extract X509 cert
       │   └─ _build_signature_element(...)              ← assemble <Signature>
       ├─ doc.marcar_firmado(xml_signed, cert)           ← state transition
       └─ Response(DocumentoECFSerializer(doc).data)
```

## Capas

| Capa | Módulo | Responsabilidad |
|---|---|---|
| Presentación | `ecf_api` | HTTP, serialización, autorización JWT |
| Orquestación | `ecf_api/views.py` | Coordina builder + signer + dgii_client |
| Dominio | `ecf_data` | Estados, transiciones, persistencia, concurrencia |
| Construcción XML | `ecf_builder` | Dataclasses → lxml tree → XML bytes |
| Firma | `ecf_signing` | XMLDSIG enveloped, C14N, digest, firma RSA |
| Integración externa | `ecf_dgii_client` | HTTP contra DGII, parsing de respuestas |

---

# 2. Modelo de Dominio

## Entidades

### Tenant (`ecf_data/models.py:110`)
- **Qué es**: Empresa contribuyente que usa el motor e-CF.
- **Campos clave**: `rnc` (único, 9/11 dígitos), `razon_social`, `ambiente` (1=Testecf, 2=Certecf, 3=eCF).
- **Relaciones**: 1 tenant → N certificados, N secuencias NCF, N documentos e-CF, N webhooks, N documentos recibidos.
- **Partición**: No hay partición física. Todas las queries filtran por `tenant` FK.

### CertificadoDigital (`ecf_data/models.py:141`)
- **Qué es**: Certificado .p12 de un tenant, almacenado cifrado.
- **Cifrado**: `certificado_cifrado` (BinaryField) = bytes .p12 cifrados con Fernet. `password_cifrado` (BinaryField) = contraseña del .p12 cifrada con Fernet.
- **Campos de metadatos** (no sensibles): `emisor_cn`, `numero_serie`, `fecha_activacion`, `fecha_vencimiento`, `estado` (activo/vencido/revocado).
- **Métodos**: `get_p12_bytes(password)` descifra + valida contraseña. `get_password()` descifra la contraseña.
- **Restricción**: Solo un certificado activo por tenant a la vez (no enforced en DB, es convención).

### SecuenciaNCF (`ecf_data/models.py:214`)
- **Qué es**: Secuencia de numeración NCF autorizada por la DGII para un tenant + tipo de documento.
- **Campos clave**: `rango_inicio`, `rango_fin`, `proximo_numero`, `fecha_vencimiento`, `activa`.
- **Concurrencia**: `reservar_siguiente_numero()` usa `select_for_update()` dentro de `transaction.atomic()`. Bloqueo a nivel de fila (ROW lock en PostgreSQL).
- **Validaciones**: `rango_inicio < rango_fin`, `proximo_numero ∈ [rango_inicio, rango_fin+1]`.
- **único**: `(tenant, tipo_documento, rango_inicio)`.

### DocumentoECF (`ecf_data/models.py:299`)
- **Qué es**: Documento e-CF emitido por un tenant. Es la entidad central del sistema.
- **Estados** (máquina de estados):
  ```
  BORRADOR → FIRMADO → ENVIADO → ACEPTADO
                              → RECHAZADO
  BORRADOR → EN_CONTINGENCIA → ENVIADO → ACEPTADO
                                        → RECHAZADO
  ```
- **Transiciones** (métodos en el modelo):
  - `marcar_firmado(xml_signed, certificado)` — BORRADOR → FIRMADO
  - `marcar_enviado(track_id)` — FIRMADO|EN_CONTINGENCIA → ENVIADO
  - `marcar_aceptado(dgii_response)` — ENVIADO → ACEPTADO
  - `marcar_rechazado(dgii_response)` — ENVIADO → RECHAZADO
  - `marcar_contingencia()` — BORRADOR → EN_CONTINGENCIA
- **XML**: `xml_unsigned` (BinaryField) = XML construido por ecf_builder. `xml_signed` (BinaryField) = XML firmado por ecf_signing.
- **Tracking**: `track_id` (asignado por DGII), `dgii_response` (JSONField, respuesta completa).
- **Timestamps**: `creado_en`, `firmado_en`, `enviado_en`, `aceptado_en`, `rechazado_en`, `contingencia_en`.
- **único**: `(tenant, encf)`.

### DocumentoECFRecibido (`ecf_data/models.py:420`)
- **Qué es**: e-CF recibido de otro contribuyente (receptor).
- **Campos clave**: `rnc_emisor`, `razon_social_emisor`, `monto_total`, `total_itbis`, `xml_signed` (BinaryField), `estado` (recibido/validado/rechazado).
- **único**: `(tenant, encf)`.

### WebhookSubscription (`ecf_data/models.py:468`)
- **Qué es**: Suscripción a notificaciones de cambio de estado de e-CFs.
- **Campos clave**: `url`, `events` (JSONField, lista de eventos), `secret` (para HMAC-SHA256), `activo`.
- **Métodos**: `matches_event(event)` verifica si el evento está suscrito. `sign_payload(payload_bytes)` firma con HMAC-SHA256.

## Relaciones

```
Tenant (1) ──→ (N) CertificadoDigital
Tenant (1) ──→ (N) SecuenciaNCF
Tenant (1) ──→ (N) DocumentoECF
Tenant (1) ──→ (N) DocumentoECFRecibido
Tenant (1) ──→ (N) WebhookSubscription
CertificadoDigital (1) ──→ (N) DocumentoECF  [SET_NULL on delete]
```

## Diagrama de Estados

```
                    ┌──────────────┐
                    │   BORRADOR   │
                    └──────┬───────┘
                           │
              ┌────────────┼────────────┐
              ▼                         ▼
     ┌────────────────┐       ┌─────────────────┐
     │    FIRMADO     │       │ EN_CONTINGENCIA  │
     └────────┬───────┘       └────────┬────────┘
              │                         │
              └────────────┬────────────┘
                           ▼
                    ┌──────────────┐
                    │   ENVIADO    │
                    └──────┬───────┘
                           │
              ┌────────────┼────────────┐
              ▼                         ▼
     ┌────────────────┐       ┌────────────────┐
     │   ACEPTADO     │       │  RECHAZADO     │
     └────────────────┘       └────────────────┘
```

---

# 3. Flujo de Facturación

Paso a paso desde `POST /api/build/32/` hasta documento aceptado por DGII.

### Paso 1: Construir XML sin firmar

```
POST /api/build/32/
Body JSON: { encf, tipo_ingresos, tipo_pago, emisor, comprador, totales, items }
```

1. `BuildXMLView.post()` recibe el request (`ecf_api/views.py:353`)
2. `BuildECF32Serializer` valida los campos de entrada (`serializers.py:268`)
3. Se crean los dataclasses: `Emisor`, `Comprador32`, `Totales`, `Item[]`, `IdDoc` (`views.py:419-431`)
4. Se instancia `ECF32(id_doc, emisor, comprador, totales, items, fecha_hora_firma)`
5. `ecf32_to_xml(doc_model)` llama:
   - `build_ecf32(doc)` → genera `lxml._Element` (árbol XML) (`builder.py:29`)
   - `validate(root, 32)` → valida contra XSD (`validator.py:44`)
     - `_relax_signature_slot()` relaja `<xs:any minOccurs="1"/>` a `minOccurs="0"` en memoria
     - `etree.XMLSchema(tree).validate(root)` retorna True o lanza `ECFValidationError`
   - `etree.tostring(root, xml_declaration=True, encoding="UTF-8")` → bytes XML
6. Respuesta: `{ tipo_ecf: 32, xml: "<ECF>...</ECF>", fecha_hora_firma: "12-07-2026 10:30:00" }`

### Paso 2: Guardar el XML sin firmar

```
POST /api/documentos/
Body JSON: { tenant, tipo_documento: 32, encf, fecha_emision, ... }
```

El cliente envía el XML construido y se guarda en `xml_unsigned` del `DocumentoECF`.

### Paso 3: Firmar el documento

```
POST /api/documentos/{id}/firmar/
Body JSON: { certificado_id: 1 }
```

1. `DocumentoECFViewSet.firmar()` recibe el request (`views.py:160`)
2. Valida que el certificado pertenece al mismo tenant
3. Valida que `doc.xml_unsigned` existe
4. Descifra el .p12: `cert.get_p12_bytes(cert.get_password())`
5. Llama `sign_ecf(xml_unsigned, p12_bytes, password)`:
   - Parsea XML con `lxml.etree.fromstring()`
   - Extrae private_key y cert PEM del .p12
   - Inyecta `<FechaHoraFirma>` si no existe
   - **DigestValue**:
     - `etree.ElementTree(root).write_c14n(buf)` → C14N 1.0 del XML
     - `hashlib.sha256(c14n_bytes).digest()` → SHA-256
     - `base64.b64encode(digest).decode()` → DigestValue
   - **SignedInfo**:
     - Construye `<SignedInfo>` con URI="", Transform enveloped, DigestMethod sha256
     - `write_c14n()` sobre `<SignedInfo>` → canonical bytes
     - `private_key.sign(c14n_bytes, PKCS1v15(), SHA256())` → firma RSA
     - `base64.b64encode(sig_bytes).decode()` → SignatureValue
   - Extrae cert en base64 del PEM
   - Ensambla `<Signature>` completa y lo anexa al root
   - `etree.tostring(root, xml_declaration=True, encoding="UTF-8")` → XML firmado
6. `doc.marcar_firmado(xml_signed, cert)`:
   - Valida que estado es BORRADOR
   - Guarda `xml_signed`, `certificado`, cambia estado a FIRMADO
7. Respuesta: serialización del documento

### Paso 4: Enviar a DGII

```
POST /api/documentos/{id}/enviar/
Body JSON: { token: "eyJhbGciOi..." }
```

1. `DocumentoECFViewSet.enviar()` recibe el request (`views.py:190`)
2. Valida que `doc.xml_signed` existe
3. Llama `submit_ecf(xml_signed, token)`:
   - POST a `https://ecf.dgii.gov.do/testecf/recepcion/api/facturaselectronicas`
   - Headers: `Authorization: bearer {token}`
   - Body: multipart form con campo `xml` (filename: ecf_firmado.xml)
   - Timeout: 30s
   - Parsea respuesta JSON o XML
   - Extrae `trackId` o `TrackId`
4. `doc.marcar_enviado(track_id)`:
   - Valida que estado es FIRMADO o EN_CONTINGENCIA
   - Guarda `track_id`, cambia estado a ENVIADO
5. `dispatch_webhooks(doc, "enviado")` envía POST a URLs suscritas
6. Respuesta: serialización del documento

### Paso 5: Consultar estado (polling manual)

```
POST /api/documentos/{id}/consultar-estado/
Body JSON: { token: "eyJhbGciOi..." }
```

1. `DocumentoECFViewSet.consultar_estado()` recibe el request (`views.py:251`)
2. Valida que `doc.track_id` existe
3. Llama `query_result_by_trackid(doc.track_id, token)`:
   - GET a `https://ecf.dgii.gov.do/testecf/consultaresultado/api/consultas/estado?trackid={track_id}`
4. Parsea la respuesta:
   - Si contiene "aceptado" → `doc.marcar_aceptado(result)` + webhook "aceptado"
   - Si contiene "rechazado" → `doc.marcar_rechazado(result)` + webhook "rechazado"
   - Otro estado → guarda `dgii_response` sin cambiar estado + webhook "consultar_estado"

### Paso 6 (alternativo): Aprobación/Rechazo manual

```
POST /api/documentos/{id}/aceptar/   → doc.marcar_aceptado()
POST /api/documentos/{id}/rechazar/  → doc.marcar_rechazado(dgii_response)
```

Estas acciones son para uso manual (aprobación comercial interna), no para el flujo DGII.

---

# 4. Motor XML

## Generación

- **Archivo**: `ecf_builder/builder.py` (371 líneas)
- **Entrada**: Dataclasses tipadas (`ecf_builder/models.py`, 349 líneas)
- **Salida**: `lxml._Element` (árbol en memoria)
- **Proceso**: Funciones separadas por sección XML:
  - `_build_id_doc()` — tipos 31/32
  - `_build_id_doc33()` — tipo 33
  - `_build_id_doc34()` — tipo 34
  - `_build_emisor()` — datos del emisor
  - `_build_comprador31()` — comprador obligatorio (RNC + razón social)
  - `_build_comprador32()` — comprador totalmente opcional (tipo 32/33/34)
  - `_build_totales()` — totales del documento
  - `_build_items()` — líneas de detalle
  - `_build_subtotales()` — subtotales (tipo 33/34)
  - `_build_descuentos_o_recargos()` — descuentos/recargos (tipo 33/34)
  - `_build_informacion_referencia()` — referencia al e-CF original (tipo 33/34)

## Función auxiliar clave: `_t(parent, tag, value)`

```python
def _t(parent, tag, value):
    if value is not None:
        etree.SubElement(parent, tag).text = str(value)
```

Agrega un subelemento solo si el valor no es None. Esto es el mecanismo para campos opcionales: el builder genera el XML exacto que la DGII espera, sin basura.

## Serialización

- `etree.tostring(root, xml_declaration=True, encoding="UTF-8")` → bytes XML
- UTF-8 explícito, declaración XML incluida
- El XML resultante es **sin firmar** — no contiene `<Signature>`

## Validación XSD

- **Archivo**: `ecf_builder/validator.py` (53 líneas)
- **XSD files**: `xsd/e-CF {31,32,33,34} v.1.0.xsd` + `e-CF 47 v.1.0.xsd` (este último no tiene builder)
- **Cache**: `@lru_cache(maxsize=None)` por tipo — cada XSD se carga una sola vez
- **`_relax_signature_slot()`**: Los XSD oficiales incluyen `<xs:any minOccurs="1"/>` al final de `ECF` para el slot de `<Signature>`. Como el builder genera XML sin firmar, se relaja esa restricción a `minOccurs="0"` en memoria antes de validar. **No modifica el archivo XSD** — solo el árbol lxml en memoria.
- **Excepción**: `ECFValidationError` con el primer error del XSD

## Estructura XML generada

```xml
<?xml version='1.0' encoding='UTF-8'?>
<ECF>
  <Encabezado>
    <Version>1.0</Version>
    <IdDoc>
      <TipoeCF>32</TipoeCF>
      <eNCF>B0100000001</eNCF>
      <TipoIngresos>01</TipoIngresos>
      <TipoPago>1</TipoPago>
      <!-- ... campos opcionales ... -->
    </IdDoc>
    <Emisor>
      <RNCEmisor>123456789</RNCEmisor>
      <RazonSocialEmisor>...</RazonSocialEmisor>
      <!-- ... -->
    </Emisor>
    <Comprador>
      <!-- campos opcionales para tipo 32 -->
    </Comprador>
    <Totales>
      <MontoTotal>1000.00</MontoTotal>
      <!-- ... -->
    </Totales>
  </Encabezado>
  <DetallesItems>
    <Item>
      <NumeroLinea>1</NumeroLinea>
      <!-- ... -->
    </Item>
  </DetallesItems>
  <FechaHoraFirma>12-07-2026 10:30:00</FechaHoraFirma>
  <!-- <Signature> se agrega después de firmar -->
</ECF>
```

## Validación de campos obligatorios

- `_require_31()`: `IdDoc.fecha_vencimiento_secuencia` debe existir
- `_require_33()`: `IdDoc.fecha_vencimiento_secuencia` debe existir
- `_require_34()`: `IdDoc.encf` debe existir
- Si falta, lanza `ECFMissingFieldError`

---

# 5. Motor de Firma

## Librerías

| Librería | Uso |
|---|---|
| `lxml` | Parseo XML, serialización C14N, construcción de árbol de firma |
| `cryptography` | Carga de PKCS12, extracción de private key y cert, firma RSA |
| `xmlsec` | **Declarada en requirements.txt pero NO se usa** — la firma es manual con lxml+cryptography |

## Tipo de Firma

**XMLDSIG enveloped** (no XAdES-BES). Confirmado contra el exe `App Firma Digital.exe` de la DGII y contra `test.xml` del repo `victors1681/dgii-ecf`.

Algoritmos:
- **Canonicalization**: C14N 1.0 (`http://www.w3.org/TR/2001/REC-xml-c14n-20010315`)
- **SignatureMethod**: RSA-SHA256 (`http://www.w3.org/2001/04/xmldsig-more#rsa-sha256`)
- **DigestMethod**: SHA-256 (`http://www.w3.org/2001/04/xmlenc#sha256`)
- **Transform**: Enveloped Signature (`http://www.w3.org/2000/09/xmldsig#enveloped-signature`)

## Proceso de Firma (signer.py:44-90)

### 1. Parse XML
```python
root = etree.fromstring(xml_bytes)
```

### 2. Cargar certificado
```python
key_pem, cert_pem = load_p12(p12_bytes, password)
```
- `certificate_loader.py:8`: `load_key_and_certificates()` de `cryptography`
- Valida que el cert no esté vencido
- Exporta private key como PEM (TraditionalOpenSSL format, sin encriptación)
- Exporta cert como PEM

### 3. Inyectar FechaHoraFirma
```python
def _ensure_fecha_hora_firma(root):
    if root.find("FechaHoraFirma") is None:
        tz_rd = timezone(timedelta(hours=-4))
        el = etree.SubElement(root, "FechaHoraFirma")
        el.text = datetime.now(tz_rd).strftime("%d-%m-%Y %H:%M:%S")
```
- Hora local de RD (UTC-4)
- Se puede desactivar con `inject_fecha_hora_firma=False` (para semilla DGII)

### 4. Calcular DigestValue

```python
def _compute_digest(root):
    buf = BytesIO()
    etree.ElementTree(root).write_c14n(buf)
    c14n_bytes = buf.getvalue()
    digest = hashlib.sha256(c14n_bytes).digest()
    return base64.b64encode(digest).decode()
```

- **C14N 1.0** se aplica sobre el XML completo (incluyendo el `<FechaHoraFirma>` que se acaba de inyectar)
- El resultado es canonicalizado: atributos xmlns ordenados alfabéticamente, elementos vacíos en forma expandida, entidades decodificadas
- SHA-256 sobre los bytes canonicalizados
- Base64 del digest → DigestValue

### 5. Construir SignedInfo

```python
def _build_signed_info(digest_value):
    # <SignedInfo>
    #   <CanonicalizationMethod Algorithm="...c14n-20010315"/>
    #   <SignatureMethod Algorithm="...rsa-sha256"/>
    #   <Reference URI="">
    #     <Transforms>
    #       <Transform Algorithm="...enveloped-signature"/>
    #     </Transforms>
    #     <DigestMethod Algorithm="...sha256"/>
    #     <DigestValue>...</DigestValue>
    #   </Reference>
    # </SignedInfo>
```

- `URI=""` apunta al documento padre (enveloped)

### 6. Calcular SignatureValue

```python
def _compute_signature(signed_info_el, key_pem):
    # C14N sobre <SignedInfo>
    buf = BytesIO()
    etree.ElementTree(signed_info_el).write_c14n(buf)
    c14n_bytes = buf.getvalue()
    
    # Firma RSA
    private_key = load_pem_private_key(key_pem, password=None)
    sig_bytes = private_key.sign(c14n_bytes, padding.PKCS1v15(), hashes.SHA256())
    return base64.b64encode(sig_bytes).decode()
```

- C14N sobre `<SignedInfo>` (el signed info siempre se canonicaliza)
- RSA con PKCS1v15 padding (no PSS — confirma DGII)
- SHA-256 como hash de digest

### 7. Ensamblar `<Signature>` completa

```xml
<Signature xmlns="http://www.w3.org/2000/09/xmldsig#">
  <SignedInfo>
    <CanonicalizationMethod Algorithm="http://www.w3.org/TR/2001/REC-xml-c14n-20010315"/>
    <SignatureMethod Algorithm="http://www.w3.org/2001/04/xmldsig-more#rsa-sha256"/>
    <Reference URI="">
      <Transforms>
        <Transform Algorithm="http://www.w3.org/2000/09/xmldsig#enveloped-signature"/>
      </Transforms>
      <DigestMethod Algorithm="http://www.w3.org/2001/04/xmlenc#sha256"/>
      <DigestValue>...</DigestValue>
    </Reference>
  </SignedInfo>
  <SignatureValue>...</SignatureValue>
  <KeyInfo>
    <X509Data>
      <X509Certificate>...</X509Certificate>
    </X509Data>
  </KeyInfo>
</Signature>
```

Se anexa al final del root del XML.

### 8. Serializar

```python
return etree.tostring(root, xml_declaration=True, encoding="UTF-8")
```

## Validaciones de Certificado

- **Contraseña incorrecta**: `load_p12()` lanza `InvalidCertificatePasswordError` (capturado en `certificate_loader.py:17-20`)
- **Certificado vencido**: `load_p12()` lanza `ExpiredCertificateError` (capturado en `certificate_loader.py:22-26`)
- **XML inválido**: `_parse_xml()` lanza `InvalidXMLError` (capturado en `signer.py:97-101`)
- **Contraseña no se expone**: Los mensajes de error no incluyen la contraseña

---

# 6. Integración DGII

## Módulo: `ecf_dgii_client/` (458 líneas)

## Endpoints Implementados

| Función | Endpoint DGII | Método | Descripción |
|---|---|---|---|
| `get_access_token()` | `/autenticacion/api/autenticacion/semilla` | GET | Paso 1: obtener semilla |
| `_sign_seed()` | — | — | Paso 2: firmar semilla (local) |
| `_validate_seed()` | `/autenticacion/api/autenticacion/validarsemilla` | POST | Paso 3: enviar semilla firmada → token |
| `submit_ecf()` | `/recepcion/api/facturaselectronicas` | POST | Enviar e-CF firmado |
| `query_result_by_trackid()` | `/consultaresultado/api/consultas/estado?trackid=` | GET | Consultar estado por TrackId |
| `query_trackids()` | `/consultatrackids/api/trackids/consulta?rncemisor=&encf=` | GET | Consultar TrackIds por RNC+eNCF |
| `query_status()` | `/consultaestado/api/consultas/estado?rncemisor=&ncfelectronico=` | GET | Consultar estado por RNC+eNCF |
| `submit_rfce()` | `fc.dgii.gov.do/.../recepcionfc/api/recepcion/ecf` | POST | Enviar RFCE (facturas consumo < $250k) |

## Autenticación

```
GET /autenticacion/api/autenticacion/semilla
→ XML: <SemillaModel><valor>...</valor><fecha>...</fecha></SemillaModel>

POST /autenticacion/api/autenticacion/validarsemilla
Body: multipart con campo "xml" (semilla firmada con certificado del contribuyente)
→ JSON: { "token": "...", "expira": "...", "expedido": "..." }
```

El token es un bearer token que se usa para autenticar los requests subsecuentes.

## Ambientes

```python
TESTECF_BASE = "https://ecf.dgii.gov.do/testecf"     # Pre-certificación
CERTPROD_BASE = "https://ecf.dgii.gov.do/certecf"     # Certificación (no hardcodeado)
PROD_BASE = "https://ecf.dgii.gov.do/ecf"              # Producción (no hardcodeado)
RFCE_BASE = "https://fc.dgii.gov.do/testecf/recepcionfc" # RFCE (dominio diferente)
```

El `base_url` es configurable por parámetro en cada función. El default es `TESTECF_BASE`.

## Envío de e-CF

```python
def submit_ecf(signed_xml, token, base_url=TESTECF_BASE):
    url = f"{base_url}/recepcion/api/facturaselectronicas"
    headers = {"Authorization": f"bearer {token}"}
    resp = httpx.post(url, headers=headers,
                      files={"xml": ("ecf_firmado.xml", signed_xml, "application/xml")})
    # → parsea respuesta → dict con {trackId, error, mensaje}
```

## TrackId

- La DGII devuelve un `trackId` al recibir el e-CF
- Se guarda en `DocumentoECF.track_id`
- Se usa para consultar el estado del documento

## Estados DGII

La respuesta de DGII contiene un campo `estado` (string). El sistema lo parsea:
- Si contiene "aceptado" → `marcar_aceptado()`
- Si contiene "rechazado" → `marcar_rechazado()`
- Otro → se guarda la respuesta sin cambiar estado

## Reintentos

**No hay reintentos implementados**. Si un request falla, se lanza una excepción (`ECFSubmitError`, `TrackIdQueryError`, etc.) y la capa API retorna HTTP 400.

---

# 7. Integración Alanube

**No existe integración con Alanube en este código fuente**. No hay referencias a "Alanube" en ningún archivo del proyecto. Si se mencionó en conversaciones previas, no se implementó.

---

# 8. Validaciones

## XML

| Validación | Ubicación | Descripción |
|---|---|---|
| XML parseable | `signer.py:97-101` | `etree.fromstring()` falla si no es XML válido |
| Namespace raíz | `builder.py:17-18` | `etree.Element("ECF")` — siempre raíz `<ECF>` |
| Elementos vacíos | `builder.py:101-104` | `_t()` solo agrega si value no es None |
| FechaHoraFirma | `signer.py:104-110` | Se inyecta si no existe |

## XSD

| XSD | Tipo | Ubicación |
|---|---|---|
| `e-CF 31 v.1.0.xsd` | Factura Crédito Fiscal | `xsd/` |
| `e-CF 32 v.1.0.xsd` | Factura Consumo | `xsd/` |
| `e-CF 33 v.1.0.xsd` | Nota de Débito | `xsd/` |
| `e-CF 34 v.1.0.xsd` | Nota de Crédito | `xsd/` |
| `e-CF 47 v.1.0.xsd` | Pagos al Exterior | `xsd/` (sin builder) |

Validación en `validator.py:44-53`. Primera violación → `ECFValidationError`.

## Negocio

| Validación | Ubicación | Descripción |
|---|---|---|
| Tipo 31: fecha_vencimiento_secuencia obligatorio | `builder.py:94-98` | `ECFMissingFieldError` |
| Tipo 33: fecha_vencimiento_secuencia obligatorio | `builder.py:254-258` | `ECFMissingFieldError` |
| Tipo 34: encf obligatorio | `builder.py:261-265` | `ECFMissingFieldError` |
| SecuenciaNCF: rango_inicio < rango_fin | `models.py:261-262` | `ValidationError` |
| SecuenciaNCF: proximo_numero dentro del rango | `models.py:263-264` | `ValidationError` |
| DocumentoECF: transiciones válidas | `models.py:365-417` | `ValueError` en cada `marcar_*()` |
| DocumentoECFRecibido: duplicados | `views.py:534` | `unique_together = (tenant, encf)` → 409 |

## Fiscales

| Validación | Descripción |
|---|---|
| RNC del emisor | Debe ser 9 u 11 dígitos (validación de formato en `Emisor.rnc_emisor`) |
| eNCF | 13 caracteres alfanuméricos (validación de largo en serializer) |
| Montos | Strings en formato Decimal18/Decimal20 (validación XSD) |
| Tipos de pago | 1=Contado, 2=Crédito, 3=Gratuito (choices) |
| Indicador facturación | 0..4 |
| Indicador bien/servicio | 1=Bien, 2=Servicio |

## Certificados

| Validación | Ubicación | Descripción |
|---|---|---|
| Contraseña correcta | `certificate_loader.py:17-20` | `InvalidCertificatePasswordError` |
| Cert no vencido | `certificate_loader.py:22-26` | `ExpiredCertificateError` |
| P12 válido | `serializers.py:73-80` | Validación de base64 y tamaño mínimo |
| Cert pertenece al tenant | `views.py:167-169` | `get_object_or_404(CertificadoDigital, tenant=doc.tenant)` |

---

# 9. Manejo de Errores

## Jerarquía de Excepciones

```
Exception
├── ECFSigningError (ecf_signing/exceptions.py)
│   ├── InvalidCertificatePasswordError
│   ├── ExpiredCertificateError
│   └── InvalidXMLError
├── ECFBuilderError (ecf_builder/exceptions.py)
│   ├── ECFValidationError
│   └── ECFMissingFieldError
├── DGIIClientError (ecf_dgii_client/exceptions.py)
│   ├── SeedFetchError
│   ├── SeedSignError
│   ├── CertificateNotAuthorizedError
│   ├── ECFSubmitError
│   ├── ECFRejectionError
│   ├── TrackIdQueryError
│   └── RNCESubmitError
└── ValueError (Django models, transiciones de estado)
```

## Códigos HTTP

| Excepción | HTTP Code | Contexto |
|---|---|---|
| `InvalidCertificatePasswordError` | 400 | Firma fallida |
| `ExpiredCertificateError` | 400 | Firma fallida |
| `InvalidXMLError` | 400 | Firma fallida |
| `ECFValidationError` | 400 | Build XML fallida |
| `ECFMissingFieldError` | 400 | Build XML fallida |
| `ECFSubmitError` | 400 | Envío DGII fallido |
| `ECFRejectionError` | 400 | DGII rechazó el e-CF |
| `TrackIdQueryError` | 400 | Consulta DGII fallida |
| `ValueError` (transiciones) | 400/409 | Transición de estado inválida |
| Duplicado (unique_together) | 409 | Documento ya existe |
| `DoesNotExist` | 404 | Entidad no encontrada |

## Recuperación

**No hay mecanismo de recuperación automático**. Si un envío a DGII falla, el cliente debe reintentar manualmente (nuevo request con el mismo documento).

## Rollback

**No hay rollback automático**. Los cambios de estado se persisten inmediatamente con `save()`. Si falla algo después de un cambio de estado, el documento queda en el estado al que se movió.

## Reintentos

**No hay reintentos implementados**. El timeout de httpx es de 30 segundos. Si la DGII no responde, se lanza `ECFSubmitError` o `TrackIdQueryError`.

---

# 10. Cola de Procesamiento

**No hay cola de procesamiento implementada**. Todos los procesos son síncronos:

- `firmar()` → firma y guarda en la misma request HTTP
- `enviar()` → envía a DGII y guarda en la misma request HTTP
- `consultar_estado()` → consulta DGII y actualiza en la misma request HTTP
- `batch_enviar()` → envía documentos en un loop secuencial dentro de una request HTTP

### Concurrencia

- **SecuenciaNCF.reservar_siguiente_numero()**: Usa `select_for_update()` dentro de `transaction.atomic()`. Esto garantiza que dos requests concurrentes no asignen el mismo número NCF. Bloqueo a nivel de fila en PostgreSQL.
- **No hay workers**: No hay Celery, RQ, dramatiq, ni ningún sistema de tareas en background.
- **No hay prioridades**: Todo se procesa en orden de llegada.
- **No hay idempotencia**: Si se envía el mismo documento dos veces, se obtendrán dos TrackIds diferentes de la DGII.

---

# 11. Observabilidad

## Logs

- **Webhooks** (`webhooks.py:17`): `logging.getLogger(__name__)` con `logger.warning()` para timeouts y errores de webhook.
- **No hay logging en**: `signer.py`, `builder.py`, `validator.py`, `client.py` (DGII).
- **No hay logging de requests HTTP** de entrada (DRF).
- **No hay logging de cambios de estado** de documentos.

## Métricas

**No hay sistema de métricas implementado**. No hay Prometheus, StatsD, ni cualquier otra integración.

## Tracing

**No hay sistema de tracing implementado**. No hay OpenTelemetry, Jaeger, ni similar.

## Auditoría

- Los modelos tienen timestamps automáticos: `creado_en`, `firmado_en`, `enviado_en`, `aceptado_en`, `rechazado_en`, `contingencia_en`.
- `dgii_response` almacena la respuesta completa de la DGII como JSON.
- `certificado` FK en `DocumentoECF` registra qué certificado se usó para firmar.
- **No hay tabla de auditoría separada** (no hay modelo de AuditLog).
- **No hay logging de quién ejecutó cada acción** (no hay campo `user` en DocumentoECF).

---

# 12. Seguridad

## Autenticación

- **DRF + simplejwt**: JWT con token de acceso (1 hora) + refresh (7 días)
- **Bearer token**: `Authorization: Bearer <token>`
- **Sin blacklist**: Los tokens no se invalidan después del logout (`BLACKLIST_AFTER_ROTATION = False`)
- **Sin refresh token rotation por defecto**: `ROTATE_REFRESH_TOKENS = True` pero sin blacklist, el token viejo sigue siendo válido

## Autorización

- **`IsAuthenticated`**: Todos los endpoints requieren JWT autenticado
- **No hay RBAC**: No hay roles, permisos, ni grupos. Cualquier usuario autenticado puede ejecutar cualquier acción.
- **No hay tenant isolation a nivel de query**: El filtrado por tenant es manual en cada ViewSet (`self.request.query_params.get("tenant")`). No hay middleware que filtre automáticamente por tenant.
- **Un usuario puede acceder a datos de otros tenants** si conoce el ID.

## Protección de Certificados

- `.p12` cifrado con Fernet (AES-128-CBC + HMAC-SHA256) en reposo
- Contraseña del `.p12` cifrada con Fernet en campo separado
- `CertificadoDigitalReadSerializer` nunca devuelve certificado ni contraseña
- Admin: `certificado_cifrado` y `password_cifrado` son `readonly_fields`
- `__str__()` solo muestra metadatos (CN, vencimiento, estado)

## Cifrado

- **Fernet**: AES-128-CBC + HMAC-SHA256
- **Key**: `ECF_CERT_ENCRYPTION_KEY` (variable de entorno, formato Fernet)
- **No hay rotación de claves Fernet**
- **No hay cifrado en tránsito** forzado (HTTPS es responsabilidad del deploy)

## Secretos

- `SECRET_KEY`: Hardcoded como fallback `"django-insecure-dev-only-change-in-production"` (`settings.py:36`)
- `ECF_CERT_ENCRYPTION_KEY`: Generada automáticamente en tests con `Fernet.generate_key()`
- `.gitignore`: Debería excluir `.env`, `*.p12`, `*.pem` (verificado en AGENT.md pero no en un `.gitignore` del repo)
- **No hay `.env.example`** con las variables requeridas documentadas

---

# 13. API Pública

## Base URL

```
/api/
```

## Endpoints

### Auth

| Método | URL | Propósito | Entrada | Salida | Errores |
|---|---|---|---|---|---|
| POST | `/api/auth/login/` | Obtener tokens JWT | `{ username, password }` | `{ access, refresh }` | 401 credenciales inválidas |
| POST | `/api/auth/refresh/` | Refrescar access token | `{ refresh }` | `{ access }` | 401 token inválido/expirado |
| GET | `/api/auth/me/` | Datos del usuario actual | — | `{ id, username, email, first_name, last_name }` | 401 no autenticado |

### Tenants

| Método | URL | Propósito | Entrada | Salida | Errores |
|---|---|---|---|---|---|
| GET | `/api/tenants/` | Listar tenants | — | Lista paginada | 401 |
| POST | `/api/tenants/` | Crear tenant | `{ rnc, razon_social, ... }` | Tenant creado | 400 validación, 401 |
| GET | `/api/tenants/{id}/` | Obtener tenant | — | Tenant | 404, 401 |
| PUT | `/api/tenants/{id}/` | Actualizar tenant | `{ ... }` | Tenant actualizado | 400, 404, 401 |
| DELETE | `/api/tenants/{id}/` | Eliminar tenant | — | 204 | 404, 401 |

### Certificados

| Método | URL | Propósito | Entrada | Salida | Errores |
|---|---|---|---|---|---|
| GET | `/api/certificados/` | Listar certificados (sin datos sensibles) | — | Lista paginada | 401 |
| POST | `/api/certificados/` | Subir .p12 cifrado | `{ tenant, certificado_p12_b64, password, fecha_activacion, fecha_vencimiento }` | Certificado (sin p12 ni password) | 400 base64 inválido, 401 |
| GET | `/api/certificados/{id}/` | Obtener certificado | — | Certificado (sin datos sensibles) | 404, 401 |

### Secuencias NCF

| Método | URL | Propósito | Entrada | Salida | Errores |
|---|---|---|---|---|---|
| GET | `/api/secuencias/` | Listar secuencias | — | Lista paginada | 401 |
| POST | `/api/secuencias/` | Crear secuencia | `{ tenant, tipo_documento, rango_inicio, rango_fin, proximo_numero, fecha_vencimiento }` | Secuencia | 400 validación, 401 |
| POST | `/api/secuencias/{id}/reservar/` | Reservar siguiente NCF | — | `{ numero_reservado, proximo_numero, agotada }` | 409 secuencia agotada/vencida, 404, 401 |

### Documentos e-CF

| Método | URL | Propósito | Entrada | Salida | Errores |
|---|---|---|---|---|---|
| GET | `/api/documentos/` | Listar documentos | Filtros: `tenant`, `encf`, `tipo_documento`, `estado` | Lista paginada | 401 |
| POST | `/api/documentos/` | Crear documento | `{ tenant, tipo_documento, encf, fecha_emision }` | Documento | 400, 401 |
| GET | `/api/documentos/{id}/` | Obtener documento (con xml_unsigned_hex) | — | Documento detalle | 404, 401 |
| POST | `/api/documentos/{id}/firmar/` | Firmar documento | `{ certificado_id }` | Documento firmado | 400 firma fallida, 404, 401 |
| POST | `/api/documentos/{id}/enviar/` | Enviar a DGII | `{ token }` | Documento enviado | 400 envío fallido, 404, 401 |
| POST | `/api/documentos/{id}/aceptar/` | Marcar como aceptado | — | Documento aceptado | 400 transición inválida, 404, 401 |
| POST | `/api/documentos/{id}/rechazar/` | Marcar como rechazado | `{ dgii_response }` | Documento rechazado | 400 transición inválida, 404, 401 |
| POST | `/api/documentos/{id}/contingencia/` | Poner en contingencia | — | Documento en contingencia | 400 transición inválida, 404, 401 |
| POST | `/api/documentos/{id}/consultar-estado/` | Consultar estado en DGII | `{ token }` | Documento (estado actualizado) | 400 sin track_id, 404, 401 |
| POST | `/api/documentos/{id}/rfce/` | Enviar como RFCE (tipo 32) | `{ token }` | Documento enviado | 400 no es tipo 32, 404, 401 |
| POST | `/api/documentos/batch-enviar/` | Enviar múltiples documentos | `{ documento_ids: [1,2,3], token }` | `{ total_enviados, total_errores, results }` | 401 |

### Build XML

| Método | URL | Propósito | Entrada | Salida | Errores |
|---|---|---|---|---|---|
| POST | `/api/build/31/` | Construir XML tipo 31 | JSON completo (emisor, comprador, totales, items) | `{ tipo_ecf, xml, fecha_hora_firma }` | 400 XSD/missing field, 401 |
| POST | `/api/build/32/` | Construir XML tipo 32 | JSON completo | Igual | Igual |
| POST | `/api/build/33/` | Construir XML tipo 33 | JSON con informacion_referencia | Igual | Igual |
| POST | `/api/build/34/` | Construir XML tipo 34 | JSON con informacion_referencia + indicador_nota_credito | Igual | Igual |

### Receptor

| Método | URL | Propósito | Entrada | Salida | Errores |
|---|---|---|---|---|---|
| POST | `/api/recibir/` | Recibir e-CF de otro contribuyente | `{ tenant, xml_signed, formato: "xml"|"base64" }` | `{ id, encf, rnc_emisor, estado }` | 400 XML inválido, 409 duplicado, 401 |

### Catálogos

| Método | URL | Propósito | Entrada | Salida | Errores |
|---|---|---|---|---|---|
| GET | `/api/catalogos/` | Listar catálogos disponibles | — | `{ catalogos: [...] }` | 401 |
| GET | `/api/catalogos/{nombre}/` | Obtener catálogo | — | `{ nombre, items: [...] }` | 404 catálogo no encontrado, 401 |

### Export

| Método | URL | Propósito | Entrada | Salida | Errores |
|---|---|---|---|---|---|
| GET | `/api/export/{id}/` | Descargar XML de un documento | — | `application/xml` attachment | 404 sin XML, 401 |
| GET | `/api/export/historial/{tenant_id}/` | Historial de documentos como JSON | — | JSON con lista de documentos | 404 tenant no existe, 401 |

### Webhooks

| Método | URL | Propósito | Entrada | Salida | Errores |
|---|---|---|---|---|---|
| GET | `/api/webhooks/` | Listar suscripciones | — | Lista paginada | 401 |
| POST | `/api/webhooks/` | Crear suscripción | `{ tenant, url, events, secret }` | Suscripción | 400, 401 |
| PUT | `/api/webhooks/{id}/` | Actualizar suscripción | `{ ... }` | Suscripción | 400, 404, 401 |
| DELETE | `/api/webhooks/{id}/` | Eliminar suscripción | — | 204 | 404, 401 |

---

# 14. Extensibilidad

## ¿Cómo se agrega un nuevo tipo de e-CF?

1. **Crear dataclass** en `ecf_builder/models.py` (ej: `ECF41` para tipo 41 Compras)
2. **Crear función builder** en `ecf_builder/builder.py` (ej: `build_ecf41(doc)`)
3. **Agregar XSD** en `xsd/e-CF 41 v.1.0.xsd`
4. **Crear wrapper** en `ecf_builder/__init__.py` (ej: `ecf41_to_xml(doc)`)
5. **Crear serializer** en `ecf_api/serializers.py` (ej: `BuildECF41Serializer`)
6. **Agregar case** en `BuildXMLView.post()` (`ecf_api/views.py:372-377`)
7. **Crear migración** si se necesita nuevo `TipoDocumento` choice

No hay abstract factory ni plugin system. Cada tipo se agrega con código explícito.

## ¿Cómo se agrega un nuevo proveedor de certificados?

No hay abstraction de proveedor. El sistema solo soporta certificados PKCS12 (.p12). Para agregar otro formato:
1. Crear nuevo loader en `ecf_signing/` (ej: `pem_loader.py`)
2. Modificar `sign_ecf()` para aceptar el nuevo formato
3. O crear una función separada (recomendado para no romper la API existente)

## ¿Cómo se agrega un nuevo país?

**No es viable sin reescribir significativamente**. El sistema está profundamente acoplado a la DGII:
- La estructura XML es específica de la DGII (etiquetas `ECF`, `Encabezado`, `IdDoc`, `Emisor`, `Comprador`, etc.)
- Los XSD son de la DGII
- El cliente DGII tiene endpoints específicos
- Los catálogos son de la DGII

Para otro país habría que:
1. Crear nuevos dataclasses para la estructura XML del otro país
2. Crear nuevos builders
3. Crear nuevos XSD
4. Crear un nuevo cliente para la API de ese país
5. Crear nuevos catálogos

No hay abstraction layer para "país" o "proveedor fiscal".

---

# 15. Limitaciones Actuales

## No implementado

| Limitación | Impacto | Esfuerzo estimado |
|---|---|---|
| **Sin RBAC** | Cualquier usuario autenticado puede todo | Alto |
| **Sin tenant isolation automático** | Un usuario puede ver datos de otros tenants | Alto |
| **Sin cola de procesamiento** | Todo es síncrono, no hay workers | Alto |
| **Sin reintentos** | Un fallo de red requiere reintento manual | Medio |
| **Sin blacklisting de JWT** | Tokens no se invalidan después de logout | Bajo |
| **Sin logging estructurado** | Difícil diagnosticar en producción | Medio |
| **Sin métricas** | No hay visibility del sistema | Medio |
| **Sin tracing** | No hay distributed tracing | Medio |
| **Sin auditoría de quién ejecutó qué** | No hay accountability | Medio |
| **Sin HTTPS forzado** | Depende del deploy | Bajo |
| **Sin `.env.example`** | Difícil setup inicial | Bajo |
| **Sin health check endpoint** | No hay forma de verificar que el sistema está vivo | Bajo |
| **Sin rate limiting** | No hay protección contra abuso | Medio |
| **Sin CORS configurado** | No se puede consumir desde otro dominio | Bajo |
| **Sin paginación configurada** | `PAGE_SIZE=50` pero sin offset/limit custom | Bajo |
| **Sin filtros avanzados** | Solo filtros por campos exactos (no rangos, no búsqueda) | Medio |
| **Sin validación de RNC contra DGII** | Se confía en que el cliente envía un RNC válido | Bajo |
| **Sin validación de NCF contra secuencia** | El `encf` del documento no se valida contra la secuencia del tenant | Medio |
| **Sin firma verificada con herramienta externa** | Solo se verifica con xmlsec en tests, no en producción | Bajo |
| **Sin certificado de PSC autorizada** | No se puede probar contra DGII real | Bloqueante |
| **XSD e-CF 47 sin builder** | Tipo 47 (Pagos al Exterior) no se puede generar | Bajo |
| **`signxml` declarado pero no usado** | Dependencia muerta en `requirements.txt` | Bajo |

---

# 16. Deuda Técnica

## Código Duplicado

| Ubicación | Duplicación |
|---|---|
| `_build_id_doc()` vs `_build_id_doc33()` vs `_build_id_doc34()` | ~80% de código duplicado. Las tres funciones construyen `<IdDoc>` con campos casi idénticos. Se podrían unificar con un parámetro `tipo`. |
| `_build_comprador31()` vs `_build_comprador32()` | ~90% de código duplicado. `Comprador31` tiene 2 campos obligatorios, `Comprador32` tiene todos opcionales. Se podría unificar con un parámetro `obligatorio`. |
| `BuildXMLView.post()` — casos 31/32/33/34 | Cada caso repite la creación de dataclasses. Se podría refactorizar con un factory pattern. |
| `submit_ecf()` y `submit_rfce()` en `client.py` | ~70% de código duplicado. Mismo patrón HTTP POST multipart. |

## Acoplamiento

| Acoplamiento | Riesgo |
|---|---|
| `ecf_api/views.py` importa `ecf_builder`, `ecf_signing`, `ecf_dgii_client` directamente | Si se quita un módulo, la API rompe |
| `views.py` crea dataclasses de `ecf_builder` inline (no hay un mapper separado) | El view layer conoce la estructura del dominio XML |
| `webhooks.py` está acoplado a `DocumentoECF` | Difícil de reusar para otros eventos |
| `sign_ecf()` inyecta `<FechaHoraFirma>` por defecto | La función tiene efectos secundarios (muta el XML de entrada) |

## Riesgos

| Riesgo | Severidad | Descripción |
|---|---|---|
| **Sin tenant isolation** | Crítico | Cualquier usuario puede acceder a datos de cualquier tenant |
| **Sin RBAC** | Crítico | No hay control de acceso granular |
| **JWT sin blacklist** | Medio | Tokens comprometidos no se pueden invalidar |
| **Certificados en requirements.txt** | Bajo | `signxml` es una dependencia no utilizada |
| **XSD no descargados del portal DGII** | Medio | Los XSD en `xsd/` podrían estar desactualizados |
| **Fallback a SQLite** | Medio | En producción, si PostgreSQL falla, el sistema usa SQLite (datos perdidos al reiniciar) |
| **`SECRET_KEY` hardcodeado** | Medio | El fallback es inseguro para producción |

## Puntos Débiles

- `views.py` tiene 659 líneas — debería dividirse en módulos más pequeños
- `serializers.py` tiene 352 líneas — muchos serializers no se reutilizan
- No hay tests de integración contra DGII real (solo mocks)
- No hay tests de carga/concurrencia más allá de NCF
- El modelo `DocumentoECFRecibido` tiene un parseador XML inline en `views.py:498-530` — debería ser una función separada

---

# 17. Roadmap Técnico

## Nivel Empresarial — Lo que faltaría

### Fase 1: Seguridad (Bloqueante)
1. **RBAC**: Roles (Admin, Emisor, Receptor, Auditor), permisos por acción, middleware de autorización
2. **Tenant isolation**: Middleware que filtra queries por tenant automáticamente
3. **JWT blacklist**: Redis o DB para invalidar tokens
4. **Rate limiting**: `django-ratelimit` o similar
5. **CORS**: `django-cors-headers` configurado
6. **Secretos**: `.env.example`, rotación de `ECF_CERT_ENCRYPTION_KEY`, vault para secretos

### Fase 2: Observabilidad
1. **Logging estructurado**: JSON logging con `python-json-logger`
2. **Métricas**: Prometheus con `django-prometheus`
3. **Tracing**: OpenTelemetry
4. **Health check**: `GET /health/` que verifique DB + DGII connectivity
5. **Audit log**: Modelo `AuditLog` con usuario, acción, timestamp, datos antes/después

### Fase 3: Procesamiento
1. **Cola de tareas**: Celery + Redis o RabbitMQ
2. **Envío asíncrono**: `enviar` y `consultar-estado` como tareas en background
3. **Reintentos**: Exponential backoff con `celery-retry`
4. **Webhooks**: Retry con dead letter queue
5. **Batch processing**: Workers paralelos para envío masivo

### Fase 4: API
1. **Filtros avanzados**: `django-filter` con rangos de fecha, búsqueda por texto
2. **Paginación cursor**: `CursorPagination` para datasets grandes
3. **OpenAPI/Swagger**: `drf-spectacular` para documentación automática
4. **Versioning**: `/api/v1/`, `/api/v2/`
5. **Bulk operations**: Crear/firmar/enviar múltiples documentos en un solo request

### Fase 5: Infraestructura
1. **Containerization**: Dockerfile optimizado multi-stage
2. **CI/CD**: GitHub Actions o GitLab CI
3. **Monitoring**: Sentry para errores, Grafana para dashboards
4. **Backup**: Automático de PostgreSQL
5. **Disaster recovery**: Plan de recuperación documentado

### Fase 6: Testing
1. **Tests de integración contra DGII**: Con certificado de PSC autorizada
2. **Tests de carga**: Locust o k6 para volumen
3. **Tests de seguridad**: OWASP ZAP o similar
4. **Mutation testing**: `mutmut` para validar la efectividad de los tests

---

# 18. Árbol del Proyecto

```
AURON-ECF/
├── auron_ecf/                    # Proyecto Django
│   ├── __init__.py
│   ├── settings.py               # Configuración: DB, JWT, DRF, encryption key
│   ├── urls.py                   # Root URL routing → /api/ → ecf_api.urls
│   ├── wsgi.py                   # WSGI entry point
│   └── asgi.py                   # ASGI entry point
│
├── ecf_data/                     # Capa de persistencia (Django ORM)
│   ├── __init__.py
│   ├── apps.py                   # AppConfig: "ecf_data"
│   ├── models.py                 # 6 modelos + helpers de cifrado Fernet
│   ├── admin.py                  # Django admin registrado (Tenant, Cert, Secuencia, Doc)
│   ├── migrations/
│   │   ├── 0001_initial.py       # Tenant, CertificadoDigital, SecuenciaNCF, DocumentoECF
│   │   └── 0002_...py            # WebhookSubscription, DocumentoECFRecibido
│   ├── views.py                  # Vacío (no se usa)
│   └── tests.py                  # Vacío (tests están en tests/)
│
├── ecf_builder/                  # Motor de construcción XML
│   ├── __init__.py               # Wrapper functions: ecf31_to_xml, ecf32_to_xml, etc.
│   ├── models.py                 # 13 dataclasses: ECF31-34, IdDoc, Emisor, Comprador, etc.
│   ├── builder.py                # Funciones lxml: build_ecf31-34, helpers _build_*
│   ├── validator.py              # XSD validation con _relax_signature_slot()
│   └── exceptions.py             # ECFBuilderError, ECFValidationError, ECFMissingFieldError
│
├── ecf_signing/                  # Motor de firma XMLDSIG
│   ├── __init__.py               # Exporta sign_ecf + excepciones
│   ├── signer.py                 # Firma enveloped: digest, signed_info, signature, assembly
│   ├── certificate_loader.py     # Carga PKCS12 → (key_pem, cert_pem)
│   └── exceptions.py             # ECFSigningError + 3 subclases
│
├── ecf_dgii_client/              # Cliente HTTP contra DGII
│   ├── __init__.py               # Exporta 6 funciones + excepciones
│   ├── client.py                 # 6 endpoints: auth, submit, query (×3), rfce
│   └── exceptions.py             # DGIIClientError + 7 subclases
│
├── ecf_api/                      # API REST (DRF)
│   ├── __init__.py
│   ├── apps.py                   # AppConfig: "ecf_api"
│   ├── urls.py                   # Router + 12 URL patterns
│   ├── views.py                  # 5 ViewSets + 5 APIViews (659 líneas)
│   ├── serializers.py            # 15 serializers (352 líneas)
│   └── webhooks.py               # dispatch_webhooks() con HMAC-SHA256
│
├── xsd/                          # XSD oficiales de la DGII
│   ├── e-CF 31 v.1.0.xsd        # Factura Crédito Fiscal
│   ├── e-CF 32 v.1.0.xsd        # Factura Consumo
│   ├── e-CF 33 v.1.0.xsd        # Nota de Débito
│   ├── e-CF 34 v.1.0.xsd        # Nota de Crédito
│   └── e-CF 47 v.1.0.xsd        # Pagos al Exterior (sin builder)
│
├── tests/                        # Suite de tests
│   ├── conftest.py               # Genera ECF_CERT_ENCRYPTION_KEY para tests
│   ├── fixtures/
│   │   ├── sample_unsigned_ecf31.xml
│   │   └── test_certificate.p12  # Cert autofirmado (password: pass123)
│   ├── test_api.py               # 31 tests: auth, CRUD, build, lifecycle
│   ├── test_builder.py           # 15 tests: build + XSD validation
│   ├── test_data_models.py       # 21 tests: modelos + concurrencia NCF
│   ├── test_signer.py            # 4 tests: firma, cert errors
│   ├── test_integration_build_sign_validate.py  # 9 tests: build→sign→verify (4 internos + 5 externos)
│   ├── test_dgii_client_unit.py  # 11 tests: DGII client con mocks
│   ├── test_dgii_client_integration.py  # 2 tests: DGII real (1 xfail)
│   ├── test_fase8.py             # 39 tests: receptor, catálogos, export, webhooks, RFCE, batch
│   └── test_webhooks.py          # 13 tests: webhook dispatch unit + integración
│
├── conftest.py                   # Root conftest: auto-detect PostgreSQL, fallback SQLite
├── docker-compose.yml            # PostgreSQL 16 Alpine (puerto 5434:5432)
├── pyproject.toml                # Build config, dependencies, pytest config
├── requirements.txt              # Dependencias pinned (26 paquetes)
├── manage.py                     # Django management
├── AGENT.md                      # Documentación para agents de código
├── NOTES.md                      # Decisiones técnicas, endpoints DGII confirmados
├── Checklist_requisitos_DGII.md  # Requisitos administrativos ante la DGII
└── .gitignore                    # (debería existir)
```

---

# 19. Decisiones de Arquitectura

| Decisión | Alternativa descartada | Razón |
|---|---|---|
| **XMLDSIG manual (lxml+cryptography)** en vez de `signxml` | `signxml` | No permite controlar C14N ni el orden de xmlns. La DGII requiere serialización exacta. |
| **Dataclasses** para modelo de dominio XML en vez de Django ORM o Pydantic | Django models, Pydantic | Las dataclasses son más ligeras, no necesitan DB, y son más fáciles de serializar a XML. |
| **`write_c14n()` de lxml** para canonicalización en vez de manual | Función manual `_sort_xmlns_attrs()` (eliminada) | `write_c14n()` es el estándar C14N 1.0, consistente con lo que `xmlsec1 --verify` usa. Eliminó la necesidad del hack de ordenamiento. |
| **Fernet** para cifrado de certificados en vez de AES directo | AES-GCM manual | Fernet es más seguro (HMAC incluido), más simple, y está en `cryptography`. |
| **`select_for_update()`** para concurrencia NCF en vez de Redis locks o UUIDs | Redis, UUIDs | La DB es la fuente de verdad. El lock a nivel de fila es la abstracción correcta para secuencias. |
| **Django** en vez de FastAPI o Flask | FastAPI, Flask | Se eligió por el admin, ORM, migraciones, y DRF. El proyecto ya estaba en Django. |
| **httpx** en vez de `requests` o `aiohttp` | `requests`, `aiohttp` | httpx es moderno, soporta async (aunque no se usa), y tiene mejor API para multipart. |
| **`_relax_signature_slot()`** en vez de modificar XSD en disco | Modificar XSD | No se debe modificar los archivos XSD oficiales. La relajación es solo en memoria para validación pre-firma. |
| **Estructura plana** de módulos en vez de Clean Architecture | Clean Architecture, DDD | Para el tamaño actual, la complejidad adicional no justifica la separación. |
| **Síncrono** en vez de async workers | Celery, dramatiq | El volumen actual (POS de restaurante) no requiere procesamiento asíncrono. Se puede agregar después. |
| **`inject_fecha_hora_firma=False`** para semilla | Crear un XML de semilla separado | Más simple que tener dos caminos de construcción de XML. Un parámetro booleano es suficiente. |

---

# 20. Resumen Ejecutivo

## Fortalezas

1. **Firma XMLDSIG correcta**: Implementada manualmente con control total sobre cada paso. Verificada con `xmlsec1 --verify` (tests externos 5/5). C14N 1.0 consistente.
2. **Validación XSD**: Los 4 tipos (31-34) validan contra los XSD oficiales de la DGII.
3. **Concurrencia NCF**: `select_for_update()` con test real de 10 procesos en PostgreSQL. Sin duplicados.
4. **Cifrado de certificados**: Fernet en reposo, nunca se expone el .p12 ni la contraseña.
5. **Código limpio**: Separación clara de responsabilidades. Cada módulo tiene una función.
6. **Suite de tests**: 145 tests contra PostgreSQL real. Cobertura de modelos, API, builder, firma, webhooks, integración.
7. **DGIIClient completo**: 6 endpoints, parsing de JSON y XML, manejo de errores granular.
8. **Webhooks con HMAC-SHA256**: Firma de payloads, manejo de timeout, logging.

## Debilidades

1. **Sin RBAC ni tenant isolation**: Seguridad insuficiente para multi-tenant.
2. **Sin cola de procesamiento**: Todo síncrono, no escala.
3. **Sin logging/métricas/tracing**: Difícil operar en producción.
4. **Sin reintentos**: Un fallo de red requiere reintento manual.
5. **JWT sin blacklist**: Tokens no se invalidan.
6. **Código duplicado**: Builder tiene funciones casi idénticas para cada tipo.
7. **views.py monolítico**: 659 líneas, debería dividirse.
8. **Dependencia muerta**: `signxml` en requirements pero no se usa.

## Riesgos

| Riesgo | Impacto | Probabilidad |
|---|---|---|
| Sin tenant isolation | Acceso no autorizado a datos de otros tenants | Alta (si hay múltiples usuarios) |
| Sin certificado PSC | No se puede completar la integración con DGII | Actual (bloqueante) |
| XSD desactualizados | La DGII rechaza documentos válidos | Media |
| Sin logging | Difícil diagnosticar problemas en producción | Alta |
| JWT sin blacklist | Tokens comprometidos siguen válidos | Media |
| Fallback a SQLite | Pérdida de datos en producción si PostgreSQL falla | Baja (si el deploy es correcto) |

## Nivel de Madurez

**5/10**

- **Funcionalidad**: El core funciona (build, sign, submit, query). 4/4 tipos de e-CF implementados.
- **Testing**: 145 tests verdes. Concurrencia real verificada.
- **Seguridad**: Básica (JWT, Fernet). Falta RBAC, tenant isolation, blacklist.
- **Operabilidad**: Mínima (sin logging, métricas, health checks).
- **Escalabilidad**: No escala más allá de un solo proceso síncrono.
- **Documentación**: Buena para desarrollo (AGENT.md, NOTES.md). Sin API docs automática.

Es un **MVP funcional** con la firma y construcción correctas. Está listo para pre-certificación con DGII (si se obtiene el certificado PSC). No está listo para producción multi-tenant sin las fases de seguridad y operabilidad.
