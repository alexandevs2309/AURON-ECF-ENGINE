"""
Rate limiter for DGII API calls.

DGII enforces rate limits on their API. This module provides a semaphore-based
limiter that:
- Limits concurrent DGII calls to prevent overwhelming the DGII API
- Uses a threading.Semaphore for thread-safety
- Provides a context manager for clean usage
"""
import logging
import threading

logger = logging.getLogger(__name__)

# Max concurrent DGII API calls
MAX_CONCURRENT = 5

_dgii_semaphore = threading.Semaphore(MAX_CONCURRENT)


class DGIIRateLimitError(Exception):
    """Raised when DGII rate limit is reached (too many concurrent requests)."""
    pass


class dgii_rate_limit:
    """Context manager that acquires a DGII API call slot.

    Usage:
        with dgii_rate_limit():
            result = submit_ecf(signed_xml, token)

    If all slots are occupied, blocks until one is available.
    """
    def __enter__(self):
        acquired = _dgii_semaphore.acquire(blocking=False)
        if not acquired:
            logger.warning("DGII rate limit: all %d slots occupied, waiting", MAX_CONCURRENT)
            _dgii_semaphore.acquire(blocking=True)
        return self

    def __exit__(self, *args):
        _dgii_semaphore.release()


__all__ = ["DGIIRateLimitError", "dgii_rate_limit"]
