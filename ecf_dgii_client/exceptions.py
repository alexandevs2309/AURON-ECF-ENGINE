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

class ECFRejectionError(DGIIClientError):
    """La DGII rechazó el e-CF enviado."""

class TrackIdQueryError(DGIIClientError):
    """Error al consultar TrackId o estado de e-CF."""

class RNCESubmitError(DGIIClientError):
    """Error al enviar Resumen de Factura de Consumo (RFCE)."""
