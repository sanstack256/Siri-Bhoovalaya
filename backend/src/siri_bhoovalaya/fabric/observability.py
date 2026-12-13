"""Stage 5 Production Observability, P50/P95 Latency Telemetry, Alerting & Operational Dashboard (Section 14)."""

from collections import defaultdict, deque
from datetime import datetime, timezone
import threading
from sqlalchemy import func
from sqlalchemy.orm import Session

from siri_bhoovalaya.db.models import GraphProjectionOutbox, ProcessingJob
from siri_bhoovalaya.fabric.cache import get_fabric_cache
from siri_bhoovalaya.fabric.falkordb_ops import get_falkordb_health_dashboard
from siri_bhoovalaya.graph.client import check_falkordb_health
from siri_bhoovalaya.db.session import check_postgres_health
from siri_bhoovalaya.storage.minio_adapter import get_storage
from siri_bhoovalaya.workers.celery_app import check_redis_health


def _percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    s = sorted(values)
    idx = min(len(s) - 1, max(0, int(round((pct / 100.0) * (len(s) - 1)))))
    return round(s[idx], 2)


class RuntimeMetricsCollector:
    """Thread-safe ring-buffer metrics collector for API latency (P50/P95), volume, and error rate."""

    def __init__(self, max_samples_per_route: int = 500) -> None:
        self._lock = threading.Lock()
        self._max_samples = max_samples_per_route
        self._started_at = datetime.now(timezone.utc)
        self._total_requests = 0
        self._error_5xx = 0
        self._error_4xx = 0
        self._route_latencies: dict[str, deque[float]] = defaultdict(lambda: deque(maxlen=max_samples_per_route))
        self._route_counts: dict[str, int] = defaultdict(int)
        self._all_latencies: deque[float] = deque(maxlen=2000)

    def record_http(self, method: str, path: str, status_code: int, elapsed_ms: float) -> None:
        # Normalize dynamic UUID/ID segments for cleaner route aggregation
        key = f"{method} {path}"
        with self._lock:
            self._total_requests += 1
            if status_code >= 500:
                self._error_5xx += 1
            elif status_code >= 400:
                self._error_4xx += 1
            self._route_counts[key] += 1
            self._route_latencies[key].append(elapsed_ms)
            self._all_latencies.append(elapsed_ms)

    def snapshot(self) -> dict:
        with self._lock:
            all_vals = list(self._all_latencies)
            routes = {}
            for k, dq in list(self._route_latencies.items())[:50]:
                vals = list(dq)
                routes[k] = {
                    "count": self._route_counts[k],
                    "p50_ms": _percentile(vals, 50),
                    "p95_ms": _percentile(vals, 95),
                }
            total = self._total_requests
            err5 = self._error_5xx
            err4 = self._error_4xx

        return {
            "started_at": self._started_at.isoformat(),
            "uptime_seconds": round((datetime.now(timezone.utc) - self._started_at).total_seconds(), 1),
            "total_requests": total,
            "error_4xx": err4,
            "error_5xx": err5,
            "error_5xx_rate": round(err5 / total, 4) if total > 0 else 0.0,
            "overall_p50_ms": _percentile(all_vals, 50),
            "overall_p95_ms": _percentile(all_vals, 95),
            "top_routes": routes,
        }

    def to_prometheus_text(self, db: Session) -> str:
        snap = self.snapshot()
        cache = get_fabric_cache().get_telemetry()
        failed_jobs = int(
            db.query(func.count(ProcessingJob.id)).filter(ProcessingJob.status == "FAILED").scalar() or 0
        )
        failed_outbox = int(
            db.query(func.count(GraphProjectionOutbox.id)).filter(GraphProjectionOutbox.status == "FAILED").scalar() or 0
        )
        lines = [
            "# HELP sb_http_requests_total Total HTTP requests handled by backend API",
            "# TYPE sb_http_requests_total counter",
            f"sb_http_requests_total {snap['total_requests']}",
            "# HELP sb_http_errors_5xx_total Total HTTP 5xx errors",
            "# TYPE sb_http_errors_5xx_total counter",
            f"sb_http_errors_5xx_total {snap['error_5xx']}",
            "# HELP sb_http_latency_p50_ms Overall P50 request latency in ms",
            "# TYPE sb_http_latency_p50_ms gauge",
            f"sb_http_latency_p50_ms {snap['overall_p50_ms'] or 0.0}",
            "# HELP sb_http_latency_p95_ms Overall P95 request latency in ms",
            "# TYPE sb_http_latency_p95_ms gauge",
            f"sb_http_latency_p95_ms {snap['overall_p95_ms'] or 0.0}",
            "# HELP sb_fabric_cache_hits_total Intelligence Fabric cache hits",
            "# TYPE sb_fabric_cache_hits_total counter",
            f"sb_fabric_cache_hits_total {cache['total_hits']}",
            "# HELP sb_fabric_cache_misses_total Intelligence Fabric cache misses",
            "# TYPE sb_fabric_cache_misses_total counter",
            f"sb_fabric_cache_misses_total {cache['total_misses']}",
            "# HELP sb_processing_jobs_failed_total Failed background processing jobs",
            "# TYPE sb_processing_jobs_failed_total gauge",
            f"sb_processing_jobs_failed_total {failed_jobs}",
            "# HELP sb_graph_outbox_failed_total Failed FalkorDB graph projection outbox entries",
            "# TYPE sb_graph_outbox_failed_total gauge",
            f"sb_graph_outbox_failed_total {failed_outbox}",
        ]
        return "\n".join(lines) + "\n"


def evaluate_operational_alerts(db: Session) -> dict:
    """Section 14.5 — Evaluate real-time operational alert conditions."""
    alerts: list[dict] = []

    pg_ok, pg_ms, pg_err = check_postgres_health()
    if not pg_ok:
        alerts.append({"code": "ALERT_POSTGRES_DOWN", "severity": "CRITICAL", "message": f"PostgreSQL unavailable: {pg_err}"})

    fk_ok, fk_ms, _, fk_err = check_falkordb_health()
    if not fk_ok:
        alerts.append({"code": "ALERT_FALKORDB_DOWN", "severity": "CRITICAL", "message": f"FalkorDB unavailable: {fk_err}"})

    rd_ok, rd_ms, _, rd_err = check_redis_health()
    if not rd_ok:
        alerts.append({"code": "ALERT_REDIS_DOWN", "severity": "CRITICAL", "message": f"Redis unavailable: {rd_err}"})

    mo_ok, mo_ms, _, mo_err = get_storage().health_check()
    if not mo_ok:
        alerts.append({"code": "ALERT_MINIO_DOWN", "severity": "CRITICAL", "message": f"MinIO unavailable: {mo_err}"})

    if pg_ok:
        failed_outbox = int(
            db.query(func.count(GraphProjectionOutbox.id)).filter(GraphProjectionOutbox.status == "FAILED").scalar() or 0
        )
        pending_outbox = int(
            db.query(func.count(GraphProjectionOutbox.id)).filter(GraphProjectionOutbox.status == "PENDING").scalar() or 0
        )
        failed_jobs = int(
            db.query(func.count(ProcessingJob.id)).filter(ProcessingJob.status == "FAILED").scalar() or 0
        )
        if failed_outbox > 0:
            alerts.append({"code": "ALERT_GRAPH_PROJECTION_FAILED", "severity": "HIGH", "message": f"{failed_outbox} failed FalkorDB outbox projections require reconciliation."})
        if pending_outbox > 100:
            alerts.append({"code": "ALERT_GRAPH_OUTBOX_BACKLOG", "severity": "MEDIUM", "message": f"{pending_outbox} pending FalkorDB outbox entries queued."})
        if failed_jobs > 0:
            alerts.append({"code": "ALERT_FAILED_JOBS", "severity": "MEDIUM", "message": f"{failed_jobs} background processing job(s) in FAILED state."})

    snap = get_metrics_collector().snapshot()
    if snap["total_requests"] >= 20 and snap["error_5xx_rate"] > 0.05:
        alerts.append({"code": "ALERT_HIGH_5XX_RATE", "severity": "HIGH", "message": f"HTTP 5xx error rate is {snap['error_5xx_rate']*100:.1f}%."})

    return {
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "status": "HEALTHY" if not alerts else ("CRITICAL" if any(a["severity"] == "CRITICAL" for a in alerts) else "WARNING"),
        "active_alerts": alerts,
        "dependencies_ms": {
            "postgresql": round(pg_ms, 2),
            "falkordb": round(fk_ms, 2),
            "redis": round(rd_ms, 2),
            "minio": round(mo_ms, 2),
        },
    }


def build_operational_dashboard(db: Session) -> dict:
    """Section 14.4 — Full operational dashboard aggregating health, metrics, FalkorDB, cache, and alerts."""
    return {
        "metrics": get_metrics_collector().snapshot(),
        "alerts": evaluate_operational_alerts(db),
        "falkordb": get_falkordb_health_dashboard(db),
        "cache": get_fabric_cache().get_telemetry(),
    }


_metrics_collector = RuntimeMetricsCollector()


def get_metrics_collector() -> RuntimeMetricsCollector:
    return _metrics_collector
