"""Stage 3 Unit, Golden Fixture, Reproducibility, API, and FalkorDB Integration Tests."""

import json
from pathlib import Path
import uuid
import pytest
from fastapi.testclient import TestClient

from siri_bhoovalaya.db.decode_models import Bandha, CompositionRuleSet, MappingSet
from siri_bhoovalaya.db.models import Artifact, Matrix, MatrixCell, MatrixVersion, Page, Project
from siri_bhoovalaya.db.session import get_session_factory
from siri_bhoovalaya.decode.bandhas.registry import get_bandha_registry
from siri_bhoovalaya.decode.graph import initialize_stage3_graph_schema
from siri_bhoovalaya.decode.validation import validate_traversal_path
from siri_bhoovalaya.graph.client import get_graph
from siri_bhoovalaya.main import app


@pytest.mark.unit
def test_bandha_registry_discovery_and_parameter_validation():
    reg = get_bandha_registry()
    plugins = reg.list_plugins()
    assert len(plugins) >= 3
    # Ensure synthetic plugins are explicitly labelled synthetic_test_only and documented plugins are not
    synth = [p for p in plugins if p["category"] == "SYNTHETIC_TEST"]
    doc = [p for p in plugins if p["category"] == "DOCUMENTED_HISTORICAL"]
    assert len(synth) >= 3 and all(p["is_synthetic_test_only"] is True for p in synth)
    assert len(doc) == 3 and all(p["is_synthetic_test_only"] is False for p in doc)

    p = reg.get("synthetic_serpentine", "1.0.0")
    assert p is not None
    assert p.validate_parameters({"max_steps": 5}) == []
    assert len(p.validate_parameters({"unknown_flag": True})) == 1
    assert len(reg.check_dimensions(p, 1, 1)) >= 1  # min_rows=2, min_cols=2


@pytest.mark.unit
def test_path_validator_enforces_bounds_start_revisits_and_coverage():
    existing = {(r, c) for r in range(1, 4) for c in range(1, 4)}
    # Prohibited revisit should fail
    res = validate_traversal_path(
        coords=[(1, 1), (1, 2), (1, 1)],
        rows=3,
        cols=3,
        expected_start=(1, 1),
        existing_cell_coords=existing,
        revisit_policy="PROHIBITED",
        coverage_policy="PARTIAL",
    )
    assert res["valid"] is False
    assert any(e["code"] == "PROHIBITED_REVISIT" for e in res["errors"])

    # Permitted revisit should pass with warning
    res_ok = validate_traversal_path(
        coords=[(1, 1), (1, 2), (1, 1)],
        rows=3,
        cols=3,
        expected_start=(1, 1),
        existing_cell_coords=existing,
        revisit_policy="PERMITTED",
        coverage_policy="FIXED_LENGTH",
        expected_length=3,
    )
    assert res_ok["valid"] is True
    assert res_ok["revisit_count"] == 1

    # Out-of-bounds + start mismatch should fail
    res_oob = validate_traversal_path(
        coords=[(2, 2), (4, 4)],
        rows=3,
        cols=3,
        expected_start=(1, 1),
        existing_cell_coords=existing,
        revisit_policy="PROHIBITED",
        coverage_policy="FULL_MATRIX",
    )
    assert res_oob["valid"] is False
    codes = {e["code"] for e in res_oob["errors"]}
    assert "OUT_OF_BOUNDS" in codes
    assert "START_MISMATCH" in codes
    assert "INCOMPLETE_COVERAGE" in codes


@pytest.mark.integration
def test_stage3_golden_fixture_full_pipeline_reproducibility_and_falkordb():
    """Verify full Stage 3 pipeline against the synthetic golden traversal fixture:
    Position -> Bandha -> Preview/Validate -> Extract -> Map -> Compose -> Persist -> Reproduce -> Compare -> FalkorDB.
    """
    fixture_paths = [
        Path("/app/data/fixtures/synthetic/golden_traversal_fixture.json"),
        Path(__file__).resolve().parents[3] / "data" / "fixtures" / "synthetic" / "golden_traversal_fixture.json",
    ]
    fixture_file = next(p for p in fixture_paths if p.exists())
    fixture = json.loads(fixture_file.read_text(encoding="utf-8"))
    assert fixture["fixture_classification"] == "SYNTHETIC_SOFTWARE_TEST_ONLY"
    assert fixture["historical_claim"] is False

    init_res = initialize_stage3_graph_schema()
    assert init_res["schema_version"] == 3

    db = get_session_factory()()
    project_id = str(uuid.uuid4())
    bandha_id = None
    map_set_id = None
    comp_set_id = None
    run_ids: list[str] = []
    try:
        # Build a controlled 3x3 approved matrix version matching the synthetic golden fixture
        proj = Project(id=project_id, owner_id="stage3-test", name="Stage 3 Golden Fixture Test")
        art = Artifact(
            id=str(uuid.uuid4()),
            project_id=project_id,
            filename="synthetic_3x3.png",
            sha256="0" * 64,
            mime_type="image/png",
            file_size=1024,
            storage_uri="s3://sb-originals/test/synthetic.png",
            page_count=1,
            status="COMPLETED",
        )
        page = Page(
            id=str(uuid.uuid4()),
            artifact_id=art.id,
            page_number=1,
            original_uri="s3://sb-derived/test/p1.png",
            width=300,
            height=300,
            status="COMPLETED",
        )
        matrix = Matrix(
            id=str(uuid.uuid4()),
            page_id=page.id,
            matrix_type="SYNTHETIC_TEST_GRID",
            rows=3,
            columns=3,
            active_version=1,
            status="APPROVED",
            validation_status="VALID",
        )
        mv = MatrixVersion(
            id=str(uuid.uuid4()),
            matrix_id=matrix.id,
            version_number=1,
            created_by="stage3-test",
        )
        db.add_all([proj, art, page, matrix, mv])
        db.flush()

        for coord_str, val in fixture["matrix_values_one_based"].items():
            r, c = [int(x) for x in coord_str.split(",")]
            db.add(
                MatrixCell(
                    id=str(uuid.uuid4()),
                    matrix_version_id=mv.id,
                    row_number=r,
                    column_number=c,
                    row_index=r - 1,
                    column_index=c - 1,
                    raw_ocr=val,
                    accepted_value=val,
                    review_status="ACCEPTED",
                    crop_uri=f"s3://sb-derived/test/r{r}c{c}.png",
                )
            )
        db.commit()

        client = TestClient(app)

        # 1. Create Position and verify Position Intelligence
        pos_r = client.post(
            "/api/v1/positions",
            json={"matrix_id": matrix.id, "matrix_version_id": mv.id, "row_no": 1, "col_no": 1, "selection_kind": "SINGLE_CELL"},
        )
        assert pos_r.status_code == 201
        pos_id = pos_r.json()["item"]["id"]

        ins_r = client.get(f"/api/v1/positions/{pos_id}/insights?radius=1")
        assert ins_r.status_code == 200
        assert ins_r.json()["identity"]["accepted_value"] == "1"
        assert ins_r.json()["geometry"]["is_corner"] is True

        # 2. Register synthetic Bandha & Version
        b = client.post(
            "/api/v1/bandhas",
            json={"canonical_name": "Synthetic Serpentine Test", "is_synthetic_test_only": True},
        ).json()["item"]
        bandha_id = b["id"]
        bv = client.post(
            f"/api/v1/bandhas/{bandha_id}/versions",
            json={
                "version": "1.0.0",
                "plugin_name": "synthetic_serpentine",
                "plugin_version": "1.0.0",
                "revisit_policy": "PROHIBITED",
                "coverage_policy": "FULL_MATRIX",
                "review_status": "APPROVED",
            },
        ).json()["item"]

        # 3. Preview path matches golden expected coordinates
        prev = client.post(
            "/api/v1/decode/preview-path",
            json={"matrix_version_id": mv.id, "start_row": 1, "start_col": 1, "bandha_version_id": bv["id"], "params": {}},
        ).json()
        assert prev["coordinates"] == fixture["expected_ordered_coordinates"]
        assert prev["validation"]["valid"] is True

        # 4. Register synthetic MappingSet & Version
        ms = client.post(
            "/api/v1/mappings",
            json={"name": "Synthetic Test Mapping", "is_synthetic_test_only": True},
        ).json()["item"]
        map_set_id = ms["id"]
        map_entries = [
            {"input_value": k, "output_symbol": v["symbol"], "phonetic_value": v["phonetic"], "review_status": "APPROVED"}
            for k, v in fixture["synthetic_mapping"].items()
        ]
        map_v = client.post(
            f"/api/v1/mappings/{map_set_id}/versions",
            json={"version": "1.0.0", "review_status": "APPROVED", "entries": map_entries},
        ).json()["item"]

        # 5. Register synthetic Composition Rule Version
        comp = client.post(
            "/api/v1/composition-rules",
            json={
                "name": "Synthetic Join Rule",
                "version": "1.0.0",
                "review_status": "APPROVED",
                "rules": [{"priority": 10, "input_pattern": "S1S2", "output_replacement": "S1-S2", "review_status": "APPROVED"}],
            },
        ).json()
        comp_set_id = comp["rule_set"]["id"]
        comp_v_id = comp["rule_version"]["id"]

        # 6. Execute DecodeRun
        run_r = client.post(
            "/api/v1/decode/runs",
            json={
                "position_id": pos_id,
                "bandha_version_id": bv["id"],
                "mapping_version_id": map_v["id"],
                "composition_rule_version_id": comp_v_id,
                "allow_synthetic_or_draft": False,
            },
        )
        assert run_r.status_code == 201
        run = run_r.json()["item"]
        run_ids.append(run["id"])

        assert run["output_status"] == "COMPOSED_CANDIDATE_TEXT"
        assert run["decision"] == "MECHANICAL_CANDIDATE_ONLY"
        assert run["extraction_json"]["values"] == fixture["expected_extracted_values"]
        assert run["substitution_json"]["symbol_sequence"] == fixture["expected_symbol_sequence"]
        assert run["output_text"].startswith("S1-S2")

        # 7. Deterministic Reproducibility verification
        repro = client.post(f"/api/v1/decode/runs/{run['id']}/reproduce").json()
        run_ids.append(repro["reproduced_run_id"])
        assert repro["reproducible"] is True
        assert all(repro["checks"].values())

        # 8. Run Comparison endpoint
        cmp = client.get(f"/api/v1/decode/runs/{run['id']}/compare?other_run_id={repro['reproduced_run_id']}").json()
        assert cmp["differences"]["same_integrity_hash"] is True

        # 9. FalkorDB Graph projection query
        gr = client.get(f"/api/v1/decode/runs/{run['id']}/graph").json()
        assert len(gr["cells"]) == 9
        assert gr["cells"][0]["step_index"] == 1
    finally:
        # Clean up synthetic test records from PostgreSQL and FalkorDB
        g = get_graph()
        for rid in run_ids:
            try:
                g.query("MATCH (n:DecodeRun {id: $id}) DETACH DELETE n", params={"id": rid})
            except Exception:
                pass
        # Delete Project first (cascades Positions & DecodeRuns) before deleting RESTRICT-protected rules/bandhas
        proj_obj = db.query(Project).filter(Project.id == project_id).first()
        if proj_obj:
            db.delete(proj_obj)
            db.flush()
        for model, mid in [(CompositionRuleSet, comp_set_id), (MappingSet, map_set_id), (Bandha, bandha_id)]:
            if mid:
                obj = db.query(model).filter(model.id == mid).first()
                if obj:
                    db.delete(obj)
        db.commit()
        db.close()
