class ECFBuilderError(Exception):
    """Base para todos los errores del módulo de construcción."""

class ECFValidationError(ECFBuilderError):
    """El documento construido no pasa la validación XSD de la DGII."""

class ECFMissingFieldError(ECFBuilderError):
    """Falta un campo obligatorio según el tipo de e-CF."""


__all__ = ["ECFBuilderError", "ECFValidationError", "ECFMissingFieldError"]
