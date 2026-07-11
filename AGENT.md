# AGENT.md — auron-ecf-engine

## Qué es este proyecto
Motor de facturación electrónica (e-CF) para República Dominicana,
diseñado para ser multi-tenant a futuro. Primer consumidor real: un
sistema de punto de venta para un restaurante (D'Yiya Restaurant OS),
pero este repositorio es independiente y no depende de ningún otro.

## Estado actual del proyecto
**Última sesión — Fase 4 ✅ Completa.**

- `ecf_signing/` — 4/4 tests en verde.
- `ecf_builder/` tipos 31, 32, 33 y 34 — 15/15 tests en verde.
- `test_integration_build_sign_validate.py` — 4/4 tests en verde (31, 32, 33, 34).
- `ecf_dgii_client/` — cliente HTTP completo con httpx:
  - Autenticación: `get_access_token()`
  - Envío de e-CF: `submit_ecf()`
  - Consulta resultado por TrackId: `query_result_by_trackid()`
  - Consulta TrackIds por RNC+eNCF: `query_trackids()`
  - Consulta estado por RNC+eNCF: `query_status()`
  - Envío RFCE (tipo 32 < $250k): `submit_rfce()`
- Tests: 34 passed, 1 skipped, 1 xfailed (certificado de test rechazado por DGII).
- 5 endpoints verificados contra `Descripcion Tecnica Servicios DGII.pdf`
  (ver auditoría de fuentes más abajo).

Pendiente:
- Obtener certificado de PSC autorizada para probar flujo completo.
- Validar DigestValue contra pre-certificación real.

## Fase actual: Fase 4 ✅ Completa — Builder tipos 33 y 34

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
- Stack: Python >=3.12, lxml, signxml, cryptography, pytest, httpx.
- Nada de Django/DRF/PostgreSQL hasta que se indique explícitamente.
- Nunca loguear, imprimir, ni exponer en mensajes de error: contraseñas
  de certificados, contenido de claves privadas, ni el .p12 en sí.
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
  incluyen `<xs:any minOccurs="1"/>` al final del elemento `ECF` — es
  el slot donde va `<Signature>`. El builder genera XML sin firmar, así
  que `_relax_signature_slot()` relaja esa restricción a
  `minOccurs="0"` en memoria antes de validar. Esto permite que el
  builder funcione independientemente del módulo de firma. **Verificado**:
  el XML firmado (resultado de build→sign) pasa la validación XSD
  original SIN relajación, porque `<Signature>` satisface el
  `<xs:any minOccurs="1"/>`.

- **`ecf_dgii_client/` módulo standalone**: separado de `ecf_signing` y
  `ecf_builder`, mismo patrón de responsabilidad única. Usa `httpx` para
  HTTP. Expone `get_access_token()` como API de alto nivel. Los tests
  de integración están marcados con `pytest.mark.integration` y se
  saltan sin red o certificado.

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
