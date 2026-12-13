# Siri Bhoovalaya Intelligence System

Production-oriented, evidence-first archival digitization, historical knowledge graph, deterministic Bandha decoding, and bounded agentic research verification platform for the *Siri Bhoovalaya* manuscript and matrix tradition.

## Architecture Overview (Stages 1–5 Complete)

| Layer | Technology & Responsibility |
|---|---|
| **Frontend** | Next.js 15.1.6, React 19, TypeScript, Tailwind CSS 4.1.11 (Golden-Ratio 60–30–10 scholarly UI, 18 working routes) |
| **Backend API** | Python 3.12, FastAPI 0.115.6, Pydantic v2, SQLAlchemy 2.0, Alembic (migrations `0001`–`0007`), OpenTelemetry + Structlog |
| **Authoritative Store** | PostgreSQL 16.6 (transactional source of truth across all stages, including 1–64 symbol table, DecodingKeys, checkpoints, and verified KnowledgeMemory) |
| **Graph Database** | **FalkorDB v4.24.0** (mandatory, Schema v4, durable outbox sync — **zero Neo4j**) |
| **Object Storage** | MinIO (S3-compatible immutable storage: `sb-originals`, `sb-derived`, `sb-exports`) |
| **Queue & Cache** | Redis 7.4.2 + Celery 5.4.0 + Intelligence Fabric Dependency-Aware Cache DAG & Verified Memory |
| **Agentic & LLM Layer** | Provider-independent adapters (`LLM_PROVIDER`: `openai_compatible` / `ollama` / `anthropic` / `gemini` / `none`), 9 specialist agents, permission-enforced Tool Registry, deterministic Constraint Solver, Adversarial Verifier, Qualitative 8-dimension Confidence |
| **Vision & OCR** | PyMuPDF 1.25.1, OpenCV 4.10, Pillow 11 (decompression-bomb guarded), Tesseract 5.5.0 (`eng`, `kan`, `osd`) |

## Quick Start

```bash
# 1. Configure environment (never commit .env)
cp .env.example .env

# 2. Build and launch all 7 containers (non-root backend, worker, frontend)
docker compose up -d --build

# 3. Apply PostgreSQL migrations
docker compose exec -T backend alembic upgrade head

# 4. Run full Stage 1–5 test suite
docker compose exec -T backend pytest -v
```

### Live Endpoints
- **Application UI:** `http://localhost:3000`
  - Reference PDF Explorer & Matrix Exemplars: `/reference-pdf`
  - Kannada Poem Corpus & Transcription Workbench: `/poems`
  - Matrix-to-Poem Research, Hypotheses & Adversarial Verification: `/research`
  - Deterministic Decoder & Position Intelligence: `/decode`
  - Historical Knowledge Base & FalkorDB Graph: `/knowledge`
  - System Health, FalkorDB Diagnostics & Data Quality: `/system-health`
- **Backend OpenAPI Docs:** `http://localhost:8000/docs`
- **FalkorDB Browser UI:** `http://localhost:3001`
- **MinIO Console:** `http://localhost:9001`

## Documentation Index
- [Final Acceptance Report](docs/final-acceptance-report.md)
- [Architecture](docs/ARCHITECTURE.md) · [Data Dictionary](docs/DATA_DICTIONARY.md) · [Graph Schema](docs/GRAPH_SCHEMA.md)
- [Deployment](docs/deployment.md) · [Development](docs/development.md) · [Operations Runbook](docs/operations-runbook.md)
- [Backup & Recovery](docs/backup-and-recovery.md) · [Security & Governance](docs/security.md) · [Testing & Evaluation](docs/testing.md)
- [Provenance](docs/provenance.md) · [Matrix Reference](docs/matrix-reference.md) · [Poem Transcription](docs/poem-transcription.md)
- [Bandha & Decoding](docs/BANDHA_AND_DECODING.md) · [Mapping System](docs/mapping-system.md) · [Agent Architecture](docs/agent-architecture.md)
- [Historical Research Policy](docs/HISTORICAL_RESEARCH_POLICY.md)
- Stage Reports: [Stage 1](docs/STAGE_1_COMPLETION_REPORT.md) · [Stage 2](docs/STAGE_2_COMPLETION_REPORT.md) · [Stage 3](docs/STAGE_3_COMPLETION_REPORT.md) · [Stage 4](docs/STAGE_4_COMPLETION_REPORT.md)
