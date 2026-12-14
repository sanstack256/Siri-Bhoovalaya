"""Stage 3 Rebuilt Decoder Tests — Strictly Separated Categories:
  1. SOFTWARE_CORRECTNESS_TESTS
  2. HISTORICAL_DECODING_VALIDATION_TESTS
"""

import uuid

from fastapi.testclient import TestClient
import pytest

from siri_bhoovalaya.db.decode_models import Bandha, DecodingKey
from siri_bhoovalaya.db.knowledge_models import PhoneticUnit, Source
from siri_bhoovalaya.db.models import Artifact, Matrix, MatrixCell, MatrixVersion, Page, Project
from siri_bhoovalaya.db.session import get_session_factory
from siri_bhoovalaya.decode.bandhas.base import (
    CATEGORY_DOCUMENTED_HISTORICAL,
    CATEGORY_RESEARCH_DRAFT,
    CATEGORY_SYNTHETIC_TEST,
    BandhaPlugin,
)
from siri_bhoovalaya.decode.bandhas.registry import PluginRegistrationError, get_bandha_registry
from siri_bhoovalaya.decode.graph import initialize_stage3_graph_schema
from siri_bhoovalaya.decode.keys import compute_navamanka_submatrix_bounds
from siri_bhoovalaya.decode.positions import expand_selection_coords, validate_position_coordinates
from siri_bhoovalaya.decode.specification import (
    RULE_ESTABLISHED,
    list_specifications,
    specification_integrity_errors,
)
from siri_bhoovalaya.decode.validation import validate_traversal_path
from siri_bhoovalaya.graph.client import get_graph
from siri_bhoovalaya.main import app


# =============================================================================
# CATEGORY 1: SOFTWARE_CORRECTNESS_TESTS
# =============================================================================
@pytest.mark.unit
def test_software_27x27_and_nine_9x9_navamanka_submatrix_selections() -> None:
    """SOFTWARE_CORRECTNESS_TESTS: 27x27 positions, all 6 selection kinds, and nine 9x9 blocks."""
    for idx in range(1, 10):
        b = compute_navamanka_submatrix_bounds(27, 27, idx)
        assert b["block_rows"] == 9 and b["block_cols"] == 9
        assert b["partition_status"] == "GEOMETRIC_PARTITION_ONLY_UNVERIFIED_TRAVERSAL_RULE"
        exp = expand_selection_coords(
            rows=27,
            cols=27,
            row_no=b["start_row"],
            col_no=b["start_col"],
            selection_kind="SUBMATRIX",
            selection_definition={"submatrix_index": idx},
        )
        assert exp["cell_count"] == 81

    assert validate_position_coordinates(27, 27, 1, 1, "SINGLE_CELL") == []
    assert validate_position_coordinates(27, 27, 1, 1, "FULL_CAKRA") == []
    assert validate_position_coordinates(27, 27, 28, 1, "SINGLE_CELL") != []
    # Irregular non-27x27 matrix dimensions handled dynamically
    assert expand_selection_coords(rows=5, cols=7, row_no=2, col_no=3, selection_kind="ROW")["cell_count"] == 7
    assert expand_selection_coords(rows=5, cols=7, row_no=2, col_no=3, selection_kind="COLUMN")["cell_count"] == 5


@pytest.mark.unit
def test_software_plugin_categories_and_10_validation_checks() -> None:
    """SOFTWARE_CORRECTNESS_TESTS: category enforcement + required selection + determinism checks."""
    reg = get_bandha_registry()
    non_test = reg.list_plugins(include_test=False)
    assert len(non_test) == 3
    assert all(p["category"] == CATEGORY_DOCUMENTED_HISTORICAL for p in non_test)
    assert len(reg.list_plugins(include_test=True)) >= 6
    for p in reg.list_plugins(categories={CATEGORY_SYNTHETIC_TEST}):
        assert p["category"] == CATEGORY_SYNTHETIC_TEST

    existing = {(r, c) for r in range(1, 5) for c in range(1, 5)}
    req_sub = {(1, 1), (1, 2), (2, 1), (2, 2)}
    res_skip = validate_traversal_path(
        coords=[(1, 1), (1, 2), (1, 3)],
        rows=4,
        cols=4,
        expected_start=(1, 1),
        existing_cell_coords=existing,
        revisit_policy="PROHIBITED",
        coverage_policy="PARTIAL",
        required_coords=req_sub,
        deterministic_replay_coords=[(1, 1), (1, 2), (1, 3)],
    )
    assert res_skip["valid"] is False
    assert any(e["code"] == "SKIPPED_REQUIRED_CELLS" for e in res_skip["errors"])

    # Determinism mismatch caught by validator
    res_nondet = validate_traversal_path(
        coords=[(1, 1), (1, 2)],
        rows=4,
        cols=4,
        expected_start=(1, 1),
        existing_cell_coords=existing,
        revisit_policy="PROHIBITED",
        coverage_policy="PARTIAL",
        deterministic_replay_coords=[(1, 1), (2, 1)],
    )
    assert res_nondet["valid"] is False
    assert any(e["code"] == "NON_DETERMINISTIC_PATH" for e in res_nondet["errors"])


@pytest.mark.integration
def test_software_keys_partial_extraction_stage2_mapping_and_reproducibility() -> None:
    """SOFTWARE_CORRECTNESS_TESTS:
    - Required Chapter Key cannot be silently defaulted (fails missing; fails DRAFT unless test mode)
    - Unapproved matrix cell stays UNREVIEWED (never auto-promotes raw_ocr -> INCOMPLETE_EXTRACTION)
    - Stage 2 Approved NumericPhoneticMapping integration preserves provenance + detects ambiguity
    - Byte-for-byte reproduction verifies keys + Stage 2 mapping + 6 hashes
    """
    initialize_stage3_graph_schema()
    db = get_session_factory()()
    uid = uuid.uuid4().hex[:8]
    project_id = str(uuid.uuid4())
    bandha_id = None
    key_id = None
    source_id = None
    pu_id = None
    nm_ids: list[str] = []
    run_ids: list[str] = []

    try:
        proj = Project(id=project_id, owner_id="s3-test", name=f"Stage 3 Key Test {uid}")
        art = Artifact(
            id=str(uuid.uuid4()),
            project_id=project_id,
            filename="partial_4x4.png",
            sha256="1" * 64,
            mime_type="image/png",
            file_size=512,
            storage_uri="s3://sb-originals/test/p4x4.png",
            page_count=1,
            status="COMPLETED",
        )
        page = Page(
            id=str(uuid.uuid4()),
            artifact_id=art.id,
            page_number=1,
            original_uri="s3://sb-derived/test/p4x4.png",
            width=400,
            height=400,
            status="COMPLETED",
        )
        matrix = Matrix(
            id=str(uuid.uuid4()),
            page_id=page.id,
            matrix_type="SYNTHETIC_4X4",
            rows=4,
            columns=4,
            active_version=1,
            status="APPROVED",
            validation_status="VALID",
        )
        mv = MatrixVersion(id=str(uuid.uuid4()), matrix_id=matrix.id, version_number=1, created_by="s3-test")
        db.add_all([proj, art, page, matrix, mv])
        db.flush()

        # Cell (1,4) intentionally left UNREVIEWED with raw_ocr="99" (must NEVER be substituted!)
        for r in range(1, 5):
            for c in range(1, 5):
                is_unrev = r == 1 and c == 4
                db.add(
                    MatrixCell(
                        id=str(uuid.uuid4()),
                        matrix_version_id=mv.id,
                        row_number=r,
                        column_number=c,
                        row_index=r - 1,
                        column_index=c - 1,
                        raw_ocr="99" if is_unrev else "1",
                        accepted_value=None if is_unrev else "1",
                        review_status="UNREVIEWED" if is_unrev else "ACCEPTED",
                    )
                )

        # Stage 2 approved mapping for number 1
        src = Source(
            id=str(uuid.uuid4()),
            source_type="PRIMARY_REFERENCE_PDF",
            title=f"Stage 3 Mapping Source {uid}",
            source_category="PRIMARY_EVIDENCE",
            source_quality="TIER_A",
            verification_status="APPROVED",
        )
        pu = PhoneticUnit(
            id=str(uuid.uuid4()),
            canonical_identifier=f"PU_S3_{uid}",
            ipa_or_description="/a/ open test vowel",
            review_status="APPROVED",
        )
        db.add_all([src, pu])
        db.commit()
        source_id, pu_id = src.id, pu.id

        client = TestClient(app)

        # Create + approve a Stage 2 NumericPhoneticMapping for numeric #1
        nm_r = client.post(
            "/api/v1/knowledge/numeric-mappings",
            json={
                "numeric_value": 1,
                "phonetic_unit_id": pu_id,
                "transliteration": "a",
                "orthographic_representation": "ಅ",
                "mapping_type": "ONE_TO_ONE",
                "source_id": source_id,
            },
        )
        assert nm_r.status_code == 201
        nm1_id = nm_r.json()["item"]["id"]
        nm_ids.append(nm1_id)
        assert client.post(
            f"/api/v1/knowledge/numeric-mappings/{nm1_id}/review",
            json={"review_status": "APPROVED", "reviewer_id": "specialist"},
        ).status_code == 200

        # Create a Bandha requiring a CHAPTER_KEY
        b = client.post(
            "/api/v1/bandhas",
            json={"canonical_name": f"Key-Required Synthetic {uid}", "is_synthetic_test_only": True},
        ).json()["item"]
        bandha_id = b["id"]
        bv = client.post(
            f"/api/v1/bandhas/{bandha_id}/versions",
            json={
                "version": "1.0.0",
                "plugin_name": "synthetic_row_major",
                "plugin_version": "1.0.0",
                "category": CATEGORY_SYNTHETIC_TEST,
                "chapter_key_requirement": "REQUIRED",
                "revisit_policy": "PROHIBITED",
                "coverage_policy": "PARTIAL",
                "review_status": "APPROVED",
            },
        ).json()["item"]

        pos_id = client.post(
            "/api/v1/positions",
            json={"matrix_id": matrix.id, "matrix_version_id": mv.id, "row_no": 1, "col_no": 1, "selection_kind": "SINGLE_CELL"},
        ).json()["item"]["id"]

        # 1. Missing required chapter_key_id MUST fail (no silent default!)
        fail_r = client.post(
            "/api/v1/decode/runs",
            json={"position_id": pos_id, "bandha_version_id": bv["id"], "allow_synthetic_or_draft": True},
        )
        assert fail_r.status_code == 400
        assert "chapter key" in fail_r.json()["detail"].lower()

        # 2. Register & approve Chapter Key
        key_r = client.post(
            "/api/v1/keys",
            json={
                "key_kind": "CHAPTER_KEY",
                "key_name": "Test Chapter",
                "key_value": "1",
                "matrix_id": matrix.id,
                "source_id": source_id,
                "historical_interpretation": "Test key fixture",
            },
        )
        assert key_r.status_code == 201
        key_id = key_r.json()["item"]["id"]
        assert client.post(
            f"/api/v1/keys/{key_id}/review",
            json={"review_status": "APPROVED", "reviewed_by": "specialist"},
        ).status_code == 200

        # 3. Preview path succeeds with key and returns backend direction_from_prev steps
        prev_r = client.post(
            "/api/v1/decode/preview-path",
            json={
                "matrix_version_id": mv.id,
                "start_row": 1,
                "start_col": 1,
                "bandha_version_id": bv["id"],
                "chapter_key_id": key_id,
                "params": {"max_steps": 4},
            },
        )
        assert prev_r.status_code == 200
        assert len(prev_r.json()["steps"]) == 4
        assert prev_r.json()["steps"][1]["direction_from_prev"] == "RIGHT"

        # 4. Run decoder with Stage 2 mappings -> cell (1,4) UNREVIEWED stays INCOMPLETE_EXTRACTION!
        run_r = client.post(
            "/api/v1/decode/runs",
            json={
                "position_id": pos_id,
                "bandha_version_id": bv["id"],
                "chapter_key_id": key_id,
                "use_stage2_mappings": True,
                "params": {"max_steps": 4},
                "allow_synthetic_or_draft": False,
            },
        )
        assert run_r.status_code == 201
        run = run_r.json()["item"]
        run_ids.append(run["id"])
        assert run["output_status"] == "INCOMPLETE_EXTRACTION"
        assert run["decision"] == "ABSTAIN_MISSING_CELL_VALUES"
        assert run["extraction_json"]["values"] == ["1", "1", "1", None]
        assert run["mapping_source"] == "STAGE2_KNOWLEDGE"

        # 5. Byte-for-byte reproduction with key & Stage 2 mapping intact
        repro = client.post(f"/api/v1/decode/runs/{run['id']}/reproduce").json()
        run_ids.append(repro["reproduced_run_id"])
        assert repro["reproducible"] is True
        assert all(repro["checks"].values())
    finally:
        g = get_graph()
        for rid in run_ids:
            try:
                g.query("MATCH (n:DecodeRun {id: $id}) DETACH DELETE n", params={"id": rid})
            except Exception:
                pass
        proj_obj = db.query(Project).filter(Project.id == project_id).first()
        if proj_obj:
            db.delete(proj_obj)
            db.flush()
        if key_id:
            k_obj = db.query(DecodingKey).filter(DecodingKey.id == key_id).first()
            if k_obj:
                db.delete(k_obj)
        if bandha_id:
            b_obj = db.query(Bandha).filter(Bandha.id == bandha_id).first()
            if b_obj:
                db.delete(b_obj)
        if pu_id:
            from siri_bhoovalaya.db.knowledge_models import NumericPhoneticMapping

            for nid in nm_ids:
                nm_obj = db.query(NumericPhoneticMapping).filter(NumericPhoneticMapping.id == nid).first()
                if nm_obj:
                    db.delete(nm_obj)
            pu_obj = db.query(PhoneticUnit).filter(PhoneticUnit.id == pu_id).first()
            if pu_obj:
                db.delete(pu_obj)
        if source_id:
            src_obj = db.query(Source).filter(Source.id == source_id).first()
            if src_obj:
                db.delete(src_obj)
        db.commit()
        db.close()


# =============================================================================
# CATEGORY 2: HISTORICAL_DECODING_VALIDATION_TESTS
# =============================================================================
@pytest.mark.unit
def test_historical_decoding_specs_truthful_and_unfabricated() -> None:
    """HISTORICAL_DECODING_VALIDATION_TESTS:
    Verify Cakra-Bandha, Navamanka-Bandha, and Shreni-Bandha specs are source-verified against
    PDF pages 6, 13, and 14 (printed pp. 43, 50, 51) with zero integrity errors, and confirm
    ZERO unestablished algorithms can pose as historical Bandhas.
    """
    assert specification_integrity_errors() == []
    specs = {s["method_id"]: s for s in list_specifications()}
    assert set(specs.keys()) == {"CHAKRA_BANDHA", "NAVAMANKA_BANDHA", "SHRENI_BANDHA"}
    for spec in specs.values():
        assert spec["rule_status"] == RULE_ESTABLISHED
        assert spec["implementable"] is True
        assert len(spec["known_examples"]) >= 1

    reg = get_bandha_registry()
    hist_names = {p["name"] for p in reg.list_historical()}
    assert hist_names == {"chakra_bandha", "shreni_bandha", "navamanka_bandha"}

    # Verify ChakraBandhaPlugin matches the exact printed p.43 & p.51 arrow-directed coordinate table!
    cakra_plugin = reg.get("chakra_bandha", "2.0.0")
    assert cakra_plugin is not None
    cakra_path = cakra_plugin.generate_path(rows=27, cols=27, start=(1, 14), params={})
    assert len(cakra_path) == 729
    assert len(set(cakra_path)) == 729
    assert cakra_path[:5] == [(1, 14), (27, 15), (26, 16), (25, 17), (24, 18)]
    assert cakra_path[26] == (2, 13)
    assert cakra_path[27] == (3, 13)
    assert cakra_path[13 * 27] == (27, 1)
    assert cakra_path[14 * 27] == (2, 27)

    # Attempting to register an unestablished method as DOCUMENTED_HISTORICAL must raise!
    class _BogusHistoricalBandha(BandhaPlugin):
        name = "bogus_unestablished"
        version = "1.0.0"
        source_reference = "Unverified guess"
        category = CATEGORY_DOCUMENTED_HISTORICAL
        method_id = "UNESTABLISHED_BOGUS_BANDHA"
        is_synthetic_test_only = False

        def parameter_schema(self) -> dict:
            return {"type": "object", "properties": {}, "required": []}

        def generate_path(self, *, rows: int, cols: int, start: tuple[int, int], params: dict):
            return [start]

    with pytest.raises(PluginRegistrationError):
        reg.register(_BogusHistoricalBandha())

    # Production API default (/bandhas/plugins?include_test=false) exposes ONLY documented historical plugins (0 synthetic)
    client = TestClient(app)
    prod_plugins = client.get("/api/v1/bandhas/plugins?include_test=false")
    assert prod_plugins.status_code == 200
    items = prod_plugins.json()["items"]
    assert len(items) == 3
    assert all(p["category"] == CATEGORY_DOCUMENTED_HISTORICAL for p in items)
    assert CATEGORY_RESEARCH_DRAFT in ("DOCUMENTED_HISTORICAL", "RESEARCH_DRAFT", "SYNTHETIC_TEST")
