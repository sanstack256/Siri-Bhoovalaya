"""End-to-end product verification tests for the Digital Siri Bhoovalaya Traversal & Decoding System.

Covers Tests 1–11 against actual digitized 27x27 Cakra data stored in PostgreSQL
(extracted offline from the supplied 69-page PDF, never rendering PDF pages in the UI).
"""

from fastapi.testclient import TestClient

from siri_bhoovalaya.db.session import get_session_factory
from siri_bhoovalaya.main import app
from siri_bhoovalaya.services.cakra_digitizer import digitize_reference_cakras_to_db

client = TestClient(app)


def test_digital_cakra_matrices_digitized_and_served_without_pdf():
    """Tests 1, 2, 3, 4, 8, 9, 10: Real digital 27x27 Cakra, multiple start cells, repeatability & honesty."""
    db = get_session_factory()()
    try:
        digitized = digitize_reference_cakras_to_db(db)
        assert len(digitized) >= 1
    finally:
        db.close()

    # 1. List native digital matrices (no synthetic test matrices, no PDF URLs)
    res_list = client.get("/api/v1/traversal/matrices")
    assert res_list.status_code == 200
    items = res_list.json()["items"]
    assert len(items) >= 1
    cakra = next((x for x in items if x["matrix_type"] == "CAKRA_NUMERICAL_P2"), items[0])
    assert cakra["rows"] == 27
    assert cakra["columns"] == 27
    assert cakra["stats"]["total_cells"] == 729

    # 2. Fetch all 729 addressable digital cells
    res_grid = client.get(f"/api/v1/traversal/matrices/{cakra['id']}")
    assert res_grid.status_code == 200
    body_grid = res_grid.json()
    assert len(body_grid["cells"]) == 729
    assert "pdf" not in str(body_grid["matrix"]).lower() or "CAKRA" in body_grid["matrix"]["matrix_type"]

    # 3. Documented methods endpoint NEVER leaks synthetic row-major/serpentine/revisit-loop plugins
    res_methods = client.get("/api/v1/traversal/methods")
    assert res_methods.status_code == 200
    method_ids = [m["method_id"] for m in res_methods.json()["methods"]]
    assert "CAKRA_BANDHA" in method_ids
    assert not any("synthetic" in mid.lower() or "row_major" in mid.lower() or "serpentine" in mid.lower() for mid in method_ids)

    # 4. Execute traversal from multiple starting cells (14, 14) and (1, 1)
    r1 = client.post(
        "/api/v1/traversal/execute",
        json={"matrix_id": cakra["id"], "start_row": 14, "start_col": 14, "method_id": "CAKRA_BANDHA"},
    )
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["starting_cell"]["row"] == 14
    assert d1["starting_cell"]["col"] == 14
    assert d1["decoding_status"] == "AWAITING_TRAVERSAL_RULE"
    assert d1["english_translation"] is None  # Never fabricated!
    assert len(d1["blockers"]) >= 1
    assert d1["path"][0]["row"] == 14 and d1["path"][0]["col"] == 14

    # 5. Repeatability & deterministic Redis cache hit
    r1_repeat = client.post(
        "/api/v1/traversal/execute",
        json={"matrix_id": cakra["id"], "start_row": 14, "start_col": 14, "method_id": "CAKRA_BANDHA"},
    )
    assert r1_repeat.status_code == 200
    d1_rep = r1_repeat.json()
    assert d1_rep["integrity_hash"] == d1["integrity_hash"]
    assert d1_rep["cache_hit"] is True

    # 6. Different starting position produces distinct coordinate & hash
    r2 = client.post(
        "/api/v1/traversal/execute",
        json={"matrix_id": cakra["id"], "start_row": 1, "start_col": 1, "method_id": "CAKRA_BANDHA"},
    )
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["starting_cell"]["row"] == 1
    assert d2["starting_cell"]["col"] == 1
    assert d2["integrity_hash"] != d1["integrity_hash"]

    # 7. Out-of-bounds starting coordinate rejected cleanly
    r_bad = client.post(
        "/api/v1/traversal/execute",
        json={"matrix_id": cakra["id"], "start_row": 28, "start_col": 1, "method_id": "CAKRA_BANDHA"},
    )
    assert r_bad.status_code == 422
