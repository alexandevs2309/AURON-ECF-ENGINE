"""
Retry with exponential backoff for DGII HTTP calls.

Strategy:
- Max 3 retries for safe-to-repeat temporary errors (connection, 5xx, 429, GET queries)
- Exponential backoff: 1s, 2s, 4s with ±20% jitter
- Respect Retry-After header from DGII (429/503 responses)
- NO retry for permanent errors (4xx business logic, cert errors)
- NO retry on TIMEOUT of submit/anular (resultado incierto — evita duplicados;
  el documento queda pendiente de verificación)
- NO retry for authentication failures (seed rejected, cert not authorized)
"""
import logging
import random
import time
from functools import wraps

logger = logging.getLogger(__name__)

MAX_RETRIES = 3
BASE_DELAY = 1.0
MAX_DELAY = 10.0
JITTER = 0.2


def is_retryable(exception):
    """Determine if an exception is retryable.

    Regla crítica anti-duplicados: un TIMEOUT al ENVIAR un e-CF nunca es
    reintentable (la DGII pudo haber recibido el documento). Solo se
    reintentan errores donde es seguro repetir:
    - Errores de conexión (ConnectError): el request nunca llegó a la DGII.
    - 5xx / 429 (TemporaryDGIIError): la DGII respondió con error temporal.
    - GETs de consulta (idempotentes).
    """
    from .exceptions import (
        DGIIClientError, SeedSignError, CertificateNotAuthorizedError,
        ECFRejectionError, PermanentRejectionError, ECFSubmitTimeoutError,
        RecoverableError,
    )
    from httpx import TimeoutException, ConnectError, ConnectTimeout, ReadTimeout, WriteTimeout

    if isinstance(exception, (TimeoutException, ConnectError, ConnectTimeout, ReadTimeout, WriteTimeout)):
        return True
    if isinstance(exception, ECFSubmitTimeoutError):
        return False  # resultado incierto — reintentar podría duplicar
    if isinstance(exception, RecoverableError):
        return False  # error de datos corregible — reintentar el mismo XML no sirve
    if isinstance(exception, PermanentRejectionError):
        return False
    if isinstance(exception, ECFRejectionError):
        return False
    if isinstance(exception, SeedSignError):
        return False
    if isinstance(exception, CertificateNotAuthorizedError):
        return False
    if isinstance(exception, DGIIClientError):
        return True  # default: retryable for DGII client errors
    return False


def get_retry_after(exception):
    """Extract Retry-After from exception if available."""
    if hasattr(exception, 'retry_after') and exception.retry_after:
        try:
            return min(float(exception.retry_after), MAX_DELAY)
        except (ValueError, TypeError):
            pass
    return None


def retry_dgii(max_retries=MAX_RETRIES, base_delay=BASE_DELAY, max_delay=MAX_DELAY):
    """Decorator for synchronous DGII client functions with retry + backoff."""
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            last_exception = None
            for attempt in range(max_retries + 1):
                try:
                    return func(*args, **kwargs)
                except Exception as exc:
                    last_exception = exc
                    if not is_retryable(exc) or attempt == max_retries:
                        raise

                    delay = get_retry_after(exc) or min(
                        base_delay * (2 ** attempt) * (1 + random.uniform(-JITTER, JITTER)),
                        max_delay
                    )

                    logger.warning(
                        "DGII call %s failed (attempt %d/%d): %s. Retrying in %.1fs",
                        func.__qualname__, attempt + 1, max_retries, exc, delay,
                        extra={"dgii_function": func.__qualname__, "attempt": attempt + 1},
                    )
                    time.sleep(delay)

            raise last_exception  # should never reach here
        return wrapper
    return decorator


__all__ = ["retry_dgii", "is_retryable"]
