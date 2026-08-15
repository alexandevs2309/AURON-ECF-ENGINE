import hashlib
from datetime import datetime, timezone
from cryptography.hazmat.primitives.serialization.pkcs12 import load_key_and_certificates
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption
from cryptography.exceptions import InvalidKey
from .exceptions import InvalidCertificatePasswordError, ExpiredCertificateError


def load_p12(p12_bytes: bytes, password: str) -> tuple:
    """
    Carga un .p12 y devuelve (private_key_pem: bytes, cert_pem: bytes).
    Lanza InvalidCertificatePasswordError o ExpiredCertificateError según corresponda.

    Valida además:
    - La vigencia del certificado (not_valid_before ≤ ahora ≤ not_valid_after).
    - keyUsage: debe permitir firma digital (digitalSignature) si la extensión
      está presente (requisito para firmar e-CF).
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
    if cert.not_valid_before_utc > now:
        raise ExpiredCertificateError(
            f"El certificado aún no es válido (válido desde "
            f"{cert.not_valid_before_utc.date().isoformat()})."
        )
    if cert.not_valid_after_utc < now:
        raise ExpiredCertificateError(
            f"El certificado venció el {cert.not_valid_after_utc.date().isoformat()}."
        )

    _validate_key_usage(cert)

    key_pem = private_key.private_bytes(Encoding.PEM, format=_private_format(), encryption_algorithm=NoEncryption())
    cert_pem = cert.public_bytes(Encoding.PEM)
    return key_pem, cert_pem


def _validate_key_usage(cert) -> None:
    """Valida que keyUsage permita firma digital (si la extensión existe).

    La DGII exige certificados de firma (PSC autorizada por INDOTEL). Si el
    certificado declara keyUsage sin digitalSignature, no puede firmar e-CF.
    """
    from cryptography.x509 import ExtensionNotFound, KeyUsage

    try:
        ku = cert.extensions.get_extension_for_class(KeyUsage).value
    except ExtensionNotFound:
        return  # sin extensión keyUsage → no se restringe
    if not (ku.digital_signature or ku.non_repudiation):
        raise ExpiredCertificateError(
            "El certificado no permite firma digital (keyUsage sin "
            "digitalSignature/nonRepudiation)."
        )


def _private_format():
    from cryptography.hazmat.primitives.serialization import PrivateFormat
    return PrivateFormat.TraditionalOpenSSL


def _load_cert(p12_bytes: bytes, password: str):
    try:
        private_key, cert, _ = load_key_and_certificates(
            p12_bytes, password.encode()
        )
    except (ValueError, TypeError):
        raise InvalidCertificatePasswordError(
            "No se pudo abrir el certificado. Verifique la contraseña."
        )
    return private_key, cert


def get_thumbprint(p12_bytes: bytes, password: str) -> str:
    """SHA-1 thumbprint of the DER-encoded certificate as uppercase hex."""
    _, cert = _load_cert(p12_bytes, password)
    der = cert.public_bytes(Encoding.DER)
    return hashlib.sha1(der).hexdigest().upper()


def get_cert_info(p12_bytes: bytes, password: str) -> dict:
    """Return certificate metadata including thumbprint."""
    _, cert = _load_cert(p12_bytes, password)

    from cryptography.x509.oid import NameOID
    subject_cn = next((a.value for a in cert.subject if a.oid == NameOID.COMMON_NAME), None)
    issuer_cn = next((a.value for a in cert.issuer if a.oid == NameOID.COMMON_NAME), None)

    now = datetime.now(timezone.utc)
    return {
        "thumbprint": get_thumbprint(p12_bytes, password),
        "subject_cn": subject_cn,
        "issuer_cn": issuer_cn,
        "serial_number": format(cert.serial_number, "X"),
        "not_valid_before": cert.not_valid_before_utc.isoformat(),
        "not_valid_after": cert.not_valid_after_utc.isoformat(),
        "is_expired": cert.not_valid_after_utc < now,
    }


__all__ = ["load_p12", "get_thumbprint", "get_cert_info"]
