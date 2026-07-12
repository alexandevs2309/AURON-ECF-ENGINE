"""
tests/conftest.py — Test-specific fixtures.

PostgreSQL auto-detection is in the root conftest.py (loaded before Django init).
"""
import os

from cryptography.fernet import Fernet

if not os.environ.get("ECF_CERT_ENCRYPTION_KEY"):
    os.environ["ECF_CERT_ENCRYPTION_KEY"] = Fernet.generate_key().decode()
