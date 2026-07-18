"""
Django settings for auron_ecf project.
"""
import os
from datetime import timedelta
from pathlib import Path

from ecf_api.logging_config import LOGGING

BASE_DIR = Path(__file__).resolve().parent.parent

# ── Auto-detect PostgreSQL ──────────────────────────────────────────
# When DB_ENGINE is not explicitly set, probe for PostgreSQL and
# configure it automatically. This ensures settings.py always picks
# up the right backend even when pytest-django loads before conftest.py.
if not os.environ.get("DB_ENGINE"):
    try:
        import psycopg2 as _pg

        _conn = _pg.connect(
            dbname="postgres",
            user=os.environ.get("DB_USER", "auron"),
            password=os.environ.get("DB_PASSWORD", ""),
            host=os.environ.get("DB_HOST", "localhost"),
            port=os.environ.get("DB_PORT", "5432"),
        )
        _conn.close()
        os.environ["DB_ENGINE"] = "django.db.backends.postgresql"
        os.environ.setdefault("DB_NAME", "auron_ecf_test")
        os.environ.setdefault("DB_USER", "auron")
        os.environ.setdefault("DB_HOST", "localhost")
        os.environ.setdefault("DB_PORT", "5432")
    except Exception:
        pass

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    from django.core.exceptions import ImproperlyConfigured
    raise ImproperlyConfigured(
        "DJANGO_SECRET_KEY environment variable is required. "
        "Generate one with: python -c \"from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())\""
    )

DEBUG = os.environ.get("DJANGO_DEBUG", "1") == "1"

ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "drf_spectacular",
    "ecf_data",
    "ecf_api",
]

# Optional: add corsheaders if installed
try:
    import corsheaders  # noqa
    INSTALLED_APPS.insert(3, "corsheaders")
except ImportError:
    pass

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
]

# Optional: add corsheaders middleware if installed
try:
    import corsheaders  # noqa
    MIDDLEWARE.append("corsheaders.middleware.CorsMiddleware")
except ImportError:
    pass

MIDDLEWARE.extend([
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "ecf_api.middleware.AuditContextMiddleware",
    "ecf_api.middleware.TenantMiddleware",
    "ecf_api.middleware.RequestLoggingMiddleware",
    "ecf_api.middleware.MetricsMiddleware",
])

ROOT_URLCONF = "auron_ecf.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "auron_ecf.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": os.environ.get("DB_ENGINE", "django.db.backends.sqlite3"),
        "NAME": os.environ.get("DB_NAME", str(BASE_DIR / "db.sqlite3")),
        "USER": os.environ.get("DB_USER", ""),
        "PASSWORD": os.environ.get("DB_PASSWORD", ""),
        "HOST": os.environ.get("DB_HOST", ""),
        "PORT": os.environ.get("DB_PORT", ""),
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "es-do"
TIME_ZONE = "America/Santo_Domingo"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ── Encryption key for certificate storage ──────────────────────────
ECF_CERT_ENCRYPTION_KEY = os.environ.get("ECF_CERT_ENCRYPTION_KEY", "")

# ── Django REST Framework ───────────────────────────────────────────
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 50,
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
    ] if os.environ.get("DRFBrowsable", "0") != "1" else [
        "rest_framework.renderers.JSONRenderer",
        "rest_framework.renderers.BrowsableAPIRenderer",
    ],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": "100/hour",
        "user": "1000/hour",
    },
}

# ── drf-spectacular (OpenAPI 3.0) ───────────────────────────────────
SPECTACULAR_SETTINGS = {
    "TITLE": "AURON e-CF Engine API",
    "DESCRIPTION": (
        "API REST para facturación electrónica (e-CF) República Dominicana.\n\n"
        "Motor de facturación multi-tenant con firma digital XMLDSIG,\n"
        "integración DGII, y soporte para tipos 31, 32, 33 y 34."
    ),
    "VERSION": "0.1.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
    "TAGS": [
        {"name": "Auth", "description": "JWT login, refresh, usuario actual"},
        {"name": "Tenants", "description": "CRUD de empresas contribuyentes"},
        {"name": "Certificados", "description": "Upload y gestión de certificados .p12"},
        {"name": "Secuencias NCF", "description": "Secuencias de numeración NCF"},
        {"name": "Documentos e-CF", "description": "CRUD + ciclo de vida de documentos fiscales"},
        {"name": "Receptor", "description": "Recepción de e-CF de otros contribuyentes"},
        {"name": "Build XML", "description": "Construcción de XML sin firmar"},
        {"name": "Catálogos", "description": "Catálogos DGII (unidades, tipos, etc.)"},
        {"name": "Export", "description": "Descarga de XML y historial"},
        {"name": "Webhooks", "description": "Suscripciones a notificaciones de estado"},
    ],
    "ENUM_NAME_OVERRIDES": {
        "EstadoDocumentoEnum": "ecf_data.models.EstadoDocumento",
        "EstadoCertificadoEnum": "ecf_data.models.EstadoCertificado",
        "AmbienteDGIIEnum": "ecf_data.models.AmbienteDGII",
        "TipoDocumentoEnum": "ecf_data.models.TipoDocumento",
    },
}

# ── JWT Configuration ───────────────────────────────────────────────
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "AUTH_HEADER_TYPES": ("Bearer",),
}

# ── Security Hardening ──────────────────────────────────────────────

# CORS — restrict in production
CORS_ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get("CORS_ALLOWED_ORIGINS", "http://localhost:3000,http://localhost:8080").split(",")
    if origin.strip()
]
CORS_ALLOW_CREDENTIALS = True
CORS_ALLOW_HEADERS = [
    "accept",
    "authorization",
    "content-type",
    "x-csrftoken",
    "x-requested-with",
    "x-correlation-id",
]

# CSRF
CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get("CSRF_TRUSTED_ORIGINS", "http://localhost:3000,http://localhost:8080").split(",")
    if origin.strip()
]

# Security headers (only in production)
if not DEBUG:
    SECURE_BROWSER_XSS_FILTER = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    X_FRAME_OPTIONS = "DENY"
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_SSL_REDIRECT = os.environ.get("SECURE_SSL_REDIRECT", "0") == "1"

# Rate limiting (for DRF throttling)
REST_FRAMEWORK_THROTTLE_RATES = {
    "anon": "100/hour",
    "user": "1000/hour",
}

# ── Logging ─────────────────────────────────────────────────────────
LOGGING = LOGGING
