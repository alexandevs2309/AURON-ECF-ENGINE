"""
Idempotency guard for DGII document submission.

Prevents duplicate submissions when the same document is sent multiple times
(network timeout, retry, etc.). Uses an in-memory cache (dict) keyed by
(document_id, tenant_id) with TTL expiration.

In production, this should be backed by Redis/DB. The in-memory version
is sufficient for single-server deployments and prevents the most common
duplicate submission scenarios.
"""
import logging
import time
import threading

logger = logging.getLogger(__name__)

# In-memory idempotency cache
# Key: (document_id, tenant_id)
# Value: {"track_id": ..., "timestamp": ..., "status": ...}
_idempotency_cache: dict[tuple, dict] = {}
_cache_lock = threading.Lock()

# Default TTL: 1 hour
DEFAULT_TTL = 3600


def check_idempotency(document_id: int, tenant_id: int) -> dict | None:
    """Check if a document was already submitted recently.

    Returns the cached result dict if found and not expired, None otherwise.
    """
    key = (document_id, tenant_id)
    with _cache_lock:
        entry = _idempotency_cache.get(key)
        if entry is None:
            return None
        if time.time() - entry["timestamp"] > DEFAULT_TTL:
            del _idempotency_cache[key]
            return None
        return entry


def mark_submitted(document_id: int, tenant_id: int, track_id: str, status: str = "enviado"):
    """Record that a document was successfully submitted."""
    key = (document_id, tenant_id)
    with _cache_lock:
        _idempotency_cache[key] = {
            "track_id": track_id,
            "status": status,
            "timestamp": time.time(),
        }
    logger.info(
        "Idempotency: marked document %d (tenant %d) as submitted, track_id=%s",
        document_id, tenant_id, track_id,
    )


def clear_idempotency(document_id: int, tenant_id: int):
    """Clear idempotency entry for a document (e.g., after rejection or re-send)."""
    key = (document_id, tenant_id)
    with _cache_lock:
        _idempotency_cache.pop(key, None)


def clear_all():
    """Clear the entire idempotency cache. Use in tests to avoid cross-test contamination."""
    with _cache_lock:
        _idempotency_cache.clear()


def clear_expired():
    """Remove expired entries from the cache."""
    now = time.time()
    with _cache_lock:
        expired = [k for k, v in _idempotency_cache.items() if now - v["timestamp"] > DEFAULT_TTL]
        for k in expired:
            del _idempotency_cache[k]
    if expired:
        logger.info("Idempotency: cleared %d expired entries", len(expired))
