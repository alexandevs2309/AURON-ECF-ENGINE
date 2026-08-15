class DGIIClientError(Exception):
    """Base para todos los errores del cliente DGII."""

class SeedFetchError(DGIIClientError):
    """No se pudo obtener la semilla de autenticación (red, timeout, error HTTP)."""

class SeedSignError(DGIIClientError):
    """La DGII rechazó la semilla firmada (firma inválida o certificado no reconocido)."""

class CertificateNotAuthorizedError(DGIIClientError):
    """El certificado no es aceptado por la DGII (requiere PSC autorizada)."""

class ECFSubmitError(DGIIClientError):
    """Error al enviar e-CF a la DGII (red, timeout, error HTTP)."""


class ECFSubmitTimeoutError(DGIIClientError):
    """Timeout al enviar a la DGII: resultado INCIERTO (pudo o no recibirse).

    NO es reintentable: reintentar automáticamente podría duplicar el e-CF
    ante la DGII. El documento debe marcarse como pendiente de verificación
    y resolverse consultando su estado por RNC+eNCF (query_trackids).
    """

class ECFRejectionError(DGIIClientError):
    """La DGII rechazó el e-CF enviado."""


class RecoverableError(ECFRejectionError):
    """Rechazo RECUPERABLE de la DGII (error de datos, ESCAFO 64 / EsRetry=1).

    La DGII rechazó el e-CF por errores en los datos que pueden corregirse
    (p. ej. montos, secuencia, RNC). El documento NO está perdido: debe
    marcarse como rechazado (RECHAZADO) y, tras corregir los datos, puede
    re-enviarse por el flujo de reenvío (REENVIAR → FIRMADO → enviar).

    NO se reintenta automáticamente: reenviar el MISMO XML solo volvería a
    fallar. El reintento requiere corrección de datos.
    """

    def __init__(self, message, status_code=None, dgii_code=None, es_retry=False):
        super().__init__(message)
        self.status_code = status_code
        self.dgii_code = dgii_code
        self.es_retry = es_retry

class TrackIdQueryError(DGIIClientError):
    """Error al consultar TrackId o estado de e-CF."""

class RNCESubmitError(DGIIClientError):
    """Error al enviar Resumen de Factura de Consumo (RFCE)."""


class TemporaryDGIIError(DGIIClientError):
    """Error temporal/transitorio de la DGII. Reintentable (timeout, 5xx, red)."""
    def __init__(self, message, retry_after=None, status_code=None):
        super().__init__(message)
        self.retry_after = retry_after
        self.status_code = status_code


class PermanentRejectionError(DGIIClientError):
    """Rechazo permanente de la DGII. NO reintentable (4xx con error de negocio)."""
    def __init__(self, message, status_code=None, dgii_code=None):
        super().__init__(message)
        self.status_code = status_code
        self.dgii_code = dgii_code


__all__ = [
    "DGIIClientError",
    "SeedFetchError",
    "SeedSignError",
    "CertificateNotAuthorizedError",
    "ECFSubmitError",
    "ECFSubmitTimeoutError",
    "ECFRejectionError",
    "RecoverableError",
    "TrackIdQueryError",
    "RNCESubmitError",
    "TemporaryDGIIError",
    "PermanentRejectionError",
]
