"""Stage 5 Comprehensive Integration, End-to-End, Security/RBAC, Intelligence Fabric,
Report Export (HTML/PDF/JSON), FalkorDB Recovery, Failure Injection, and Load Tests.
"""

from concurrent.futures import ThreadPoolExecutor
import time
import uuid

from fastapi.testclient import TestClient
import pytest

from siri_bhoovalaya.config import get_settings
from siri_bhoovalaya.db.session import get_session_factory
from siri_bhoovalaya.db.stage4_models import (
    MatrixExemplar,
    PoemDocument,
    ReferenceDocument,
    ResearchWorkflow,
)
from siri_bhoovalaya.fabric.cache import get_fabric_cache, route_by_confidence
from siri_bhoovalaya.fabric.data_quality import run_data_quality_audit
from siri_bhoovalaya.fabric.evaluation import (
    compute_cer_wer,
    run_cold_vs_warm_performance_benchmark,
    run_gold_dataset_evaluation,
)
from siri_bhoovalaya.fabric.falkordb_ops import (
    get_falkordb_health_dashboard,
    rebuild_falkordb_from_postgres,
)
from siri_bhoovalaya.fabric.security import (
    assert_min_role,
    assert_project_access,
    issue_session_token,
    revoke_token,
    verify_session_token,
)
from siri_bhoovalaya.graph.client import get_graph
from siri_bhoovalaya.main import app
from siri_bhoovalaya.stage4.graph import initialize_stage4_graph_schema


client = TestClient(app)


def test_stage5_intelligence_fabric_cache_invalidation_and_confidence_routing():
    cache = get_fabric_cache()
    # Store a Bandha path and a Decode memory entry (isolated test key)
    bkey = cache.bandha_path_key(
        bandha_id=f"s5-{uuid.uuid4().hex[:8]}",
        bandha_version="1.0.0",
        plugin_version="1.0.0",
        rows=27,
        cols=27,
        start_row=1,
        start_col=1,
        coordinate_system="ONE_BASED",
        params={},
    )
    # Invalid path must NOT be cached
    cache.set_bandha_path(bkey, "bv-test", {"valid": False, "coordinates": []})
    assert cache.get_bandha_path(bkey) is None

    # Valid path IS cached
    cache.set_bandha_path(bkey, "bv-test", {"valid": True, "path_hash": "abc123", "coordinates": [[1, 1]]})
    hit = cache.get_bandha_path(bkey)
    assert hit is not None and hit["path_hash"] == "abc123"

    # Mapping invalidation clears decode_run downstream while preserving OCR untouched!
    inv = cache.invalidate_dependency("mapping_version", "mv-test")
    assert inv["ocr_preserved_untouched"] is True
    assert "decode_run" in inv["affected_downstream_layers"]

    # Bandha invalidation clears the cached Bandha path
    cache.invalidate_dependency("bandha_version", "bv-test")
    assert cache.get_bandha_path(bkey) is None

    # Confidence routing explicitly discloses calibration status and abstains on low confidence
    r_low = route_by_confidence(ocr_confidence=0.20)
    assert r_low["route"] == "ABSTAIN_ILLEGIBLE"
    assert r_low["calibrated_on_gold_set"] is False
    r_blur = route_by_confidence(ocr_confidence=0.95, blur_warning=True)
    assert r_blur["route"] == "HUMAN_REVIEW_REQUIRED"

    # CER/WER metric calculation accuracy
    cw = compute_cer_wer("ಅ ಆ ಇ", "ಅ ಆ ಈ")
    assert 0.0 < cw["cer"] < 0.5
    assert round(cw["wer"], 2) == 0.33


def test_stage5_security_rbac_tokens_revocation_and_headers():
    # Issue token, verify, enforce role & project access, then revoke
    tok = issue_session_token(subject="dr-scholar", role="RESEARCHER", project_ids=["proj-alpha"])
    principal = verify_session_token(tok["access_token"])
    assert principal.subject == "dr-scholar"
    assert principal.role == "RESEARCHER"
    assert principal.authenticated is True

    # Project access control
    assert_project_access(principal, "proj-alpha")
    with pytest.raises(Exception) as exc_proj:
        assert_project_access(principal, "proj-beta")
    assert exc_proj.value.status_code == 403

    # Role hierarchy enforcement: RESEARCHER cannot perform ADMIN action
    with pytest.raises(Exception) as exc_role:
        assert_min_role(principal, "ADMIN")
    assert exc_role.value.status_code == 403

    # API endpoint `/auth/me` with valid Bearer token + security response headers
    r_me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok['access_token']}"})
    assert r_me.status_code == 200
    assert r_me.json()["subject"] == "dr-scholar"
    assert r_me.headers.get("x-content-type-options") == "nosniff"
    assert r_me.headers.get("x-frame-options") == "DENY"

    # Revoke token -> subsequent verification must fail with 401
    revoke_token(tok["token_id"])
    r_rev = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok['access_token']}"})
    assert r_rev.status_code == 401

    # Strict mode enforcement check
    settings = get_settings()
    orig_mode = settings.auth_enforcement_mode
    try:
        settings.auth_enforcement_mode = "strict"
        r_unauth = client.get("/api/v1/auth/me")
        assert r_unauth.status_code == 401
    finally:
        settings.auth_enforcement_mode = orig_mode


def test_stage5_end_to_end_workflow_provenance_and_html_pdf_json_exports():
    db = get_session_factory()()
    created_wf_id = None
    try:
        ref_doc = db.query(ReferenceDocument).first()
        assert ref_doc is not None, "Expected 69-page reference PDF already ingested."
        exemplar = db.query(MatrixExemplar).filter(MatrixExemplar.reference_document_id == ref_doc.id).first()
        poem_doc = db.query(PoemDocument).filter(PoemDocument.reference_document_id == ref_doc.id).first()

        # Create & execute full research workflow through API
        res_create = client.post(
            "/api/v1/research/workflows",
            json={
                "research_question": "Stage 5 E2E verification of provenance tracing and HTML/PDF/JSON report export",
                "reference_document_id": ref_doc.id,
                "matrix_exemplar_id": exemplar.id if exemplar else None,
                "poem_document_id": poem_doc.id if poem_doc else None,
            },
        )
        assert res_create.status_code == 201
        created_wf_id = res_create.json()["item"]["id"]

        # Unified entity resolver + provenance tracer
        r_res = client.get(f"/api/v1/fabric/resolve/research_workflow/{created_wf_id}")
        assert r_res.status_code == 200
        assert r_res.json()["id"] == created_wf_id

        r_prov = client.get(f"/api/v1/fabric/provenance/{created_wf_id}")
        assert r_prov.status_code == 200
        prov = r_prov.json()
        assert prov["chain"]["reference_pdf"]["sha256"] == ref_doc.sha256
        assert len(prov["chain"]["reports"]) >= 1

        # HTML, PDF, and Machine-Readable Provenance JSON exports (Section 19)
        r_html = client.get(f"/api/v1/research/workflows/{created_wf_id}/report/export?format=html")
        assert r_html.status_code == 200
        assert "Siri Bhoovalaya Intelligence System" in r_html.text

        r_pdf = client.get(f"/api/v1/research/workflows/{created_wf_id}/report/export?format=pdf")
        assert r_pdf.status_code == 200
        assert r_pdf.content.startswith(b"%PDF-")
        assert len(r_pdf.content) > 1500

        r_json = client.get(f"/api/v1/research/workflows/{created_wf_id}/report/export?format=json")
        assert r_json.status_code == 200
        jdata = r_json.json()
        assert jdata["schema"] == "siri-bhoovalaya-research-report-v1"
        assert len(jdata["sections"]) == 27

        # Failure injection: invalid entity_type -> 400; missing entity -> 404
        assert client.get("/api/v1/fabric/resolve/nonexistent_type/123").status_code == 400
        assert client.get("/api/v1/fabric/resolve/research_workflow/missing-id-xyz").status_code == 404
    finally:
        if created_wf_id:
            db.query(ResearchWorkflow).filter(ResearchWorkflow.id == created_wf_id).delete()
            db.commit()
        db.close()


def test_stage5_falkordb_hardening_isolated_rebuild_data_quality_ops_and_benchmarks():
    initialize_stage4_graph_schema()
    db = get_session_factory()()
    drill_graph = f"sb_stage5_drill_{uuid.uuid4().hex[:8]}"
    try:
        # 1. Operational Dashboard, Alerts & Prometheus Metrics
        r_dash = client.get("/api/v1/ops/dashboard")
        assert r_dash.status_code == 200
        dash = r_dash.json()
        assert dash["falkordb"]["available"] is True
        assert dash["falkordb"]["schema_version"] == 4
        assert dash["falkordb"]["integrity_checks"]["duplicate_id_groups"] == 0

        r_prom = client.get("/api/v1/ops/metrics?format=prometheus")
        assert r_prom.status_code == 200
        assert "sb_http_requests_total" in r_prom.text

        # 2. 5-Domain Data Quality Audit
        dq = run_data_quality_audit(db)
        assert set(dq["domains"].keys()) == {
            "matrix_quality",
            "historical_catalogue_quality",
            "poem_corpus_quality",
            "evidence_quality",
            "research_quality",
        }
        assert dq["domains"]["research_quality"]["unresolved_visual_annotations"] >= 10

        # 3. Isolated FalkorDB Full Rebuild & Recovery Test (Section 8.4)
        rebuilt = rebuild_falkordb_from_postgres(db, target_graph_name=drill_graph, clear_first=True)
        assert rebuilt["projected_from_postgres"]["reference_pages"] == 69
        drill_health = get_falkordb_health_dashboard(db, graph_name=drill_graph)
        assert drill_health["total_nodes"] >= 69
        assert drill_health["integrity_checks"]["duplicate_id_groups"] == 0

        # 4. Gold Dataset Evaluation & Cold-vs-Warm Performance Benchmark
        ev = run_gold_dataset_evaluation(db)
        assert ev["decoder"]["synthetic_27x27_exact_reproduction"] is True
        assert ev["agents_and_verification"]["hard_constraint_bypass_rate"] == 0.0

        bench = run_cold_vs_warm_performance_benchmark(db, iterations=5)
        assert bench["output_determinism_preserved"] is True
        assert bench["workloads"]["bandha_27x27_traversal_warm_cache"]["p50_ms"] <= (
            bench["workloads"]["bandha_27x27_traversal_cold"]["p50_ms"] + 25.0
        )

        # 5. Concurrent Load Smoke Test (12 concurrent read/search/ops calls, 0% errors)
        def _hit(path: str) -> int:
            return client.get(path).status_code

        paths = [
            "/api/v1/health/dependencies",
            "/api/v1/stage4/summary",
            "/api/v1/ops/falkordb",
            "/api/v1/ops/data-quality",
        ] * 3
        t0 = time.perf_counter()
        with ThreadPoolExecutor(max_workers=4) as pool:
            codes = list(pool.map(_hit, paths))
        elapsed = time.perf_counter() - t0
        assert all(c == 200 for c in codes)
        assert elapsed < 30.0
    finally:
        try:
            get_graph(drill_graph).delete()
        except Exception:
            pass
        db.close()
