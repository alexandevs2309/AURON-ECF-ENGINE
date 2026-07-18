"""
Structured logging configuration for auron-ecf-engine.

Provides:
- JSONFormatter: outputs JSON log lines (production/Docker)
- HumanReadableFormatter: colored, human-friendly format (development)
- SanitizeFilter: redacts sensitive fields (password, secret, token, etc.)
- RequestContextFilter: injects correlation_id, tenant_id, user_id into log records
- LOGGING: Django LOGGING dict to be used in settings.py
"""
import json
import logging
import os
import sys
import traceback
from datetime import datetime, timezone


class SanitizeFilter(logging.Filter):
    """Redacts sensitive fields from log records."""

    SENSITIVE_KEYS = frozenset({
        "password", "secret", "token", "p12_bytes", "private_key",
        "certificado_cifrado", "password_cifrado", "certificado_p12_b64",
    })

    def filter(self, record):
        if isinstance(record.msg, dict):
            record.msg = self._sanitize_dict(record.msg)
        if record.args:
            if isinstance(record.args, dict):
                record.args = self._sanitize_dict(record.args)
            elif isinstance(record.args, (tuple, list)):
                record.args = tuple(
                    self._sanitize_dict(a) if isinstance(a, dict) else a
                    for a in record.args
                )
        return True

    def _sanitize_dict(self, d):
        return {
            k: "***REDACTED***" if k.lower() in self.SENSITIVE_KEYS else v
            for k, v in d.items()
        }


class RequestContextFilter(logging.Filter):
    """Injects request context (correlation_id, tenant_id, user_id) into every log record."""

    def filter(self, record):
        record.correlation_id = getattr(record, "correlation_id", "-")
        record.tenant_id = getattr(record, "tenant_id", "-")
        record.user_id = getattr(record, "user_id", "-")
        return True


class JSONFormatter(logging.Formatter):
    """Formats log records as single-line JSON for structured logging (production)."""

    def format(self, record):
        log_entry = {
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "module": record.module,
            "function": record.funcName,
            "line": record.lineno,
            "correlation_id": getattr(record, "correlation_id", "-"),
            "tenant_id": getattr(record, "tenant_id", "-"),
            "user_id": getattr(record, "user_id", "-"),
        }
        if record.exc_info and record.exc_info[0] is not None:
            log_entry["exception"] = {
                "type": record.exc_info[0].__name__,
                "message": str(record.exc_info[1]),
                "traceback": traceback.format_exception(*record.exc_info),
            }
        return json.dumps(log_entry, default=str, ensure_ascii=False)


class HumanReadableFormatter(logging.Formatter):
    """Colored, human-readable format for development."""

    COLORS = {
        "DEBUG": "\033[36m",
        "INFO": "\033[32m",
        "WARNING": "\033[33m",
        "ERROR": "\033[31m",
        "CRITICAL": "\033[1;31m",
    }
    RESET = "\033[0m"

    def format(self, record):
        color = self.COLORS.get(record.levelname, "")
        reset = self.RESET
        ts = datetime.fromtimestamp(record.created).strftime("%Y-%m-%d %H:%M:%S")
        corr = getattr(record, "correlation_id", "-")
        tenant = getattr(record, "tenant_id", "-")
        user = getattr(record, "user_id", "-")
        prefix = f"{ts} {color}{record.levelname:8s}{reset} [{corr}] tenant={tenant} user={user}"
        msg = f"{prefix} {record.name}: {record.getMessage()}"
        if record.exc_info and record.exc_info[0] is not None:
            msg += "\n" + "".join(traceback.format_exception(*record.exc_info))
        return msg


IS_DOCKER = os.environ.get("DOCKER", "0") == "1" or os.environ.get("ENVIRONMENT", "") == "production"
LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO").upper()

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {
        "sanitize": {
            "()": SanitizeFilter,
        },
        "request_context": {
            "()": RequestContextFilter,
        },
    },
    "formatters": {
        "json": {
            "()": JSONFormatter,
        },
        "human": {
            "()": HumanReadableFormatter,
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "stream": "ext://sys.stdout",
            "formatter": "json" if IS_DOCKER else "human",
            "filters": ["sanitize", "request_context"],
        },
    },
    "root": {
        "handlers": ["console"],
        "level": LOG_LEVEL,
    },
    "loggers": {
        "django": {
            "handlers": ["console"],
            "level": "WARNING",
            "propagate": False,
        },
        "django.server": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
        "ecf_api": {
            "handlers": ["console"],
            "level": LOG_LEVEL,
            "propagate": False,
        },
        "ecf_data": {
            "handlers": ["console"],
            "level": LOG_LEVEL,
            "propagate": False,
        },
        "ecf_builder": {
            "handlers": ["console"],
            "level": LOG_LEVEL,
            "propagate": False,
        },
        "ecf_signing": {
            "handlers": ["console"],
            "level": LOG_LEVEL,
            "propagate": False,
        },
        "ecf_dgii_client": {
            "handlers": ["console"],
            "level": LOG_LEVEL,
            "propagate": False,
        },
    },
}
