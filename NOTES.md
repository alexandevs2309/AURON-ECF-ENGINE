# NOTES.md — Decisiones, supuestos y pendientes

## Estructura de firma confirmada

Fuentes consultadas:
1. `App Firma Digital.exe` — strings del assembly .NET revelan:
   - `http://www.w3.org/2001/04/xmldsig-more#rsa-sha256` (SignatureMethod)
   - `http://www.w3.org/2001/04/xmlenc#sha256` (DigestMethod)
   - `XmlDsigEnvelopedSignatureTransform` (transform enveloped)
2. `test.xml` del repo `victors1681/dgii-ecf` — XML de e-CF tipo 31
   firmado con el exe oficial, confirma la estructura completa.

La DGII usa **XMLDSIG enveloped puro**, no XAdES-BES. No hay
`<SignedProperties>` ni política de firma. El nombre "XAdES-BES" en
algunos documentos parece ser impreciso — la implementación real es
XMLDSIG estándar con RSA-SHA256.

## Particularidad crítica: orden de atributos xmlns para el DigestValue

El digest SHA-256 se calcula sobre el XML con los atributos `xmlns` del
elemento raíz ordenados **alfabéticamente**. Sin este orden el valor no
coincide con el que produce el exe oficial.

Documentado en `Digest.ts` del repo de referencia:
> "that trick took me three days to figure why the digested value did
> not match the digested value coming from c# app and dgii server"

Implementado en `_sort_xmlns_attrs()` en `signer.py`.

## signxml descartado

La librería `signxml` (listada en el stack original) no permite controlar
el orden de atributos xmlns ni la serialización exacta necesaria para la
DGII. Se implementó la firma manualmente con `lxml` + `cryptography`.
`signxml` sigue en `pyproject.toml` como dependencia declarada por el
stack obligatorio, pero no se usa en el código.

## XSD validation: slot de Signature

Los XSD oficiales de la DGII incluyen `<xs:any minOccurs="1"/>` al final
del elemento `ECF` — es el slot donde va `<Signature>` después de firmar.
El builder genera XML sin firmar, así que `_relax_signature_slot()` en
`validator.py` relaja esa restricción a `minOccurs="0"` en memoria.

## Para Fase 2 (xml_builder)

- Necesita esquema XSD oficial de la DGII por tipo de documento.
- Tipos 31 (Factura de Crédito Fiscal) y 32 (Factura de Consumo) primero.
- El `test.xml` del repo de referencia es un buen ejemplo de estructura
  de tipo 31 completo.

## Pendiente de validación en pre-certificación

El DigestValue con xmlns ordenados fue validado contra el repo Node.js
pero no contra el ambiente real de la DGII. Antes de ir a producción
hay que firmar un XML con el exe oficial y comparar el DigestValue
byte a byte con el que produce `sign_ecf`.

## Certificado digital: autofirmado vs. PKI oficial

**Estado: Confirmado por documentación oficial.**

Los tests actuales utilizan un certificado autofirmado (`test_certificate.p12`)
únicamente para validar la implementación criptográfica (XMLDSIG). Ese
certificado **no será aceptado** durante el proceso oficial de
certificación de la DGII.

La DGII exige un certificado digital para Procedimiento Tributario
emitido por una Prestadora de Servicios de Confianza (PSC) autorizada
por INDOTEL. El "Instructivo App Firma Digital" indica que el certificado
debe ser válido y emitido por una entidad certificadora autorizada.

Esto deja clara la diferencia entre:
- **Validez criptográfica**: el XML resultante tiene firma XMLDSIG
  correcta (la valida `sign_ecf`). Esto es lo que verifican los tests.
- **Confianza de la PKI**: la DGII solo acepta certificados de PSCs
  autorizadas. Esto se verifica en pre-certificación/producción.

Antes de integrar con el ambiente de pre-certificación (Testecf) será
necesario utilizar un certificado para Procedimiento Tributario emitido
por una PSC autorizada.

## FechaHoraFirma — resuelto (2026-07-11)

Tipo XSD real: `DateTimeValidationType` = string con patrón
`DD-MM-YYYY HH:MM:SS`, sin timezone. Fuente: `e-CF 32 v.1.0.xsd`
oficial.

Decisión: usar **hora local de RD (UTC-4)**, no UTC. Consistente con el
resto de los campos de fecha del documento (`FechaEmision`, etc.), que
tampoco llevan timezone y son de lectura humana local.

Pendiente de confirmación 100%: no hay texto explícito que diga "debe
ser hora local" — es inferencia por consistencia de formato. Se validará
empíricamente en Fase 3 contra el ambiente Testecf.

## Python 3.12 en vez de 3.13

El sistema de desarrollo solo tiene Python 3.12.3. Se bajó
`requires-python` a `>=3.12` en `pyproject.toml`.

## Fase 3 — Resultado real contra Testecf (2026-07-11)

### Endpoints confirmados

| Endpoint | Método | Resultado |
|---|---|---|
| `{base}/autenticacion/api/autenticacion/semilla` | GET | ✅ Funciona. Devuelve XML `<SemillaModel>` |
| `{base}/autenticacion/api/autenticacion/validarsemilla` | POST | ⚠️ Acepta estructura, rechaza certificado ("Certificado Digital No válido") |

**Fuente**: prueba empírica contra `https://ecf.dgii.gov.do/testecf`.

### Semilla: estructura real

```xml
<SemillaModel xmlns:xsi="..." xmlns:xsd="...">
  <valor>viQB2UoWZMmpt2ap...</valor>  <!-- secuencia encriptada -->
  <fecha>2026-07-11T05:36:59.6742514-04:00</fecha>
</SemillaModel>
```

Los atributos `xmlns` del root son `xsi` y `xsd` (no declarados en el
e-CF regular). La fecha incluye timezone offset (`-04:00`).

### Error al enviar semilla firmada — RESUELTO

El error original era que `sign_ecf()` inyectaba `<FechaHoraFirma>`
antes de `<Signature>`, creando 4 hijos en `<SemillaModel>`. El XSD
solo permite 3: `<valor>`, `<fecha>`, y un `<xs:any>` para la firma.

**Fix**: `sign_ecf()` ahora acepta `inject_fecha_hora_firma=False`.
`_sign_seed()` en `ecf_dgii_client/client.py` lo usa.

La DGII ahora acepta la estructura XML. El siguiente error es
"Certificado Digital No válido" — que es el certificado auto-firmado
de test, no la estructura.

### Endpoints oficiales confirmados (PDFs: Servicios DGII + Emisores Electrónicos)

**Autenticación** (base: `https://ecf.dgii.gov.do/{ambiente}/autenticacion`)

| Endpoint | Método | Input | Output |
|---|---|---|---|
| `/api/autenticacion/semilla` | GET | N/A | XML `<SemillaModel>` |
| `/api/autenticacion/validarsemilla` | POST | xml (multipart) | JSON `{token, expira, expedido}` |

**Recepción de e-CF** (base: `https://ecf.dgii.gov.do/{ambiente}/recepcion`)

| Endpoint | Método | Input | Output |
|---|---|---|---|
| `/api/facturaselectronicas` | POST | xml (multipart) + Bearer token | JSON `{trackId, error, mensaje}` |

**Consulta de resultado e-CF** (base: `https://ecf.dgii.gov.do/{ambiente}/consultaresultado`)

| Endpoint | Método | Input | Output |
|---|---|---|---|
| `/api/consultas/estado?trackid={trackid}` | GET | Bearer token | JSON `{trackId, codigo, estado, rnc, eNCF, secuenciaUtilizada, fechaRecepcion, mensajes}` |

**Consulta de trackIds** (base: `https://ecf.dgii.gov.do/{ambiente}/consultatrackids`)

| Endpoint | Método | Input | Output |
|---|---|---|---|
| `/api/trackids/consulta?rncemisor={}&encf={}` | GET | Bearer token | JSON `{trackId, estado, fechaRecepcion}` |

**Consulta de estado e-CF** (base: `https://ecf.dgii.gov.do/{ambiente}/consultaestado`)

| Endpoint | Método | Input | Output |
|---|---|---|---|
| `/api/consultas/estado?rncemisor={}&ncfelectronico={}&rnccomprador={}&codigoseguridad={}` | GET | Bearer token | JSON `{codigo, estado, rncEmisor, ncfElectronico, montoTotal, totalITBIS, fechaEmision, fechaFirma, rncComprador, codigoSeguridad, idExtranjero}` |

**Recepción RFCE** (Resumen Factura Consumo < $250k) — NOTA: dominio diferente `fc.dgii.gov.do`

| Endpoint | Método | Input | Output |
|---|---|---|---|
| `{base}/recepcionfc/api/recepcion/ecf` | POST | xml (multipart) + Bearer token | JSON `{codigo, estado, mensajes, encf, secuenciaUtilizada}` |

**Aprobación Comercial** (base: `https://ecf.dgii.gov.do/{ambiente}/aprobacioncomercial`)

| Endpoint | Método | Input | Output |
|---|---|---|---|
| `/api/aprobacioncomercial` | POST | xml (multipart) + Bearer token | JSON `{mensaje, estado, codigo}` |

**Anulación de e-NCF** (base: `https://ecf.dgii.gov.do/{ambiente}/anulacionrangos`)

| Endpoint | Método | Input | Output |
|---|---|---|---|
| `/api/operaciones/anularrango` | POST | xml (multipart) + Bearer token | JSON `{rnc, codigo, nombre, mensajes}` |

**Consulta Directorio** (base: `https://ecf.dgii.gov.do/{ambiente}/consultadirectorio`)

| Endpoint | Método | Input | Output |
|---|---|---|---|
| `/api/consultas/listado` | GET | Bearer token | JSON array `{nombre, rnc, urlRecepcion, urlAceptacion, urlOpcional}` |
| `/api/consultas/obtenerdirectorioporrnc?RNC={}` | GET | Bearer token | JSON array (mismo formato) |

**Consulta timbre QR** (base: `https://ecf.dgii.gov.do/{ambiente}/consultatimbre`)

| Endpoint | Método | Input | Output |
|---|---|---|---|
| `?rncemisor={}&rnccomprador={}&encf={}&fechaemision={}&montototal={}&fechafirma={}&codigoseguridad={}` | GET | N/A | JSON con datos del timbre + estado |

**Consulta timbre FC QR** — NOTA: dominio `fc.dgii.gov.do`

| Endpoint | Método | Input | Output |
|---|---|---|---|
| `{base}/consultatimbrefc?rncemisor={}&encf={}&montototal={}&codigoseguridad={}` | GET | N/A | JSON con datos del timbre + estado |

**Ambientes**:
- Pre-certificación: `https://ecf.dgii.gov.do/testecf/...`
- Certificación: `https://ecf.dgii.gov.do/certecf/...`
- Producción: `https://ecf.dgii.gov.do/ecf/...`
- RFCE usa dominio: `fc.dgii.gov.do` en vez de `ecf.dgii.gov.do`

### Endpoints NO confirmados (no codificados)

Todos los endpoints arriba están confirmados por PDFs oficiales. Ver `NOTES.md` para estructuras de respuesta detalladas.
