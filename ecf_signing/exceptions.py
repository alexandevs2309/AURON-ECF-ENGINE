class ECFSigningError(Exception):
    """Base para todos los errores del módulo de firma."""

class InvalidCertificatePasswordError(ECFSigningError):
    """La contraseña del .p12 es incorrecta."""

class ExpiredCertificateError(ECFSigningError):
    """El certificado X.509 está vencido."""

class InvalidXMLError(ECFSigningError):
    """El XML de entrada no es parseable o está malformado."""


__all__ = [
    "ECFSigningError",
    "InvalidCertificatePasswordError",
    "ExpiredCertificateError",
    "InvalidXMLError",
]
