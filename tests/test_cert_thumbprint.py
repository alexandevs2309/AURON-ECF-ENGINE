"""Tests for certificate thumbprint and info extraction."""
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import BestAvailableEncryption
from cryptography.x509.oid import NameOID
import datetime

from ecf_signing.certificate_loader import get_thumbprint, get_cert_info


def _make_test_p12():
    """Generate a test .p12 with self-signed cert."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    subject = issuer = x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, "Test User"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Test Org"),
    ])

    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(datetime.datetime.now(datetime.timezone.utc))
        .not_valid_after(datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=365))
        .sign(key, hashes.SHA256())
    )

    password = b"test123"
    p12_data = serialization.pkcs12.serialize_key_and_certificates(
        b"test", key, cert, None, BestAvailableEncryption(password)
    )
    return p12_data, password.decode()


class TestThumbprint:
    def test_returns_40_char_hex(self):
        p12, pw = _make_test_p12()
        tp = get_thumbprint(p12, pw)
        assert isinstance(tp, str)
        assert len(tp) == 40
        assert all(c in "0123456789ABCDEF" for c in tp)

    def test_deterministic(self):
        p12, pw = _make_test_p12()
        tp1 = get_thumbprint(p12, pw)
        tp2 = get_thumbprint(p12, pw)
        assert tp1 == tp2


class TestCertInfo:
    def test_returns_all_keys(self):
        p12, pw = _make_test_p12()
        info = get_cert_info(p12, pw)
        expected = {"thumbprint", "subject_cn", "issuer_cn", "serial_number",
                    "not_valid_before", "not_valid_after", "is_expired"}
        assert set(info.keys()) == expected

    def test_not_expired(self):
        p12, pw = _make_test_p12()
        info = get_cert_info(p12, pw)
        assert info["is_expired"] is False
        assert info["subject_cn"] == "Test User"
        assert info["issuer_cn"] == "Test User"

    def test_thumbprint_matches(self):
        p12, pw = _make_test_p12()
        tp = get_thumbprint(p12, pw)
        info = get_cert_info(p12, pw)
        assert tp == info["thumbprint"]
