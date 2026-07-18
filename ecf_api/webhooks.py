"""
Dispatch de webhooks para notificaciones de cambio de estado.

Cuando un documento cambia de estado (enviado, aceptado, rechazado),
se envía un POST a cada URL suscrita que coincida con el evento.
El payload se firma con HMAC-SHA256 si el webhook tiene un secret.
"""
import json
import logging
import os
import threading
from typing import Any

import httpx
from django.db.models import Q

from ecf_data.models import DocumentoECF, WebhookSubscription

logger = logging.getLogger(__name__)

WEBHOOK_TIMEOUT = 5  # seconds

# Async mode controlled by environment variable (disabled by default for tests)
WEBHOOK_ASYNC = os.environ.get("WEBHOOK_ASYNC", "0") == "1"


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


def _dispatch_single_webhook(sub: WebhookSubscription, payload_bytes: bytes, doc_encf: str) -> dict:
    """Dispatch a single webhook (meant to run in background thread)."""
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
        logger.warning("Webhook timeout para %s (doc=%s)", sub.url, doc_encf)
    except Exception as e:
        result["error"] = str(e)
        logger.warning("Webhook error para %s (doc=%s): %s", sub.url, doc_encf, e)
    return result


def _dispatch_webhooks_sync(doc: DocumentoECF, event: str) -> list[dict]:
    """Synchronous webhook dispatch (for tests and non-async mode)."""
    subscriptions = WebhookSubscription.objects.filter(
        tenant=doc.tenant,
        activo=True,
    )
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
        result = _dispatch_single_webhook(sub, payload_bytes, doc.encf)
        results.append(result)

    return results


def dispatch_webhooks(doc: DocumentoECF, event: str) -> list[dict]:
    """Despacha webhooks para un evento de documento.

    Retorna una lista de resultados: {"url": ..., "status": ..., "error": ...}

    Modo:
    - Si WEBHOOK_ASYNC=1: fire-and-forget en hilos de fondo (producción)
    - Si WEBHOOK_ASYNC=0 (default): síncrono (tests, desarrollo)
    """
    if WEBHOOK_ASYNC:
        return _dispatch_webhooks_async(doc, event)
    return _dispatch_webhooks_sync(doc, event)


def _dispatch_webhooks_async(doc: DocumentoECF, event: str) -> list[dict]:
    """Async fire-and-forget dispatch - returns empty list immediately."""
    subscriptions = WebhookSubscription.objects.filter(
        tenant=doc.tenant,
        activo=True,
    )
    matching = []
    for sub in subscriptions:
        if sub.matches_event(event):
            matching.append(sub)

    if not matching:
        return []

    payload = _build_payload(doc, event)
    payload_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    for sub in matching:
        t = threading.Thread(
            target=_dispatch_single_webhook,
            args=(sub, payload_bytes, doc.encf),
            daemon=True,
        )
        t.start()

    return []