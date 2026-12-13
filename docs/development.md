# Development Guide — Siri Bhoovalaya Intelligence System

## 1. Repository Layout
- `backend/src/siri_bhoovalaya/` — Python 3.12 FastAPI backend, SQLAlchemy 2.0 ORM, Alembic migrations, OpenCV/PyMuPDF/Tesseract pipelines, FalkorDB repositories, Stage 2 knowledge catalogues, Stage 3 deterministic decoder, Stage 4 PDF/poem/agents/verifier, Stage 5 Intelligence Fabric.
- `backend/tests/` — `unit/`, `integration/`, `adversarial/`, `fixtures/`.
- `frontend/src/` — Next.js 15, React 19, TypeScript, Tailwind CSS 4.1.11 (Golden-Ratio 60–30–10 design system).
- `data/reference/` — Unchanged 69-page supplied PDF (`WhatsApp Image 2026-12-13 at 19.49.pdf`) and provenance `manifest.json`.
- `data/seed/` & `data/fixtures/synthetic/` — Non-fabricated initial research categories & clearly tagged synthetic test fixtures.
- `golden_dataset/` — Page-split gold evaluation manifest (`development`, `validation`, `held_out_test`, `ambiguous_uncertain`, `adversarial`).
- `scripts/` — Operational `backup.sh` and `restore_drill.sh`.
- `.github/workflows/ci.yml` — Automated CI pipeline.

## 2. Common Commands (`Makefile`)
```bash
make up             # Build and start all 7 services
make migrate        # Run alembic upgrade head inside backend container
make test-backend   # Run full pytest -v suite across Stages 1-5
make test-frontend  # Run Vitest frontend test suite
make lint           # Run ruff check src tests
make backup         # Create timestamped PostgreSQL + FalkorDB + MinIO backup
make restore-drill  # Run isolated disaster-recovery restore verification
make evaluate       # Run gold dataset evaluation metrics
make benchmark      # Run cold-vs-warm latency benchmark
```

## 3. Non-Negotiable Engineering Rules
1. **FalkorDB only** — zero Neo4j dependencies, drivers, or Cypher assumptions.
2. **PostgreSQL is authoritative** — FalkorDB syncs via durable `graph_projection_outbox`.
3. **Zero fabrication** — never invent matrix readings, colour semantics, Bandha rules, mappings, Kannada text, or historical dates.
4. **Deterministic vs Agentic separation** — LLMs/agents cannot override hard constraint failures or mutate approved source records.
