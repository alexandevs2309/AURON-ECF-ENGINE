# Máquina de Estados — DocumentoECF

## Estados

| Estado | Valor | Descripción |
|--------|-------|-------------|
| `BORRADOR` | `borrador` | Documento creado, XML construido sin firmar |
| `FIRMADO` | `firmado` | XML firmado digitalmente, listo para enviar |
| `ENVIADO` | `enviado` | Enviado a la DGII, esperando respuesta |
| `ACEPTADO` | `aceptado` | Aceptado por la DGII |
| `RECHAZADO` | `rechazado` | Rechazado por la DGII |
| `OBSERVADO` | `observado` | En observación por la DGII |
| `EN_CONTINGENCIA` | `en_contingencia` | Documento en modo contingencia (sin conexión DGII) |
| `ANULADO` | `anulado` | Anulado por el contribuyente (irreversible) |

## Diagrama de Transiciones

```
                              ┌──────────────┐
                              │   BORRADOR   │
                              └──────┬───────┘
                                     │
                    ┌────────────────┼────────────────┐
                    │                │                │
               firmar               │          contingencia
                    │                │                │
                    ▼                │                ▼
            ┌──────────────┐        │       ┌──────────────────┐
            │   FIRMADO    │        │       │ EN_CONTINGENCIA  │
            └──────┬───────┘        │       └────────┬─────────┘
                   │                │                │
                   │ enviar         │                │ enviar
                   ▼                │                ▼
           ┌────────────────────────┴────────────────────────┐
           │                   ENVIADO                        │
           └──┬────────────────┬─────────────────┬───────────┘
              │                │                 │
         aceptar           observar          rechazar
              │                │                 │
              ▼                ▼                 ▼
        ┌──────────┐   ┌──────────┐      ┌──────────────┐
        │ ACEPTADO │   │OBSERVADO │      │  RECHAZADO   │
        └────┬─────┘   └──────────┘      └──────┬───────┘
             │                                   │
         anular                          ┌──────┴───────┘
             │                     reenviar       reenviar-
             ▼                    (re-firma)      directo
        ┌──────────┐                  │               │
        │ ANULADO  │                  ▼               │
        └──────────┘           ┌──────────┐           │
                               │  FIRMADO │◄──────────┘
                               └──────────┘
```

## Transiciones Válidas

### Flujo Normal

```
BORRADOR → FIRMADO → ENVIADO → ACEPTADO
```

1. **BORRADOR → FIRMADO** (`marcar_firmado`)
   - Acción: firmar el documento
   - Requisitos: `xml_unsigned` debe existir
   - Asigna: `xml_signed`, `certificado`, `firmado_en`
   - API: `POST /api/documentos/{id}/firmar/`

2. **FIRMADO → ENVIADO** (`marcar_enviado`)
   - Acción: enviar a la DGII
   - Requisitos: `xml_signed` debe existir, token DGII válido
   - Asigna: `track_id`, `dgii_response`, `enviado_en`
   - API: `POST /api/documentos/{id}/enviar/`

3. **ENVIADO → ACEPTADO** (`marcar_aceptado`)
   - Acción: DGII aceptó el documento
   - Asigna: `aceptado_en`, `dgii_response`
   - API: `POST /api/documentos/{id}/aceptar/` o `POST /api/documentos/{id}/consultar-estado/`

### Flujo de Contingencia

```
BORRADOR → EN_CONTINGENCIA → ENVIADO → ACEPTADO
```

4. **BORRADOR → EN_CONTINGENCIA** (`marcar_contingencia`)
   - Acción: poner en modo contingencia (DGII no disponible)
   - API: `POST /api/documentos/{id}/contingencia/`

5. **EN_CONTINGENCIA → ENVIADO** (`marcar_enviado`)
   - Misma transición que FIRMADO → ENVIADO

### Respuestas Negativas

6. **ENVIADO → RECHAZADO** (`marcar_rechazado`)
   - Acción: DGII rechazó el documento
   - Asigna: `rechazado_en`, `dgii_response`
   - API: `POST /api/documentos/{id}/rechazar/` o `POST /api/documentos/{id}/consultar-estado/`

7. **ENVIADO → OBSERVADO** (`marcar_observado`)
   - Acción: DGII puso el documento en observación
   - Asigna: `observado_en`, `dgii_response`
   - API: `POST /api/documentos/{id}/observar/` o `POST /api/documentos/{id}/consultar-estado/`

### Reenvío

8. **RECHAZADO → FIRMADO** (`marcar_para_reenvio`)
   - Acción: preparar para reenvío con re-firma
   - Limpia: `track_id`, `dgii_response`, `rechazado_en`, `enviado_en`
   - Siguiente paso: volver a firmar y enviar
   - API: `POST /api/documentos/{id}/reenviar/`

9. **RECHAZADO → ENVIADO** (reenvío directo)
   - Acción: reenviar a DGII sin re-firmar
   - Requisitos: `xml_signed` válido, token DGII
   - API: `POST /api/documentos/{id}/reenviar-directo/`

### Anulación

10. **ACEPTADO → ANULADO** (`marcar_anulado`)
    - Acción: anular un e-CF ya aceptado (irreversible)
    - Requisitos: `motivo` obligatorio
    - Asigna: `anulado_en`, `dgii_response` con motivo
    - API: `POST /api/documentos/{id}/anular/`
    - Nota: Envía solicitud de anulación a DGII

## Transiciones Inválidas

Cualquier transición no listada arriba lanza `ValueError`. Ejemplos:

- No se puede firmar un documento que no está en BORRADOR
- No se puede enviar un documento que no está en FIRMADO, EN_CONTINGENCIA o RECHAZADO
- No se puede anular un documento que no está en ACEPTADO
- No se puede poner en contingencia un documento que no está en BORRADOR

## Consulta de Estado a DGII

El endpoint `POST /api/documentos/{id}/consultar-estado/` ejecuta:

1. Consulta a DGII via `query_result_by_trackid(track_id, token)`
2. Interpreta la respuesta:
   - Si `"aceptado"` en estado → `marcar_aceptado()`
   - Si `"rechazado"` en estado → `marcar_rechazado()`
   - Si `"observado"` en estado → `marcar_observado()`
   - Si no reconoce → solo actualiza `dgii_response`
3. Despacha webhooks según el cambio de estado

## Webhooks

Cuando un documento cambia de estado, se envía POST a las URLs suscritas:

| Evento | Descripción |
|--------|-------------|
| `enviado` | Documento enviado a DGII |
| `aceptado` | Documento aceptado |
| `rechazado` | Documento rechazado |
| `observado` | Documento en observación |
| `anulado` | Documento anulado |
| `reenviado` | Documento reenviado |
| `consultar_estado` | Consulta de estado (sin cambio) |

Payload firmado con HMAC-SHA256 si el webhook tiene `secret` configurado.

## Códigos de Error de Transición

| Error | Causa |
|-------|-------|
| `"No se puede firmar: estado actual es 'X'"` | Documento no está en BORRADOR |
| `"No se puede enviar: estado actual es 'X'"` | Documento no está en FIRMADO, EN_CONTINGENCIA o RECHAZADO |
| `"No se puede aceptar: estado actual es 'X'"` | Documento no está en ENVIADO |
| `"No se puede rechazar: estado actual es 'X'"` | Documento no está en ENVIADO |
| `"No se puede marcar como observado: estado actual es 'X'"` | Documento no está en ENVIADO |
| `"No se puede anular: estado actual es 'X'"` | Documento no está en ACEPTADO |
| `"El motivo de anulación es obligatorio."` | Se intenta anular sin motivo |
| `"No se puede poner en contingencia: estado actual es 'X'"` | Documento no está en BORRADOR |
| `"No se puede preparar para reenvío: estado actual es 'X'"` | Documento no está en RECHAZADO |
