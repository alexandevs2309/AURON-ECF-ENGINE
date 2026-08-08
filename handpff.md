# Handoff — Corrección de Anulación de e-CF (DGII)

> Proyecto: **auron-ecf-engine** (`/home/alexander/Escritorio/auron-ecf-engine`)
> Fecha: 2026-08-07

---

## Objetivo

Corregir la funcionalidad de anulación de e-CF del motor DGII:

1. **Reemplazar el contrato inválido de `anular_ecf`**: hoy envía JSON a
   `/recepcion/api/anulacion` (endpoint inexistente). El contrato real de DGII es
   **XML firmado vía multipart** a `anulacionrangos/api/operaciones/anularrango`.
2. **Crear un builder de solicitud de anulación de rangos**
   (`build_solicitud_anulacion_xml`), que genere el XML firmado del pedido.
3. **Convertir el view `anular`** para que anular un e-CF **aceptado** emita una
   **Nota de Crédito Electrónica (tipo 34)** reutilizando el pipeline existente
   (reservar → construir → firmar → enviar).
4. **Actualizar tests y documentación** (`docs/ARCHITECTURE.md`).

**Decisión del usuario (ya tomada):** "Corregir cliente + Nota de Crédito"
(la opción recomendada). La vista dedicada a anulación por rangos **NO** fue
seleccionada — el rango se usa solo como contrato del cliente HTTP.

---

## Estado actual

- [x] **Investigación completa** (todo #1): contrato real verificado contra el
      repo de referencia `victors1681/dgii-ecf` (src/networking/RestApi.ts) y el
      PDF oficial de DGII "Formato Anulación de e-NCF v1.0".
- [x] Todo #2: builder `build_solicitud_anulacion_xml` + tests — **completado**
      (`ecf_builder/anulacion.py` + `tests/test_anulacion_builder.py`, 15 tests).
      **Raíz confirmada por el XSD oficial** `ANECF v.1.0` (descargado de la
      documentación e-CF de la DGII, guardado en `xsd/ANECF v.1.0.xsd`):
      elemento raíz `ANECF`, `Version` = `"1.0"`, wrapper `<Secuencias>`.
      Validación XSD: `ecf_builder/validator.py::validate_anulacion`.
- [x] Todo #3: corregir `anular_ecf` (XML firmado multipart) + tests mock —
      **completado** (`ANULAR_ENDPOINT` → `anulacionrangos/api/operaciones/anularrango`,
      firma `anular_ecf(signed_xml, token, ...)`; `tests/test_dgii_client_unit.py`)
- [x] Todo #4: convertir view `anular` a Nota de Crédito tipo 34 —
      **completado** (`_datos_nota_credito` + pipeline reservar→construir→firmar→enviar;
      persiste la NC como DocumentoECF tipo 34; responde `nota_credito` en el body)
- [x] Todo #5: actualizar tests existentes + correr suite pytest —
      **completado** (mocks de `anular_ecf` migrados a `submit_ecf` en
      `tests/test_anulacion_observado.py`; suite completa verde)

---

## Archivos en los que estoy trabajando

| Archivo | Qué tocar |
|---|---|
| `ecf_dgii_client/client.py` | **Fix principal.** `ANULAR_ENDPOINT` (línea 36) → `anulacionrangos/api/operaciones/anularrango`. `anular_ecf` (línea 269, decorada `@retry_dgii()`): cambiar a XML firmado multipart. `REQUEST_TIMEOUT = 30.0` (línea 44). Seguir el patrón de `submit_ecf`. |
| `ecf_api/views.py` | Acción `anular` (líneas 724–752): reemplazar la llamada directa a `anular_ecf` por emisión de Nota de Crédito E34. Helpers a reutilizar: `_construir_xml` (119), `_reservar_encf` (102), `_obtener_token_dgii` (215), `_token_de` (247). Patrón de referencia: `contingencia` (706–716) + `enviar` (625+). |
| `ecf_builder/` (`builder.py`, `__init__.py`, `models.py`) | Crear el builder de anulación (nuevo módulo o función) siguiendo el patrón `build_ecf3x` + `ecf*_to_xml`. `models.py` ya tiene los dataclasses ECF34 (InformacionReferencia, CodigoModificacion, IndicadorNotaCredito). |
| `ecf_signing/signer.py` | `sign_ecf(xml_bytes, p12_bytes, password, ...)` — XMLDSIG enveloped (c14n + rsa-sha256). Se reutiliza para firmar el XML de anulación y la NC. |
| `ecf_api/serializers.py` | `AnularDocumentoSerializer` (línea 204): campos actuales `token` (opcional) y `motivo` (requerido, max 200). Evaluar si hace falta más input para la NC. |
| `ecf_data/models.py` | `DocumentoECF`, `SecuenciaNCF.reservar_siguiente_numero()`, `EstadoDocumento`, `marcar_anulado()` / `marcar_observado()` (lanzan `ValueError`), helpers Fernet. |
| `tests/test_anulacion_observado.py` | **Mocks de `anular_ecf` en líneas 189 y 222** — deben actualizarse a la nueva firma/semántica. |
| `tests/test_dgii_client_unit.py` | Patrón de mock: `ecf_dgii_client.client.httpx.post` (línea 48). Extender con tests del nuevo `anular_ecf` (assert multipart + endpoint). |
| `tests/test_build_action.py`, `tests/test_api.py` | Fixtures reutilizables: `_build_32_payload()`, `_create_test_p12_bytes()`. |
| `docs/ARCHITECTURE.md` | Línea 104 documenta el contrato viejo (`anular_ecf \| /recepcion/api/anulacion \| POST`) — actualizar. |
| `NOTES.md` | Línea 187 ya documenta el endpoint correcto (`/api/operaciones/anularrango`, POST xml multipart + Bearer → JSON `{rnc, codigo, nombre, mensajes}`) — sirve de validación. |

---

## Cosas que han cambiado (hallazgos verificados)

- **El endpoint real de anulación es `anulacionrangos/api/operaciones/anularrango`**
  (POST **XML firmado multipart** + token Bearer). No `/recepcion/api/anulacion`, no JSON.
  Confirmado en `victors1681/dgii-ecf` (`ENDPOINTS.VOID`) y en `NOTES.md` del propio repo.
- **Semántica oficial de DGII (comunidad oficial DGII + PDF "Formato Anulación de e-NCF v1.0"):**
  el servicio de anulación **solo** anula e-NCF **no usados** o e-CF que **nunca fueron
  firmados/enviados a DGII o receptor**. Un e-CF **aceptado** se anula emitiendo una
  **Nota de Crédito Electrónica (tipo 34)**. → Esto valida el diseño elegido.
- **Estructura del XML de anulación** (ortografía exacta de DGII, con acentos):
  - `<Encabezado>`: `Version` (1.00), `RncEmisor`, `CantidadeNCFAnulados`,
    `FechaHoraAnulacioneNCF` (formato `dd-MM-AAAA HH:mm:ss`)
  - `<DetalleAnulacion>`: hasta 10 `<Anulacion>` con `NoLinea`, `TipoeCF`,
    `TablaRangoSecuenciasAnuladaseNCF` (`SecuenciaeNCFDesde` / `SecuenciaeNCFHasta`
    en formato `E` + tipo(2) + secuencia(10)) y `CantidadeNCFAnulados`
  - `<Signature>`: firmado con el mismo `sign_ecf` que los e-CF normales.
  - **Respuesta**: JSON `{rnc, codigo, nombre, mensajes}`.
- **Formato e-NCF en todo el sistema**: `E` + tipo (2 dígitos) + secuencia (10 dígitos)
  = 13 caracteres (`_reservar_encf`, views.py:102–116).
- **Requisitos ECF34** para la Nota de Crédito: `InformacionReferencia` obligatoria
  (minOccurs=1, línea 409 del XSD) con `CodigoModificacion=1` (Anula);
  `IndicadorNotaCredito` 0 = ≤30 días / 1 = >30 días; fechas `DD-MM-YYYY`,
  `FechaHoraFirma` `DD-MM-YYYY HH:MM:SS`.
- **`anular_ecf` actual** (firma a reemplazar): `anular_ecf(encf, rnc_emisor, motivo, token, *, ambiente=1, timeout=REQUEST_TIMEOUT)`; payload JSON `{encf, rncEmisor, ...}` (líneas 269–300).
- **Otros endpoints verificados** del repo de referencia (para contexto futuro):
  `recepcion/api/FacturasElectronicas`, `recepcionfc/api/recepcion/ecf`,
  `consultaestado/api/Consultas/Estado`, `ConsultaTrackIds/api/TrackIds/Consulta`,
  `consultadirectorio/api/consultas/...`, `aprobacionComercial/api/AprobacionComercial`;
  bases `https://ecf.dgii.gov.do`, `https://fc.dgii.gov.do`, `https://statusecf.dgii.gov.do`.
- **URLs de timbre QR** (verificadas, no críticas para esta tarea): FC
  `https://fc.dgii.gov.do/{env}/consultatimbrefc?rncemisor&encf&montototal&codigoseguridad`;
  eCF `https://ecf.dgii.gov.do/{env}/consultatimbre?...` (omite `RncComprador` para E43/E47).

---

## Cosas que hemos intentado y han fallado

| Intento | Resultado |
|---|---|
| **`anular_ecf` con JSON a `/recepcion/api/anulacion`** (estado actual del código) | **Bug raíz.** El endpoint no existe; DGII rechaza. Es lo que estamos arreglando. |
| Localizar XSD de anulación en el repo (`xsd/` y raíz) | **Resuelto 2026-08-07:** descargado el XSD oficial `ANECF v.1.0` de la página de documentación e-CF de la DGII y guardado en `xsd/ANECF v.1.0.xsd`. |
| Página de ayuda oficial: `https://ecf.dgii.gov.do/testecf/anulacionrangos/help/index.html` | Devuelve solo el título "FE Anulación de Rangos API" (SPA con JS, sin contenido útil). |
| Swagger del servicio: `https://ecf.dgii.gov.do/testecf/anulacionrangos/swagger/docs/v1` | **Transport error.** No accesible. |
| Glob `**/*.{xsd,wsdl}` en el workspace | Sin resultados. |

**Incógnita resuelta 2026-08-07:** el XSD oficial `ANECF v.1.0` confirma el
elemento raíz **`ANECF`** (no `AnulacionRango`), `Version` = `"1.0"`, el wrapper
`<Secuencias>` dentro de `TablaRangoSecuenciasAnuladaseNCF`, y un `<xs:any>`
final (slot del `<Signature>`). El builder ya fue corregido y valida contra el XSD
(`validate_anulacion`).

---

## Lo que tenemos planeado a continuación

1. **Todo #2 — Builder de anulación de rangos:**
   - Crear `build_solicitud_anulacion_xml(...)` (nuevo módulo en `ecf_builder/`,
     p.ej. `ecf_builder/anulacion.py`, o función en `builder.py`).
   - Generar el árbol lxml: `Encabezado` + `DetalleAnulacion` (≤10 rangos) según la
     estructura verificada. Fecha/hora en `dd-MM-AAAA HH:mm:ss`, secuencias `E+tipo(2)+secuencia(10)`.
   - Validar inputs (tipos válidos, rangos, cantidades) y escribir tests del builder.
2. **Todo #3 — Corregir el cliente `anular_ecf`:**
   - Cambiar `ANULAR_ENDPOINT` (línea 36) a `anulacionrangos/api/operaciones/anularrango`.
   - Cambiar firma para recibir el XML firmado (bytes) + token; enviar **multipart**
     con el XML firmado (patrón de `submit_ecf`/`submit_rfce` del propio archivo).
   - Parsear respuesta JSON `{rnc, codigo, nombre, mensajes}` reutilizando
     `_parse_response` / excepciones existentes.
   - Tests mock en `tests/test_dgii_client_unit.py` (assert endpoint + multipart + Bearer).
   - Actualizar export en `ecf_dgii_client/__init__.py` si aplica.
3. **Todo #4 — Convertir el view `anular` (views.py:724–752):**
   - Para e-CF `ACEPTADO`: reservar e-NCF tipo 34 (`_reservar_encf(tenant, 34)`),
     construir+validar ECF34 (`_construir_xml`), firmar y enviar (`submit_ecf`) con
     `InformacionReferencia` → `CodigoModificacion=1` y el `motivo`.
   - Actualizar `AnularDocumentoSerializer` si se requiere más input.
   - Mantener `marcar_anulado`, webhooks y `log_action` según el flujo actual.
4. **Todo #5 — Tests y docs:**
   - Actualizar mocks de `anular_ecf` en `tests/test_anulacion_observado.py` (líneas 189 y 222).
   - Añadir tests del builder + del nuevo contrato del cliente.
   - Actualizar `docs/ARCHITECTURE.md` (línea 104) y correr la suite completa (pytest).

---

## Referencias externas

- Repo de referencia: `https://github.com/victors1681/dgii-ecf`
  (`src/networking/RestApi.ts`, `src/networking/restClient.ts`, `src/utils/generateQRCode.ts`)
- Paquete PyPI `ecf-dgii` (SDK de SSD, API propia — no es el contrato crudo de DGII, pero
  confirma nombres de campos): `anulacion_rangos` usa `cantidaDeNcfAnulados`,
  `detalleAnulacion[].tipoEcf/cantidadeNcfAnulados/noLinea/secuencias[].desdeEncf/hastaEncf`.
- PDF oficial local: `Descripcion Tecnica Servicios DGII.pdf` (en la raíz del repo).
- XSDs locales: `e-CF 34 v.1.0.xsd` (raíz y `xsd/`) — referencias para la Nota de Crédito.
