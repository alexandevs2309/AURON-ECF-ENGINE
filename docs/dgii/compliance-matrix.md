# Matriz de Cumplimiento — Funcional (Fase 0 · Auditoría)

> Fecha: 2026-08-11 · Referencia: `docs/dgii/baseline.md`
> Leyenda: **IMPLEMENTED** (código + validación + tests) · **PARTIAL** (parcial)
> **MISSING** (no existe) · **INCORRECT** (existe pero no cumple) · **NOT_APPLICABLE**

Áreas evaluadas contra los requerimientos del proceso de Facturación Electrónica DGII
(Informe Técnico e-CF v1.0, Descripción Técnica Servicios Emisores/Servicios DGII).

| # | Área funcional | Estado | Evidencia | Notas |
|---|----------------|--------|-----------|-------|
| 1 | **Emisión y envío de e-CF 31–34** | IMPLEMENTED | `ecf_builder/builder.py:15-80`, `ecf_builder/models.py:306-349`, `ecf_dgii_client/client.py:274` | Ciclo build → firmar → enviar → consultar estado completo. |
| 2 | **Recepción de e-CF de otros emisores** | IMPLEMENTED | `ecf_api/views.py` (`/api/recibir/`), `ecf_data/models.py:629` `DocumentoECFRecibido` | Almacena XML firmado, valida, calcula montos. |
| 3 | **Acuse de Recibo (ARECF)** | IMPLEMENTED | `ecf_builder/acuse.py`, `ecf_dgii_client/client.py:647` `submit_arecf`, `models.py:693` | Envío al emisor por `emisorreceptor`; Estados 0/1 y `CodigoMotivoNoRecibido` 1-4. Sin XSD ARECF local para validación estructural. |
| 4 | **Anulación de e-CF (ANECF)** | IMPLEMENTED | `ecf_builder/anulacion.py`, `client.py:345`, XSD `ANECF v.1.0.xsd` + checksum ✓ | Confirmación contra XSD oficial. |
| 5 | **Contingencia** | IMPLEMENTED | `ecf_data/models.py:822` `RegistroContingencia`, `ecf_api/alerts.py` (chequeo 72 h), `views.py` (acción contingencia) | Modalidad total/parcial; una activa por tenant; alerta de contingencia vencida. |
| 6 | **Firma digital (XMLDSIG enveloped)** | IMPLEMENTED | `ecf_signing/signer.py` (RSA-SHA256, C14N, `_sort_xmlns_attrs()`), `certificate_loader.py` | Decide `NOTES.md`: XMLDSIG puro, no XAdES; `signxml` descartado. |
| 7 | **Representación impresa** | IMPLEMENTED | `ecf_api/representacion.py` (RI en PDF) | — |
| 8 | **Autenticación DGII (semilla → token)** | IMPLEMENTED | `ecf_dgii_client/client.py:91-252` | Token cacheado en `Tenant.dgii_token` hasta expiración. |
| 9 | **Tipos e-CF 41–46 (Compras, Gastos Menores, Reg. Especiales, Gubernamental, Exportaciones)** | IMPLEMENTED | `build_ecf41`/`_43`/`_44`/`_45`/`_46`, modelos `ECF41/43/44/45/46`, serializers y dispatch API, tests + validación XSD | Los 10 tipos del `TipoeCFType` cubiertos. 46: Exportaciones con `InformacionesAdicionales`, Transporte con `ViaTransporte`, Totales con ITBIS3, `Mineria` opcional. |
| 10 | **Tipo e-CF 47 (Pagos al Exterior)** | IMPLEMENTED | `build_ecf47`, modelo `ECF47`, serializer `BuildECF47Serializer`, dispatch API, tests + validación XSD | Retención ISR obligatoria por ítem; solo servicios (IBoS=2), exentos (IF=4); `TotalISRRetencion` informativo. |
| 11 | **Servicio Consulta Directorio de Emisores** | MISSING | Solo referenciado en docstrings (`serializers.py:583`, `client.py:659`) | `url_receptor` se espera como parámetro; no hay cliente DGII del Directorio. |
| 12 | **Timbre Fiscal y Timbre Fiscal FC** | MISSING | — | Requeridos para tícket/timbrado; pendientes. |
| 13 | **Estatus de Servicios DGII** | MISSING | — | Consulta de mantenimiento/disponibilidad DGII. |
| 14 | **ACECF (Aprobación Comercial)** | MISSING | — | XSD oficial publicado por DGII; sin implementación. |
| 15 | **Reglas fiscales (ITBIS, propina, tolerancia)** | IMPLEMENTED | `ecf_builder/fiscal.py` (18 %, 10 %, 2 %) | ITBIS 18/118 cuando `IndicadorMontoGravado=1`. |
| 16 | **Validadores RNC / cédula / e-NCF** | IMPLEMENTED | `ecf_builder/validators.py` (RNC mod-11, cédula mod-10, e-NCF 13) | — |
| 17 | **Catálogos DGII** | IMPLEMENTED | `ecf_builder/dms_catalog.py`, endpoint `/api/catalogos/` | — |
| 18 | **Seguridad en reposo (certificados)** | IMPLEMENTED | `ecf_data/models.py:20-54`, Fernet AES-128-CBC + HMAC-SHA256 | Clave `ECF_CERT_ENCRYPTION_KEY`. |
| 19 | **Autenticación API / RBAC / multi-tenant** | IMPLEMENTED | `ecf_api/permissions.py`, `middleware.py` (TenantMiddleware, Audit, Correlation-ID), JWT | — |
| 20 | **Webhooks + HMAC-SHA256** | IMPLEMENTED | `ecf_data/models.py:799` `sign_payload`, `ecf_api/webhooks.py` | `WEBHOOK_TIMEOUT=5`, async opt-in. |
| 21 | **Auditoría** | IMPLEMENTED | `ecf_api/audit.py`, `AuditLog` con índices compuestos | Sin datos sensibles. |
| 22 | **Alertas** | IMPLEMENTED | `ecf_api/alerts.py`, `views_alerts.py` | 8 tipos de alerta. |
| 23 | **Idempotencia de envíos** | PARTIAL | `ecf_api/idempotency.py` (dict en memoria, TTL 3600) | Debe migrar a Redis/DB en producción. |
| 24 | **Métricas / health** | PARTIAL | `ecf_api/health.py` (en memoria) | `DEPLOY` multi-worker pierde datos; promete migración a Redis. |
| 25 | **Reportes exportables** | IMPLEMENTED | `ecf_api/reports.py` (CSV/XLSX/PDF), `views_reports.py` | PDF limita detalle a 100 filas. |
| 26 | **Reenvío de documentos** | IMPLEMENTED | `ecf_api/reenvio.py` (re-firma y directo) | Solo rechazados / pendientes de verificar. |
| 27 | **Renovación de certificados** | PARTIAL | `ecf_api/views_renewal.py` | `activate_renewal` sin `select_for_update`: riesgo de carrera al rotar certificados bajo carga. |
| 28 | **Envios batch** | PARTIAL | `ecf_api/batch_tasks.py` (resumen en memoria) | Requiere persistencia distribuida. |

---

## Resumen por estado

| Estado | Cantidad |
|--------|----------|
| IMPLEMENTED | 20 |
| PARTIAL | 4 |
| MISSING | 4 |
| INCORRECT | 0 |
| NOT_APPLICABLE | 0 |
