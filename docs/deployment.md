# Deployment Guide — Siri Bhoovalaya Intelligence System

## 1. Prerequisites
- Docker Engine `24+` and Docker Compose v2 (`docker compose version`)
- Minimum 4 vCPU, 8 GB RAM, 20 GB free disk space (for PDF renders, crops, PostgreSQL, FalkorDB, and MinIO volumes)
- Git (for source checkout and commit provenance)

## 2. Environment Separation & Configuration
Use distinct `.env` files and isolated credentials for **development**, **test**, **staging**, and **production**. Never commit `.env` or production secrets.

```bash
cp .env.example .env
# Edit .env: set strong unique passwords for POSTGRES_PASSWORD, FALKORDB_PASSWORD,
# REDIS_PASSWORD, MINIO_ACCESS_KEY, MINIO_SECRET_KEY, AUTH_SECRET_KEY, SERVICE_API_KEY.
# For production set:
#   APP_ENV=production
#   AUTH_ENFORCEMENT_MODE=strict
```

## 3. Clean Deployment Sequence
```bash
# 1. Build non-root least-privilege containers and start all 7 services
docker compose up -d --build

# 2. Verify all 7 containers are healthy
docker compose ps

# 3. Apply all Alembic PostgreSQL migrations (0001 through 0004)
docker compose exec -T backend alembic upgrade head

# 4. Verify live dependency health (PostgreSQL, FalkorDB v4, Redis, MinIO, Tesseract OCR)
curl -sf http://localhost:8000/api/v1/health/dependencies | python3 -m json.tool

# 5. Seed initial Stage 2 research categories (idempotent, DRAFT/RESEARCH_PENDING)
curl -sf -X POST http://localhost:8000/api/v1/knowledge/seed/default

# 6. Ingest the supplied 69-page Reference PDF & digitise poem pages (idempotent by SHA-256)
curl -sf -X POST http://localhost:8000/api/v1/reference-documents/ingest \
  -H "Content-Type: application/json" \
  -d '{"also_digitise_poem": true, "reconcile_graph": true}'
```

## 4. Service Endpoints
| Service | URL / Port | Container User |
|---|---|---|
| Frontend (Next.js 15) | `http://localhost:3000` | `nextjs` (non-root) |
| Backend API (FastAPI) | `http://localhost:8000` | `sbuser` (non-root) |
| OpenAPI Docs | `http://localhost:8000/docs` | `sbuser` |
| Prometheus Metrics | `http://localhost:8000/api/v1/ops/metrics?format=prometheus` | `sbuser` |
| FalkorDB Browser UI | `http://localhost:3001` (Bolt/Redis port `6380`) | FalkorDB v4.24.0 |
| MinIO Console | `http://localhost:9001` (API port `9000`) | MinIO |
| PostgreSQL 16.6 | `localhost:5432` | `postgres` |
| Redis 7.4.2 | `localhost:6381` | `redis` |

## 5. Upgrades & Rollback
1. Run `make backup` before any upgrade.
2. Pull new commit and run `docker compose up -d --build`.
3. Apply migrations: `docker compose exec -T backend alembic upgrade head`.
4. To roll back a schema revision: `docker compose exec -T backend alembic downgrade -1` and restore backup if data rollback is needed (see `docs/backup-and-recovery.md`).
