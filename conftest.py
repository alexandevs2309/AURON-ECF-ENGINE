"""
Root conftest.py — Detects PostgreSQL before Django initializes.

This file is loaded by pytest BEFORE tests/conftest.py and before
Django settings are read. By setting env vars here, settings.py
picks up PostgreSQL when available.
"""
import os
import subprocess
import time

from cryptography.fernet import Fernet

# Generate test encryption key if not set (before Django init)
if not os.environ.get("ECF_CERT_ENCRYPTION_KEY"):
    os.environ["ECF_CERT_ENCRYPTION_KEY"] = Fernet.generate_key().decode()


def _pg_is_available(port: str = "5432") -> bool:
    try:
        import psycopg2
        conn = psycopg2.connect(
            dbname="postgres",
            user=os.environ.get("DB_USER", "auron"),
            password=os.environ.get("DB_PASSWORD", "auron_dev_2026"),
            host=os.environ.get("DB_HOST", "localhost"),
            port=os.environ.get("DB_PORT", port),
        )
        conn.close()
        return True
    except Exception:
        return False


# Only auto-detect if not explicitly told to use SQLite
if os.environ.get("DB_ENGINE") != "django.db.backends.sqlite3":
    # Try standard port first, then 5434 (docker-compose alternative)
    pg_port = None
    for candidate in ("5432", "5434"):
        if _pg_is_available(candidate):
            pg_port = candidate
            break

    if pg_port is None:
        compose_path = os.path.join(os.path.dirname(__file__), "docker-compose.yml")
        if os.path.exists(compose_path):
            subprocess.run(
                ["docker", "compose", "up", "-d"],
                cwd=os.path.dirname(compose_path),
                capture_output=True,
            )
            for _ in range(30):
                time.sleep(1)
                for candidate in ("5432", "5434"):
                    if _pg_is_available(candidate):
                        pg_port = candidate
                        break
                if pg_port:
                    break

    if pg_port:
        os.environ.setdefault("DB_ENGINE", "django.db.backends.postgresql")
        os.environ.setdefault("DB_NAME", "auron_ecf_test")
        os.environ.setdefault("DB_USER", "auron")
        os.environ.setdefault("DB_PASSWORD", "auron_dev_2026")
        os.environ.setdefault("DB_HOST", "localhost")
        os.environ.setdefault("DB_PORT", pg_port)
