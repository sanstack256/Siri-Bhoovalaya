# Infrastructure Setup & Operations Guide

## 1. Prerequisites

- Docker Desktop / Docker Engine with Docker Compose v2+
- Ports available (configurable in `.env`): `3000` (Frontend), `8000` (Backend API), `5432` (PostgreSQL), `6380` (FalkorDB), `3001` (FalkorDB Browser UI), `6381` (Redis), `9000` / `9001` (MinIO API / Console).

## 2. Clean Environment Startup

```bash
cp .env.example .env
# Edit .env to set strong local passwords (never commit .env)

docker compose up -d --build
docker compose exec backend alembic upgrade head
```

## 3. Service Inventory & Pinned Versions

| Service | Container | Image / Runtime | Persistent Volume |
|---|---|---|---|
| PostgreSQL | `sb-postgres` | `postgres:16.6-alpine` | `pg_data` |
| FalkorDB | `sb-falkordb` | `falkordb/falkordb:v4.24.0` | `falkordb_data` |
| Redis | `sb-redis` | `redis:7.4.2-alpine` | `redis_data` |
| MinIO | `sb-minio` | `pgsty/minio:RELEASE.2026-08-04T00-00-00Z` | `minio_data` |
| Backend API | `sb-backend` | Python 3.12 + FastAPI 0.115.6 + Tesseract (eng+kan) | — |
| Worker | `sb-worker` | Celery 5.4.0 (Redis broker) | — |
| Frontend | `sb-frontend` | Node 22 + Next.js 15.1.6 | — |

> Note on MinIO image mirror: Official `minio/minio` community images were removed from Docker Hub; `pgsty/minio:RELEASE.2026-08-04T00-00-00Z` provides the pinned multi-arch MinIO server image accessed via our abstract `ObjectStorageAdapter`.

## 4. Verification Commands

```bash
# Check container health
docker compose ps

# Check backend dependency health (returns 503 if any mandatory service is down)
curl -s http://localhost:8000/api/v1/health/dependencies | python3 -m json.tool

# OpenAPI documentation
open http://localhost:8000/docs

# Run backend test suite inside container
docker compose exec backend pytest -v
```
