"""
Tests de ecf_signing.

Casos de error: generan certificados en memoria, no requieren fixtures externos.
Test exitoso: requiere tests/fixtures/sample_unsigned_ecf31.xml,
              tests/fixtures/test_certificate.p12 y TEST_CERT_PASSWORD=pass123.
"""
import os
import pytest
from datetime import datetime, timezone, timedelta
from cryptography import x509
from cryptography.x509.oid import NameOID
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization.pkcs12 import serialize_key_and_certificates
from lxml import etree

from ecf_signing import sign_ecf
from ecf_signing.exceptions import (
    InvalidCertificatePasswordError,
    ExpiredCertificateError,
    InvalidXMLError,
)

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")
SAMPLE_XML = os.path.join(FIXTURES, "sample_unsigned_ecf31.xml")
TEST_P12 = os.path.join(FIXTURES, "test_certificate.p12")
NS_DSIG = "http://www.w3.org/2000/09/xmldsig#"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _make_cert(key, valid_from, valid_to):
    subject = issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Test ECF")])
    return (
        x509.CertificateBuilder()
        .subject_name(subject).issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(valid_from).not_valid_after(valid_to)
        .sign(key, hashes.SHA256())
    )


def _make_p12(key, cert, password: str) -> bytes:
    return serialize_key_and_certificates(
        name=b"test", key=key, cert=cert, cas=None,
        encryption_algorithm=serialization.BestAvailableEncryption(password.encode()),
    )


def _valid_p12(password="correct") -> bytes:
    key = _make_key()
    now = datetime.now(timezone.utc)
    return _make_p12(key, _make_cert(key, now - timedelta(days=1), now + timedelta(days=365)), password)


def _expired_p12(password="correct") -> bytes:
    key = _make_key()
    past = datetime.now(timezone.utc) - timedelta(days=400)
    return _make_p12(key, _make_cert(key, past, past + timedelta(days=1)), password)


MINIMAL_XML = b"<ECF><Encabezado/></ECF>"


# ---------------------------------------------------------------------------
# Error cases (no external fixtures needed)
# ---------------------------------------------------------------------------

def test_wrong_password_raises():
    with pytest.raises(InvalidCertificatePasswordError):
        sign_ecf(MINIMAL_XML, _valid_p12(password="correct"), password="wrong")


def test_expired_certificate_raises():
    with pytest.raises(ExpiredCertificateError):
        sign_ecf(MINIMAL_XML, _expired_p12(password="correct"), password="correct")


def test_invalid_xml_raises():
    with pytest.raises(InvalidXMLError):
        sign_ecf(b"esto no es xml <<<", _valid_p12(), password="correct")


# ---------------------------------------------------------------------------
# Success case (requires external fixtures)
# ---------------------------------------------------------------------------

_missing = not (os.path.exists(SAMPLE_XML) and os.path.exists(TEST_P12))
_no_pass = "TEST_CERT_PASSWORD" not in os.environ


@pytest.mark.skipif(_missing or _no_pass, reason=(
    "Requiere tests/fixtures/sample_unsigned_ecf31.xml, "
    "tests/fixtures/test_certificate.p12 y TEST_CERT_PASSWORD. Ver NOTES.md."
))
def test_sign_ecf_produces_valid_structure():
    xml_bytes = open(SAMPLE_XML, "rb").read()
    p12_bytes = open(TEST_P12, "rb").read()
    password = os.environ["TEST_CERT_PASSWORD"]

    signed = sign_ecf(xml_bytes, p12_bytes, password)

    assert signed
    root = etree.fromstring(signed)

    # <Signature> presente como último hijo del root
    sig = root.find(f"{{{NS_DSIG}}}Signature")
    assert sig is not None, "<Signature> no encontrado en el XML firmado"
    assert root[-1].tag == f"{{{NS_DSIG}}}Signature", "<Signature> debe ser el último elemento"

    # Estructura interna obligatoria
    assert sig.find(f"{{{NS_DSIG}}}SignedInfo") is not None
    assert sig.find(f"{{{NS_DSIG}}}SignatureValue") is not None
    assert sig.find(f".//{{{NS_DSIG}}}X509Certificate") is not None

    # DigestValue y SignatureValue no vacíos
    dv = sig.find(f".//{{{NS_DSIG}}}DigestValue")
    sv = sig.find(f"{{{NS_DSIG}}}SignatureValue")
    assert dv is not None and dv.text and len(dv.text) > 10
    assert sv.text and len(sv.text) > 10

    # FechaHoraFirma presente
    assert root.find("FechaHoraFirma") is not None
