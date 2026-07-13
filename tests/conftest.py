"""
tests/conftest.py — Test-specific fixtures.

PostgreSQL auto-detection is in the root conftest.py (loaded before Django init).
"""
import os

from cryptography.fernet import Fernet

if not os.environ.get("ECF_CERT_ENCRYPTION_KEY"):
    os.environ["ECF_CERT_ENCRYPTION_KEY"] = Fernet.generate_key().decode()


def create_user_with_profile(username="u", password="p", rol="admin", tenant=None):
    """Create a user with a UserProfile for testing.

    Args:
        username: Django username
        password: Django password
        rol: One of 'admin', 'operador_fiscal', 'consulta'
        tenant: Tenant instance. If None, a new tenant is created.

    Returns:
        (user, profile) tuple.
    """
    from django.contrib.auth.models import User
    from ecf_data.models import UserProfile, Tenant as TenantModel

    user = User.objects.create_user(username=username, password=password)

    if tenant is None:
        tenant = TenantModel.objects.create(
            rnc=f"101{username[-5:]:0<5}",
            razon_social=f"Test {username}",
        )

    profile = UserProfile.objects.create(user=user, tenant=tenant, rol=rol)
    return user, profile


def create_test_tenant(rnc="101234567", razon_social="Test Tenant"):
    from ecf_data.models import Tenant
    return Tenant.objects.create(rnc=rnc, razon_social=razon_social)
