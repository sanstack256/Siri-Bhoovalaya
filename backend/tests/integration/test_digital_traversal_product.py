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

    # 1. List native digital numerical Chakra matrices (strictly separated from character views by default)
    res_list = client.get("/api/v1/traversal/matrices")
    assert res_list.status_code == 200
    items = res_list.json()["items"]
    assert len(items) >= 1
    assert all(x["data_layer"] == "NUMERICAL_MATRIX_1_64" for x in items)
    cakra = next((x for x in items if x["matrix_type"] == "CAKRA_NUMERICAL_P2"), items[0])
    assert cakra["rows"] == 27
    assert cakra["columns"] == 27
    assert cakra["active_version"] == 2
    assert cakra["is_immutable_verified"] is True
    assert cakra["stats"]["total_cells"] == 729
    assert cakra["stats"]["verified_cells"] == 729
    assert cakra["stats"]["unresolved_cells"] == 0

    # 1b. Verified v2 numerical Chakra MUST be immutable (PATCH returns 409 Conflict)
    res_grid = client.get(f"/api/v1/traversal/matrices/{cakra['id']}")
    assert res_grid.status_code == 200
    body_grid = res_grid.json()
    assert len(body_grid["cells"]) == 729
    assert body_grid["matrix"]["is_immutable_verified"] is True
    first_cell_id = body_grid["cells"][0]["cell_id"]
    r_mut = client.patch(
        f"/api/v1/traversal/matrices/{cakra['id']}/cells",
        json={
            "reviewer_id": "test-reviewer",
            "corrections": [{"cell_id": first_cell_id, "accepted_value": "99", "review_status": "CORRECTED"}],
        },
    )
    assert r_mut.status_code == 409

    # 1c. v1 (raw OCR) vs v2 (verified p.39) audit diff proves exact OCR corruption corrections
    cell_grid_map = {(c["row"], c["col"]): c for c in body_grid["cells"]}
    assert cell_grid_map[(20, 5)]["value"] == "54-1"
    assert cell_grid_map[(20, 5)]["akshara"] == "ರ"
    assert cell_grid_map[(1, 14)]["value"] == "1"
    assert cell_grid_map[(1, 14)]["akshara"] == "ಅ"
    assert len(body_grid["colour_paths"]) == 8
    r_diff = client.get(f"/api/v1/traversal/matrices/{cakra['id']}/audit-diff")
    assert r_diff.status_code == 200
    diff_body = r_diff.json()
    assert diff_body["total_cells"] == 729
    assert diff_body["corrected_count"] >= 1
    diff_map = {(d["row"], d["col"]): d for d in diff_body["diffs"]}
    assert diff_map[(8, 7)]["v2_verified"] == "53"
    assert diff_map[(11, 17)]["v2_verified"] == "43"

    # 1d. User-controlled COLOUR_PATH_ONLY scope traverses ONLY the selected colour-coded path (not all 729 cells)
    r_green_only = client.post(
        "/api/v1/traversal/execute",
        json={
            "matrix_id": cakra["id"],
            "start_row": 19,
            "start_col": 26,
            "method_id": "CHAKRA_BANDHA",
            "params": {"traversal_scope": "COLOUR_PATH_ONLY", "colour_path_id": "shloka_2s"},
        },
    )
    assert r_green_only.status_code == 200
    d_green = r_green_only.json()
    assert len(d_green["path"]) == 102
    assert d_green["traversal_scope"] == "COLOUR_PATH_ONLY"
    assert d_green["active_colour_path"]["path_id"] == "shloka_2s"
    assert d_green["composed_original_text"].startswith("ಟಣೆಯಕೋಲುಪುಸ್ತಕ")
    assert len(d_green["stitched_clauses"]) >= 3
    assert d_green["stitched_contextual_meaning"] is not None

    # Mid-path click in Red 1S stops strictly at the Red colour boundary (never dumps all 729 cells)
    r_mid = client.post(
        "/api/v1/traversal/execute",
        json={
            "matrix_id": cakra["id"],
            "start_row": 25,
            "start_col": 17,
            "method_id": "CHAKRA_BANDHA",
            "params": {"traversal_scope": "COLOUR_PATH_ONLY", "from_clicked_cell_only": True},
        },
    )
    assert r_mid.status_code == 200
    d_mid = r_mid.json()
    assert len(d_mid["path"]) == 93
    assert d_mid["active_colour_path"]["path_id"] == "shloka_1S"
    assert d_mid["active_colour_path"]["started_mid_path"] is True

    # Custom step count scope respects exact user-chosen N steps
    r_custom = client.post(
        "/api/v1/traversal/execute",
        json={
            "matrix_id": cakra["id"],
            "start_row": 1,
            "start_col": 14,
            "method_id": "CHAKRA_BANDHA",
            "params": {"traversal_scope": "CUSTOM_STEPS", "max_steps": 24},
        },
    )
    assert r_custom.status_code == 200
    d_cust = r_custom.json()
    assert len(d_cust["path"]) == 24
    assert len(d_cust["stitched_clauses"]) >= 1
    assert d_cust["stitched_contextual_meaning"] is not None

    # 3. Documented methods endpoint NEVER leaks synthetic row-major/serpentine/revisit-loop plugins
    res_methods = client.get("/api/v1/traversal/methods")
    assert res_methods.status_code == 200
    method_ids = [m["method_id"] for m in res_methods.json()["methods"]]
    assert "CHAKRA_BANDHA" in method_ids
    assert not any("synthetic" in mid.lower() or "row_major" in mid.lower() or "serpentine" in mid.lower() for mid in method_ids)

    # 4. Execute CHAKRA_BANDHA from verified start (1, 14) -> 729 unique cells with 26 downward transition arrows!
    r1 = client.post(
        "/api/v1/traversal/execute",
        json={"matrix_id": cakra["id"], "start_row": 1, "start_col": 14, "method_id": "CHAKRA_BANDHA"},
    )
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["starting_cell"]["row"] == 1
    assert d1["starting_cell"]["col"] == 14
    assert d1["method"]["rule_status"] == "ESTABLISHED"
    assert len(d1["path"]) == 729
    # Verify exact printed p.43 & p.51 coordinates and downward vertical transition arrows (↓):
    assert [(s["row"], s["col"]) for s in d1["path"][:5]] == [(1, 14), (27, 15), (26, 16), (25, 17), (24, 18)]
    assert (d1["path"][26]["row"], d1["path"][26]["col"]) == (2, 13)
    assert (d1["path"][27]["row"], d1["path"][27]["col"]) == (3, 13)
    assert d1["path"][27]["is_arrow_transition"] is True
    assert d1["path"][27]["edge_type_from_prev"] == "INTERNAL_DOWN_ARROW"
    assert sum(1 for s in d1["path"] if s.get("is_arrow_transition")) == 26
    assert len({(s["row"], s["col"]) for s in d1["path"]}) == 729
    # Verify COMPLETE decoding of all 7 Adhyaya 1 ślokas + Title Colophon with ZERO OCR corruption!
    assert d1["decoding_status"] == "COMPLETE"
    assert d1["composed_original_text"] is not None
    assert d1["composed_original_text"].startswith("ಅಷ್ಟಮಹಾಪ್ರಾತಿಹಾರ್ಯವಯ್ಭವದಿನ್ದ")
    assert "ಜಿನಗೆರಗುವೆನು" in d1["composed_original_text"]
    assert "ಶಕ್ತಿಗೆವರವಾದ" in d1["composed_original_text"]  # proves compound cell (20,5)='54-1' -> ರ!
    assert "ಸಿರಿಭೂವ್ಲಯಸಿಧಾನ್ತದಮ್ನ್ಗಲ್ಪಾಹುಢ್ವು" in d1["composed_original_text"]
    assert "ಌ" not in d1["composed_original_text"]
    assert "ೡ" not in d1["composed_original_text"]
    assert len(d1["character_trace"]) > 250
    assert len(d1["shloka_segments"]) == 8
    # Zero diagnostic placeholders ([?280], [?0], [?83], [?]) and ZERO hard diagnostics on verified v2!
    assert "[?" not in d1["composed_original_text"]
    assert d1["unicode_validation"]["is_valid"] is True
    assert d1["unicode_validation"]["nfc_normalized"] is True
    hard_diags = [d for d in d1["decoding_diagnostics"] if d.get("severity") != "INFO"]
    assert hard_diags == []
    # Section D English Meaning grounded strictly in FalkorDB GraphRAG with all 8 śloka interpretations!
    assert d1["english_meaning"] is not None
    assert "LLM_PROVIDER unset" not in d1["english_meaning"]
    assert "TRANSLATION_PROVIDER_UNAVAILABLE" not in d1["english_meaning"]
    assert len(d1["shloka_interpretations"]) == 8
    assert all(s["match_type"] == "FULL_SHLOKA_WITNESS" and s["english_meaning"] for s in d1["shloka_interpretations"])
    assert len(d1["philosophical_terminology"]) >= 4
    assert len(d1["alternative_interpretations"]) >= 1
    assert len(d1["sources_and_evidence"]) >= 4
    # Verify all 10 Part 6 fields on word-level semantic analysis
    wm0 = d1["word_meanings"][0]
    for req_field in (
        "original_form",
        "normalized_form",
        "candidate_lemma",
        "language",
        "grammatical_role",
        "historical_meaning",
        "contextual_meaning",
        "supporting_source",
        "confidence",
        "alternative_interpretations",
    ):
        assert req_field in wm0, f"Missing Part 6 word field '{req_field}'"

    # 5. Repeatability, legacy CAKRA_BANDHA alias compatibility & deterministic Redis cache hit
    r1_repeat = client.post(
        "/api/v1/traversal/execute",
        json={"matrix_id": cakra["id"], "start_row": 1, "start_col": 14, "method_id": "CAKRA_BANDHA"},
    )
    assert r1_repeat.status_code == 200
    d1_rep = r1_repeat.json()
    assert d1_rep["integrity_hash"] == d1["integrity_hash"]
    assert d1_rep["cache_hit"] is True

    # 6. SHRENI_BANDHA (27 cells) and NAVAMANKA_BANDHA (81 cells) from different starting positions & directions
    r_shreni = client.post(
        "/api/v1/traversal/execute",
        json={"matrix_id": cakra["id"], "start_row": 14, "start_col": 14, "method_id": "SHRENI_BANDHA"},
    )
    assert r_shreni.status_code == 200
    assert len(r_shreni.json()["path"]) == 27

    r_shreni_sw = client.post(
        "/api/v1/traversal/execute",
        json={
            "matrix_id": cakra["id"],
            "start_row": 14,
            "start_col": 14,
            "method_id": "SHRENI_BANDHA",
            "params": {"direction": "SOUTH_WEST"},
        },
    )
    assert r_shreni_sw.status_code == 200
    assert len(r_shreni_sw.json()["path"]) == 27
    assert [(s["row"], s["col"]) for s in r_shreni_sw.json()["path"][:3]] == [(14, 14), (15, 13), (16, 12)]

    r_nav = client.post(
        "/api/v1/traversal/execute",
        json={"matrix_id": cakra["id"], "start_row": 14, "start_col": 14, "method_id": "NAVAMANKA_BANDHA"},
    )
    assert r_nav.status_code == 200
    assert len(r_nav.json()["path"]) == 81

    # 7. Secondary character reference matrix remains preserved when explicitly requested
    res_all = client.get("/api/v1/traversal/matrices?include_character_reference=true")
    assert res_all.status_code == 200
    char_cakra = next((x for x in res_all.json()["items"] if x["matrix_type"] == "CAKRA_CHARACTER_P3"), None)
    if char_cakra:
        assert char_cakra["data_layer"] == "CHARACTER_REFERENCE"
        r_char = client.post(
            "/api/v1/traversal/execute",
            json={"matrix_id": char_cakra["id"], "start_row": 1, "start_col": 14, "method_id": "SHRENI_BANDHA"},
        )
        assert r_char.status_code == 200
        d_char = r_char.json()
        assert len(d_char["path"]) == 27
        assert d_char["composed_original_text"] is not None
        assert len(d_char["composed_original_text"]) > 0

    # 8. Source-accurate colour-coded traversal verification (Adhyaya 1 Puta 1..9)
    r_colors = client.get("/api/v1/traversal/source-colors")
    assert r_colors.status_code == 200
    col_body = r_colors.json()
    assert len(col_body["colors"]) == 10
    assert len(col_body["boundary_markers"]) >= 30
    assert len(d1["path_groups"]) == 8  # 1S, 2s, 3s, 4s, 5s, 6s, 7s, Title
    assert sum(g["cell_count"] for g in d1["path_groups"]) == 729
    assert d1["path_groups"][0]["color_id"] == "SRC_CRIMSON_RED"
    assert d1["path_groups"][0]["source_measured_hex"] == "#824F45"
    assert d1["path_groups"][0]["step_end"] == 96
    assert d1["path"][1]["is_wrap_jump"] is True

    # Verify new symbol-table & specifications endpoints
    r_sym = client.get("/api/v1/traversal/symbol-table")
    assert r_sym.status_code == 200
    sym_entries = {e["numeric_id"]: e for e in r_sym.json()["entries"]}
    assert len(sym_entries) == 64
    assert sym_entries[13]["nfc_form"] == "ಳ್"

    r_spec = client.get("/api/v1/traversal/specifications")
    assert r_spec.status_code == 200
    assert len(r_spec.json()["source_diagrams"]) == 10
    assert len(r_spec.json()["verified_internal_down_arrows"]) == 26

    r_green = client.post(
        "/api/v1/traversal/execute",
        json={"matrix_id": cakra["id"], "start_row": 1, "start_col": 18, "method_id": "SHRENI_BANDHA"},
    )
    assert r_green.status_code == 200
    assert r_green.json()["path_groups"][0]["color_id"] == "SRC_EMERALD_GREEN"
    assert r_green.json()["path_groups"][0]["source_measured_hex"] == "#30654B"

    # 9. Out-of-bounds starting coordinate rejected cleanly
    r_bad = client.post(
        "/api/v1/traversal/execute",
        json={"matrix_id": cakra["id"], "start_row": 28, "start_col": 1, "method_id": "CAKRA_BANDHA"},
    )
    assert r_bad.status_code == 422
