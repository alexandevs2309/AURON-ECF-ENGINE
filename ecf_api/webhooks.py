"""
Dispatch de webhooks para notificaciones de cambio de estado.

Cuando un documento cambia de estado (enviado, aceptado, rechazado),
se envía un POST a cada URL suscrita que coincida con el evento.
El payload se firma con HMAC-SHA256 si el webhook tiene un secret.
"""
import json
import logging
from typing import Any

import httpx
from django.db.models import Q

from ecf_data.models import DocumentoECF, WebhookSubscription

logger = logging.getLogger(__name__)

WEBHOOK_TIMEOUT = 5  # seconds


def _build_payload(doc: DocumentoECF, event: str) -> dict[str, Any]:
    """Construye el payload JSON para notificar el cambio de estado."""
    return {
        "event": event,
        "documento": {
            "id": doc.pk,
            "encf": doc.encf,
            "tipo_documento": doc.tipo_documento,
            "estado": doc.estado,
            "track_id": doc.track_id,
            "rnc_emisor": doc.tenant.rnc,
            "fecha_emision": doc.fecha_emision.isoformat() if doc.fecha_emision else None,
        },
        "dgii_response": doc.dgii_response,
    }


def dispatch_webhooks(doc: DocumentoECF, event: str) -> list[dict]:
    """Despacha webhooks para un evento de documento.

    Retorna una lista de resultados: {"url": ..., "status": ..., "error": ...}
    """
    subscriptions = WebhookSubscription.objects.filter(
        tenant=doc.tenant,
        activo=True,
    )
    # Filter by event match: JSONField events list must contain the event
    matching = []
    for sub in subscriptions:
        if sub.matches_event(event):
            matching.append(sub)

    if not matching:
        return []

    payload = _build_payload(doc, event)
    payload_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    results = []
    for sub in matching:
        result = {"url": sub.url, "status": None, "error": None}
        try:
            headers = {"Content-Type": "application/json"}
            if sub.secret:
                headers["X-Webhook-Signature"] = sub.sign_payload(payload_bytes)

            with httpx.Client(timeout=WEBHOOK_TIMEOUT) as client:
                resp = client.post(sub.url, content=payload_bytes, headers=headers)
                result["status"] = resp.status_code
                if resp.status_code >= 400:
                    result["error"] = f"HTTP {resp.status_code}"
        except httpx.TimeoutException:
            result["error"] = "timeout"
            logger.warning("Webhook timeout para %s (doc=%s)", sub.url, doc.encf)
        except Exception as e:
            result["error"] = str(e)
            logger.warning("Webhook error para %s (doc=%s): %s", sub.url, doc.encf, e)

        results.append(result)

    return results
