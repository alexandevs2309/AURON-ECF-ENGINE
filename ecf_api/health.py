"""
Health checks y métricas para observabilidad.

Endpoints:
- /api/health/ — Basic health check
- /api/health/ready/ — Readiness probe (checks DB, cache, etc.)
- /api/health/live/ — Liveness probe
- /api/metrics/ — Prometheus metrics
"""
import time
import logging
from django.db import connection
from django.http import JsonResponse, HttpResponse
from django.utils import timezone

logger = logging.getLogger(__name__)

# Simple in-memory metrics
_metrics = {
    "requests_total": 0,
    "errors_total": 0,
    "dgii_calls_total": 0,
    "dgii_errors_total": 0,
    "dgii_latency_sum": 0.0,
    "dgii_latency_count": 0,
    "documents_created_total": 0,
    "documents_sent_total": 0,
    "documents_accepted_total": 0,
    "documents_rejected_total": 0,
    "start_time": time.time(),
}


def record_request():
    _metrics["requests_total"] += 1

def record_error():
    _metrics["errors_total"] += 1

def record_dgii_call(latency_seconds: float, success: bool = True):
    _metrics["dgii_calls_total"] += 1
    _metrics["dgii_latency_sum"] += latency_seconds
    _metrics["dgii_latency_count"] += 1
    if not success:
        _metrics["dgii_errors_total"] += 1

def record_document_event(event: str):
    key = f"documents_{event}_total"
    if key in _metrics:
        _metrics[key] += 1


def health_check(request):
    """Basic health check — always returns 200 if the app is running."""
    return JsonResponse({"status": "healthy", "timestamp": timezone.now().isoformat()})


def readiness_check(request):
    """Readiness probe — checks database connectivity."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        db_ok = True
    except Exception:
        db_ok = False

    status_code = 200 if db_ok else 503
    return JsonResponse(
        {
            "status": "ready" if db_ok else "not_ready",
            "checks": {
                "database": "ok" if db_ok else "error",
            },
            "timestamp": timezone.now().isoformat(),
        },
        status=status_code,
    )


def liveness_check(request):
    """Liveness probe — always 200 if the process is alive."""
    return JsonResponse({"status": "alive", "timestamp": timezone.now().isoformat()})


def metrics_prometheus(request):
    """Prometheus-compatible metrics endpoint."""
    uptime = time.time() - _metrics["start_time"]
    avg_latency = (
        _metrics["dgii_latency_sum"] / _metrics["dgii_latency_count"]
        if _metrics["dgii_latency_count"] > 0 else 0
    )

    lines = [
        f'# HELP auron_ecf_requests_total Total HTTP requests',
        f'# TYPE auron_ecf_requests_total counter',
        f'auron_ecf_requests_total {_metrics["requests_total"]}',
        f'',
        f'# HELP auron_ecf_errors_total Total errors',
        f'# TYPE auron_ecf_errors_total counter',
        f'auron_ecf_errors_total {_metrics["errors_total"]}',
        f'',
        f'# HELP auron_ecf_dgii_calls_total Total DGII API calls',
        f'# TYPE auron_ecf_dgii_calls_total counter',
        f'auron_ecf_dgii_calls_total {_metrics["dgii_calls_total"]}',
        f'',
        f'# HELP auron_ecf_dgii_errors_total Total DGII API errors',
        f'# TYPE auron_ecf_dgii_errors_total counter',
        f'auron_ecf_dgii_errors_total {_metrics["dgii_errors_total"]}',
        f'',
        f'# HELP auron_ecf_dgii_latency_avg Average DGII call latency',
        f'# TYPE auron_ecf_dgii_latency_avg gauge',
        f'auron_ecf_dgii_latency_avg {avg_latency:.4f}',
        f'',
        f'# HELP auron_ecf_documents_created_total Documents created',
        f'# TYPE auron_ecf_documents_created_total counter',
        f'auron_ecf_documents_created_total {_metrics["documents_created_total"]}',
        f'',
        f'# HELP auron_ecf_documents_sent_total Documents sent to DGII',
        f'# TYPE auron_ecf_documents_sent_total counter',
        f'auron_ecf_documents_sent_total {_metrics["documents_sent_total"]}',
        f'',
        f'# HELP auron_ecf_documents_accepted_total Documents accepted by DGII',
        f'# TYPE auron_ecf_documents_accepted_total counter',
        f'auron_ecf_documents_accepted_total {_metrics["documents_accepted_total"]}',
        f'',
        f'# HELP auron_ecf_documents_rejected_total Documents rejected by DGII',
        f'# TYPE auron_ecf_documents_rejected_total counter',
        f'auron_ecf_documents_rejected_total {_metrics["documents_rejected_total"]}',
        f'',
        f'# HELP auron_ecf_uptime_seconds Application uptime',
        f'# TYPE auron_ecf_uptime_seconds gauge',
        f'auron_ecf_uptime_seconds {uptime:.1f}',
    ]

    return HttpResponse("\n".join(lines), content_type="text/plain; charset=utf-8")
