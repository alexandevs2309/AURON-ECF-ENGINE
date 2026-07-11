from datetime import datetime, timezone
from cryptography.hazmat.primitives.serialization.pkcs12 import load_key_and_certificates
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption
from cryptography.exceptions import InvalidKey
from .exceptions import InvalidCertificatePasswordError, ExpiredCertificateError


def load_p12(p12_bytes: bytes, password: str) -> tuple:
    """
    Carga un .p12 y devuelve (private_key_pem: bytes, cert_pem: bytes).
    Lanza InvalidCertificatePasswordError o ExpiredCertificateError según corresponda.
    """
    try:
        private_key, cert, _ = load_key_and_certificates(
            p12_bytes, password.encode()
        )
    except (ValueError, TypeError):
        raise InvalidCertificatePasswordError(
            "No se pudo abrir el certificado. Verifique la contraseña."
        )

    now = datetime.now(timezone.utc)
    if cert.not_valid_after_utc < now:
        raise ExpiredCertificateError(
            f"El certificado venció el {cert.not_valid_after_utc.date().isoformat()}."
        )

    key_pem = private_key.private_bytes(Encoding.PEM, format=_private_format(), encryption_algorithm=NoEncryption())
    cert_pem = cert.public_bytes(Encoding.PEM)
    return key_pem, cert_pem


def _private_format():
    from cryptography.hazmat.primitives.serialization import PrivateFormat
    return PrivateFormat.TraditionalOpenSSL
