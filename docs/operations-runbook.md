# Operations Runbook — Siri Bhoovalaya Intelligence System

## 1. Health & Telemetry Endpoints
- Liveness: `GET /api/v1/health/live`
- Dependency Readiness: `GET /api/v1/health/dependencies` (returns HTTP 503 if PostgreSQL, FalkorDB, Redis, or MinIO is unhealthy)
- Operational Dashboard: `GET /api/v1/ops/dashboard` (UI at `/system-health`)
- Active Alerts: `GET /api/v1/ops/alerts`
- Prometheus Metrics: `GET /api/v1/ops/metrics?format=prometheus`
- FalkorDB Graph Diagnostics: `GET /api/v1/ops/falkordb`
- 5-Domain Data Quality Audit: `GET /api/v1/ops/data-quality`

## 2. Alert Codes & Remediation
| Alert Code | Severity | Meaning & Immediate Action |
|---|---|---|
| `ALERT_POSTGRES_DOWN` | CRITICAL | Check `docker logs sb-postgres`, disk space, and volume health; restore from latest verified backup if corrupted. |
| `ALERT_FALKORDB_DOWN` | CRITICAL | Check `docker logs sb-falkordb` and memory headroom; restart container and run `POST /api/v1/ops/falkordb/rebuild`. |
| `ALERT_REDIS_DOWN` | CRITICAL | Check `docker logs sb-redis`; restart container (dependency caches warm automatically on read). |
| `ALERT_MINIO_DOWN` | CRITICAL | Check `docker logs sb-minio` and volume mount; verify buckets `sb-originals`, `sb-derived`, `sb-exports`. |
| `ALERT_GRAPH_PROJECTION_FAILED` | HIGH | Inspect `graph_projection_outbox` `last_error`; trigger `POST /api/v1/ops/falkordb/rebuild` or outbox reconciliation task. |
| `ALERT_FAILED_JOBS` | MEDIUM | Inspect `/processing-history` or `GET /api/v1/jobs?status=FAILED`; inspect worker logs (`docker logs sb-worker`) and retry safely. |
| `ALERT_HIGH_5XX_RATE` | HIGH | Correlate `X-Trace-Id` in structured JSON logs (`docker logs sb-backend`) to isolate failing request traces. |

## 3. Rebuilding FalkorDB from PostgreSQL
If the FalkorDB graph becomes out of sync or requires disaster recovery:
```bash
curl -X POST http://localhost:8000/api/v1/ops/falkordb/rebuild \
  -H "Content-Type: application/json" \
  -d '{"clear_first": false}'
```
Set `"clear_first": true` for a clean full reconstruction from authoritative PostgreSQL records.
