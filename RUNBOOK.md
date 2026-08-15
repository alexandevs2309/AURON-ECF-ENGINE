# RUNBOOK — Puesta en producción del motor e-CF

Checklist de validación **obligatoria** antes de emitir el primer e-CF real
en producción. El código está listo (suite 342 verde, digest verificado),
pero la DGII exige certificados y autorizaciones que solo se prueban en sus
ambientes.

Estado del código (2026-08-09):
- [x] Suite de tests: 342 passed, 3 skipped, 1 xfailed.
- [x] Digest de firma validado contra el verificador oficial (repo Node DGII).
- [x] XSD 31/32/33/34 + ANECF verificados contra la web oficial (`check_dgii_schema.py` → exit 0).
- [x] Municipio/Provincia con códigos DMS, `tipo_pago` 1-3, `TablaFormasPago` 1-8.
- [x] Manejo de rechazo DGII, timeouts (PENDIENTE_VERIFICAR) y anti-duplicado por estado en DB.

---

## Fase 0 — Requisitos administrativos DGII (fuera del código)

1. [ ] **Certificado digital de una PSC autorizada por INDOTEL**
       (ej. PEDECES). El autofirmado de test es rechazado en `validarsemilla`.
       Debe contener el RNC del contribuyente y ser vigente.
2. [ ] **Contribuyente habilitado para emitir e-CF** ante la DGII
       (registro de emisor de comprobantes electrónicos).
3. [ ] **Secuencias/e-NCF autorizadas por tipo** (31/32/33/34) para el RNC.
       El motor solo emite los rangos que la DGII autorizó; sin rango activo,
       `_reservar_encf` devuelve 400.
4. [ ] **Datos del emisor correctos** en el tenant:
       - `rnc` (RNC/cédula del negocio),
       - `municipio`/`provincia` como **códigos DMS de 6 dígitos** (ej. `010101`).
         El XSD los exige así; texto libre falla el build.

---

## Fase 1 — TESTECF (ambiente 1)

Objetivo: probar el flujo completo contra el servicio real de prueba de la DGII.

1. [ ] Cargar el certificado PSC-INDOTEL en el motor (activo).
2. [ ] Crear tenant con `ambiente=1`, `rnc` real, municipio/provincia DMS.
3. [ ] Crear `SecuenciaNCF` de prueba para el tenant (rangos 31/32/33/34).
4. [ ] Enviar un e-CF 32 con tarjeta (`TablaFormasPago`) → esperado: `trackId`.
5. [ ] `consultar-estado` → **`Aceptado`** (prueba de fuego del digest/firma).
6. [ ] Anularlo vía NC tipo 34 → la NC debe quedar `Aceptado` y el original `Anulado`.
7. [ ] Probar rechazo con datos inválidos → respuesta 400 estructurada y webhook `rechazado`.
8. [ ] Probar contingencia: `contingencia-entrada` → build marca `IndicadorEnvioDiferido=1` → enviar → `contingencia-salida`.
9. [ ] Anular un rango de e-NCF **no usados** vía `POST /api/anulaciones/` → respuesta DGII con código 0.
10. [ ] Verificar ARECF: recibir un e-CF y enviar acuse de recibo.

---

## Fase 2 — CERTECF (ambiente 2)

1. [ ] Crear tenant de certificación con `ambiente=2` y el mismo certificado real.
2. [ ] Repetir los puntos 4-10 de la Fase 1.
3. [ ] Confirmar que las **secuencias de certificación** (las que emite la DGII
       para certecf) son las cargadas en el motor.

---

## Fase 3 — PRODUCCIÓN (ambiente 3)

1. [ ] Tenant con `ambiente=3`, RNC real y secuencias reales autorizadas.
2. [ ] Certificado activo y vigente.
3. [ ] Probar el flujo webhook hacia el consumidor (D'Yiya): `enviado`,
       `aceptado`, `rechazado`, `pendiente_verificacion`, `anulado`.
4. [ ] Verificar que la Representación Impresa (RI) se imprime local y offline.
5. [ ] Simular corte de internet: el POS sigue operando (contingencia local) y
       el envío a DGII se completa al recuperar conexión.
6. [ ] Backup nocturno (S3 opcional) configurado.

---

## Verificaciones recurrentes (cada deploy)

```bash
# 1. Los XSD oficiales no cambiaron (exige internet)
python scripts/check_dgii_schema.py        # exit 0 = sin cambios

# 2. Suite de tests
DJANGO_SECRET_KEY=<secret> DB_ENGINE=django.db.backends.sqlite3 \
  .venv/bin/python -m pytest -q

# 3. Digest de firma contra el verificador oficial
bash tests/validate_digest_node.sh
```

---

## Notas operativas

- **Reporte fiscal 606 (compras)**: el emisor electrónico debe remitir el
  Formato 606 a la DGII dentro de los primeros 15 días del mes siguiente
  (Norma General 07-2018). El motor lo genera en TXT con el layout oficial:
  ```bash
  python manage.py generar_reporte_606 --rnc 130123456 --periodo 202601 --salida 606_202601.txt
  # o vía API (autenticado): GET /api/reportes/fiscales/606/?periodo=202601
  ```
  El archivo debe validarse con el **pre-validador DGII** antes de remitirlo
  por la Oficina Virtual. Campos que el motor no conoce (TIPO_BIENES_SERVICIOS,
  FECHA_PAGO, ITBIS_RETENIDO, retenciones) se emiten en blanco/cero y deben
  completarse en la planilla antes de validar. Los e-CF autogenerados 43
  (gastos menores) y 47 (pagos al exterior) no se incluyen (no tienen RNC del
  proveedor en el motor).
- **Anti-duplicado**: el guard real es el estado en DB (`enviar` usa
  `select_for_update`). El cache de idempotencia es en memoria (TTL 1 h);
  si el motor reinicia justo tras un timeout, el documento queda
  `PENDIENTE_VERIFICAR` y debe resolverse con `consultar-estado`, nunca
  reenviando a ciegas.
- **Timeout DGII**: NO reintentar automáticamente. Consultar estado por
  RNC+eNCF (query_trackids) antes de decidir.
- **TipoPago**: el XSD solo admite 1-3 (Contado/Crédito/Gratuito). Tarjetas
  y cheques van en `TablaFormasPago` (`formas_pago`, FormaPago 1-8, máx 7).
- **Municipio/Provincia**: siempre códigos DMS de 6 dígitos.
- **Ambientes**: `1`=TESTECF, `2`=CERTECF, `3`=PRODUCCIÓN.
