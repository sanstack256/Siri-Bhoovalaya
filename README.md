# Siri Bhoovalaya Intelligence System

Production-oriented archival digitization and research platform for the **Siri Bhoovalaya** literary-mathematical corpus (Stage 1 Foundation).

## Quick Start

```bash
cp .env.example .env
docker compose up -d --build
docker compose exec backend alembic upgrade head
```

- **Web Application**: http://localhost:3000
- **FastAPI OpenAPI Docs**: http://localhost:8000/docs
- **Health & Dependencies**: http://localhost:8000/api/v1/health/dependencies
- **MinIO Console**: http://localhost:9001
- **FalkorDB Browser**: http://localhost:3001

## Architecture & Documentation

- [Architecture Specification](docs/ARCHITECTURE.md)
- [Data Dictionary](docs/DATA_DICTIONARY.md)
- [Infrastructure Guide](docs/INFRASTRUCTURE.md)
- [Golden Dataset Policy](golden_dataset/README.md)
- [Stage 1 Completion Report](docs/STAGE_1_COMPLETION_REPORT.md)
