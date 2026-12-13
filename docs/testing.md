# Testing & Evaluation Guide

## 1. Automated Test Suites
| Suite | Path | Scope |
|---|---|---|
| Unit Tests | `backend/tests/unit/test_core_pipeline.py` | File signature validation, PDF rendering, reversible `CoordinateMapper`, dynamic matrix reconstruction, 27×27 spatial math, OCR adapter, quality analysis |
| Adversarial Input Tests | `backend/tests/adversarial/test_adversarial_inputs.py` | Corrupted PDFs, spoofed extensions, empty files, perspective-distorted/faded grids, missing internal lines, non-matrix prose pages |
| Stage 1 Integration & E2E | `backend/tests/integration/test_infrastructure_and_e2e.py` | Live PostgreSQL, FalkorDB, Redis, MinIO health & immutability, full PDF → matrix → human review → FalkorDB outbox roundtrip |
| Stage 2 Historical Knowledge | `backend/tests/integration/test_stage2_knowledge_and_graph.py` | Separate witness dates, text normalization, non-fabricated seed validation, FalkorDB v2 queries, review & projection |
| Stage 3 Deterministic Decoding | `backend/tests/integration/test_stage3_decoding.py` | Bandha plugin registry, path validator bounds/revisits/coverage, golden traversal fixture reproducibility & FalkorDB v3 |
| Stage 4 PDF, Poem & Agents | `backend/tests/integration/test_stage4_pdf_poem_agents.py` | 69-page PDF ingestion & hash, matrix exemplars & unresolved annotations, dual Kannada OCR & search rigor, prompt-injection guard, budget & permission enforcement, adversarial verifier traps, immutable 27-section reports |
| Stage 5 Fabric, Security, Recovery & Load | `backend/tests/integration/test_stage5_fabric_e2e_security_recovery.py` | Dependency cache & selective invalidation, RBAC tokens & strict mode, E2E provenance tracer, HTML/PDF/JSON report export, 5-domain data quality, isolated FalkorDB rebuild recovery, gold evaluation, cold-vs-warm benchmark, concurrent load smoke |
| Frontend Tests | `frontend/src/**/*.test.tsx` | Vitest + React Testing Library UI component & API client checks |

## 2. Running Tests & Benchmarks
```bash
# Full backend pytest suite inside container
docker compose exec -T backend pytest -v

# Backend linter
docker compose exec -T backend ruff check src tests

# Frontend Vitest suite
cd frontend && npm test

# Gold dataset evaluation & cold-vs-warm latency benchmarks
curl -s http://localhost:8000/api/v1/evaluation/run | python3 -m json.tool
curl -s "http://localhost:8000/api/v1/evaluation/benchmark?iterations=10" | python3 -m json.tool
```

## 3. Gold Dataset Split Policy (`golden_dataset/manifest.json`)
Splits (`development`, `validation`, `held_out_test`, `ambiguous_uncertain`, `adversarial`) are strictly partitioned by **PDF page index** to eliminate same-page crop leakage. Expert-labelled counts are reported honestly (`0` until specialist review labels are committed).
