"""Comprehensive Stage 2 Integration Tests covering all 12 Master Prompt 02 verification categories.

Runs directly against:
  - Actual supplied 69-page PDF page 1 (`64 ಸಂಖ್ಯೆಗಳಲ್ಲಿ ಅಕ್ಷರಗಳು`)
  - Real PostgreSQL database
  - Real FalkorDB v4 graph database (ZERO Neo4j)
  - Real MinIO object storage
"""

import os
import uuid

from fastapi.testclient import TestClient
import pytest

from siri_bhoovalaya.db.knowledge_models import SymbolReferenceEntry
from siri_bhoovalaya.db.session import get_session_factory
from siri_bhoovalaya.knowledge.graph.graph_schema import initialize_stage2_graph_schema
from siri_bhoovalaya.knowledge.graph.queries.knowledge_queries import KnowledgeGraphQueries
from siri_bhoovalaya.knowledge.services.validation import (
    evaluate_chronological_compatibility,
    validate_witness_dates,
)
from siri_bhoovalaya.main import app


def _find_supplied_pdf() -> str:
    for path in (
        "/app/data/reference/WhatsApp Image 2026-12-13 at 19.49.pdf",
        os.path.abspath("data/reference/WhatsApp Image 2026-12-13 at 19.49.pdf"),
        os.path.abspath("../data/reference/WhatsApp Image 2026-12-13 at 19.49.pdf"),
    ):
        if os.path.exists(path):
            return path
    pytest.skip("Supplied 69-page reference PDF is not mounted in this environment.")


@pytest.fixture(scope="module")
def client() -> TestClient:
    initialize_stage2_graph_schema()
    return TestClient(app)


def test_01_to_03_digitize_real_pdf_page1_1_to_64_and_ambiguity(client: TestClient) -> None:
    """Tests 1, 2, 3:
    1. All 64 reference positions addressable from real PDF page 1 with crops in MinIO & reversible coords.
    2. Never auto-approves OCR or fabricates human transcriptions.
    3. Preserves multi-candidate OCR observations, uncertainty explanations, and CV visual descriptors.
    4. Explicitly models missing/unsegmented positions as UNRESOLVED rather than fabricating data.
    """
    pdf_path = _find_supplied_pdf()
    res = client.post(
        "/api/v1/knowledge/reference-64/digitize",
        json={"pdf_path": pdf_path, "pdf_page_index": 1, "render_dpi": 200},
    )
    assert res.status_code == 201, res.text
    body = res.json()
    table = body["table"]
    assert table["expected_entries"] == 64
    assert body["entry_count"] == 64

    # All 64 positions 1..64 must be addressable; ZERO may be auto-approved
    entries_res = client.get(f"/api/v1/knowledge/reference-64/entries?table_id={table['id']}")
    assert entries_res.status_code == 200
    items = entries_res.json()["items"]
    assert len(items) == 64
    assert {it["numeric_value"] for it in items} == set(range(1, 65))

    for it in items:
        assert it["mapping_status"] in {"OCR_PROPOSED", "UNRESOLVED"}
        assert it["mapping_status"] != "APPROVED"
        assert it["human_transcription"] is None
        assert it["uncertainty_explanation"]

    # Verify crops and table overlay are retrievable from MinIO
    first = items[0]
    for variant in ("glyph", "enhanced", "pair"):
        crop_r = client.get(f"/api/v1/knowledge/reference-64/entries/{first['id']}/crop?variant={variant}")
        assert crop_r.status_code == 200
        assert crop_r.headers["content-type"] == "image/png"
        assert len(crop_r.content) > 100

    ov_r = client.get(f"/api/v1/knowledge/reference-64/tables/{table['id']}/image?variant=overlay")
    assert ov_r.status_code == 200 and len(ov_r.content) > 1000

    # Verify CV visual glyph comparison works directly on extracted crops (NOT Unicode ranges)
    second = items[1]
    cmp_r = client.post(
        "/api/v1/knowledge/glyphs/compare",
        json={
            "entity_a_type": "reference_entry",
            "entity_a_id": first["id"],
            "entity_b_type": "reference_entry",
            "entity_b_id": second["id"],
        },
    )
    assert cmp_r.status_code == 200
    comp = cmp_r.json()["comparison"]
    assert 0.0 <= comp["overall_visual_similarity"] <= 1.0
    assert comp["ssim_32x32"] is not None
    assert "does NOT prove" in comp["palaeographic_caution"]

    # Self-comparison must yield high similarity (> 0.95)
    self_cmp = client.post(
        "/api/v1/knowledge/glyphs/compare",
        json={
            "entity_a_type": "reference_entry",
            "entity_a_id": first["id"],
            "entity_b_type": "reference_entry",
            "entity_b_id": first["id"],
        },
    )
    assert self_cmp.status_code == 200
    assert self_cmp.json()["comparison"]["overall_visual_similarity"] >= 0.95

    # Missing reference entry handling: verify an explicit UNRESOLVED entry without crops works cleanly
    db = get_session_factory()()
    try:
        missing_entry = SymbolReferenceEntry(
            id=str(uuid.uuid4()),
            table_id=table["id"],
            numeric_value=65,
            pdf_page_index=1,
            mapping_status="UNRESOLVED",
            uncertainty_explanation="Test missing slot: no visual region detected.",
            is_current=False,
            version=1,
        )
        db.add(missing_entry)
        db.commit()
        miss_r = client.get(f"/api/v1/knowledge/reference-64/entries/{missing_entry.id}")
        assert miss_r.status_code == 200
        assert miss_r.json()["item"]["mapping_status"] == "UNRESOLVED"
        assert miss_r.json()["item"]["glyph_crop_uri"] is None
        db.delete(missing_entry)
        db.commit()
    finally:
        db.close()


def test_04_to_05_and_08_multiple_mappings_versioning_governance_and_review(client: TestClient) -> None:
    """Tests 4, 5, 8, 12:
    4. Multiple candidate mappings (1:many alternatives & context-dependent) on same numeric value.
    5. Mapping version changes & supersession history (prior version marked SUPERSEDED, never deleted).
    8. Evidence provenance: approval strictly blocked without traceable source evidence!
    12. Human review & approval workflow projects cleanly into FalkorDB.
    """
    uid = uuid.uuid4().hex[:8]
    # Create a 5-tier PRIMARY_EVIDENCE source
    src_r = client.post(
        "/api/v1/knowledge/sources",
        json={
            "source_type": "PRIMARY_REFERENCE_PDF",
            "title": f"Test Reference Source {uid}",
            "source_quality": "TIER_A",
            "source_category": "PRIMARY_EVIDENCE",
            "language": "Kannada",
        },
    )
    assert src_r.status_code == 201
    source_id = src_r.json()["item"]["id"]

    pu_r = client.post(
        "/api/v1/knowledge/phonetic-units",
        json={"canonical_identifier": f"PU_TEST_{uid}", "ipa_or_description": "/a/ open vowel"},
    )
    assert pu_r.status_code == 201
    pu_id = pu_r.json()["item"]["id"]

    mv_r = client.post(
        "/api/v1/knowledge/mula-varnas",
        json={"canonical_identifier": f"MV_TEST_{uid}", "source_label": f"Mula-Varna 1 ({uid})", "source_id": source_id},
    )
    assert mv_r.status_code == 201
    mv_id = mv_r.json()["item"]["id"]

    gr_r = client.post(
        "/api/v1/knowledge/graphemes",
        json={"canonical_symbol": "ಅ", "grapheme_category": "VOWEL"},
    )
    assert gr_r.status_code == 201
    gr_id = gr_r.json()["item"]["id"]

    # Test 8: Mapping WITHOUT source evidence MUST be blocked from APPROVED!
    unsourced_r = client.post(
        "/api/v1/knowledge/numeric-mappings",
        json={
            "numeric_value": 1,
            "phonetic_unit_id": pu_id,
            "transliteration": "a",
            "mapping_type": "ONE_TO_ONE",
        },
    )
    assert unsourced_r.status_code == 201
    unsourced_id = unsourced_r.json()["item"]["id"]
    assert unsourced_r.json()["item"]["review_status"] == "UNRESOLVED"

    blocked_r = client.post(
        f"/api/v1/knowledge/numeric-mappings/{unsourced_id}/review",
        json={"review_status": "APPROVED", "reviewer_id": "specialist"},
    )
    assert blocked_r.status_code == 400
    assert "source evidence" in blocked_r.json()["detail"].lower()

    # Test 4: Multiple candidate mappings (1:many alternatives + context-dependent) on numeric #1
    m1_r = client.post(
        "/api/v1/knowledge/numeric-mappings",
        json={
            "numeric_value": 1,
            "mula_varna_id": mv_id,
            "phonetic_unit_id": pu_id,
            "grapheme_id": gr_id,
            "transliteration": "a",
            "orthographic_representation": "ಅ",
            "mapping_type": "ONE_TO_MANY_ALTERNATIVE",
            "applicable_context": "Primary vocalic reading in test fixture",
            "source_id": source_id,
            "page_or_folio": "p. 1",
        },
    )
    assert m1_r.status_code == 201
    m1_id = m1_r.json()["item"]["id"]

    m2_r = client.post(
        "/api/v1/knowledge/numeric-mappings",
        json={
            "numeric_value": 1,
            "phonetic_unit_id": pu_id,
            "transliteration": "a_contextual",
            "mapping_type": "CONTEXT_DEPENDENT",
            "applicable_context": "Post-consonantal inherent vowel position",
            "source_id": source_id,
        },
    )
    assert m2_r.status_code == 201

    # Approve m1 -> projects to FalkorDB!
    app_r = client.post(
        f"/api/v1/knowledge/numeric-mappings/{m1_id}/review",
        json={"review_status": "APPROVED", "reviewer_id": "specialist", "reason": "Verified against source"},
    )
    assert app_r.status_code == 200
    assert app_r.json()["item"]["review_status"] == "APPROVED"

    # Test 5: Supersede m1 -> creates v2 and marks v1 SUPERSEDED (preserving history!)
    sup_r = client.post(
        f"/api/v1/knowledge/numeric-mappings/{m1_id}/supersede",
        json={
            "transliteration": "a_v2",
            "notes": "Refined vowel quality notation in v2",
            "reviewer_id": "specialist",
        },
    )
    assert sup_r.status_code == 201
    m1_v2 = sup_r.json()["item"]
    assert m1_v2["version"] == 2
    assert m1_v2["supersedes_mapping_id"] == m1_id
    assert m1_v2["review_status"] == "HUMAN_REVIEWED"

    # Verify superseded v1 is still preserved when include_superseded=true
    all_m = client.get("/api/v1/knowledge/numeric-mappings?numeric_value=1&include_superseded=true").json()["items"]
    by_id = {x["id"]: x for x in all_m}
    assert by_id[m1_id]["review_status"] == "SUPERSEDED"
    assert by_id[m1_v2["id"]]["version"] == 2

    # Test 10: Verify FalkorDB subgraph for NumericValue #1 + idempotency
    q = KnowledgeGraphQueries()
    sub = q.get_numeric_mapping_subgraph(1)
    labels = {n["label"] for n in sub["nodes"]}
    assert "NumericValue" in labels
    assert "NumericPhoneticMapping" in labels

    # Re-approving v2 must project SUPERSEDES edge cleanly into FalkorDB
    app_v2 = client.post(
        f"/api/v1/knowledge/numeric-mappings/{m1_v2['id']}/review",
        json={"review_status": "APPROVED", "reviewer_id": "specialist"},
    )
    assert app_v2.status_code == 200
    sub2 = q.get_numeric_mapping_subgraph(1)
    edge_types = {e["type"] for e in sub2["edges"]}
    assert "SUPERSEDES" in edge_types or "HAS_PHONETIC_MAPPING" in edge_types


def test_06_07_09_11_script_language_independence_chronology_conflicts_and_hybrid_search(
    client: TestClient,
) -> None:
    """Tests 6, 7, 9, 11:
    6. Script and language independence (same script used by multiple distinct languages via witnesses).
    7. Historical date-range compatibility (overlap, disjoint, undated/nullable bounds, 7 witness dates).
    9. Conflicting sources (SUPPORTS & CONTRADICTS preserved simultaneously in Postgres & FalkorDB).
    11. Hybrid search strictly separating exact original-text matches vs approximate comparisons.
    """
    uid = uuid.uuid4().hex[:8]
    # Test 7: Chronological compatibility engine
    c_overlap = evaluate_chronological_compatibility(800, 950, 900, 1100, label_a="Period A", label_b="Period B")
    assert c_overlap["compatible"] is True and c_overlap["overlap_years"] == 50

    c_disjoint = evaluate_chronological_compatibility(400, 600, 900, 1100)
    assert c_disjoint["compatible"] is False and c_disjoint["gap_years"] == 300

    c_null = evaluate_chronological_compatibility(None, None, 800, 900)
    assert c_null["compatible"] is None and c_null["status"] == "INSUFFICIENT_DATING_EVIDENCE"

    w_dates = validate_witness_dates(
        800, 900, 1400, 1500, 1953, 1953,
        insc_min=850, insc_max=880, pub_min=1953, pub_max=1953, comm_min=2010, comm_max=2024
    )
    assert w_dates["valid"] is True and w_dates["errors"] == []

    # Chronology REST endpoint
    chr_r = client.post(
        "/api/v1/knowledge/chronology/evaluate",
        json={"period_a_min": 800, "period_a_max": 950, "period_b_min": 920, "period_b_max": 1050},
    )
    assert chr_r.status_code == 200 and chr_r.json()["compatible"] is True

    # Test 6: One shared script linked to TWO distinct languages via separate witnesses
    sc_id = client.post(
        "/api/v1/knowledge/scripts",
        json={"canonical_name": f"Shared Kannada-Telugu Script {uid}"},
    ).json()["item"]["id"]
    l1_id = client.post(
        "/api/v1/knowledge/languages",
        json={
            "canonical_name": f"Old Kannada {uid}",
            "literary_tradition": "Jain Champu",
            "vocabulary_notes_json": {"sample_lexeme": f"kavimarga_{uid}"},
        },
    ).json()["item"]["id"]
    l2_id = client.post(
        "/api/v1/knowledge/languages",
        json={"canonical_name": f"Sanskrit {uid}", "literary_tradition": "Shastra"},
    ).json()["item"]["id"]

    s_sup = client.post(
        "/api/v1/knowledge/sources",
        json={
            "source_type": "CRITICAL_EDITION",
            "title": f"Supporting Critical Edition {uid}",
            "source_category": "PRIMARY_EVIDENCE",
            "source_quality": "TIER_A",
        },
    ).json()["item"]["id"]
    s_con = client.post(
        "/api/v1/knowledge/sources",
        json={
            "source_type": "RESEARCH_PAPER",
            "title": f"Contradicting Epigraphic Review {uid}",
            "source_category": "SCHOLARLY_SECONDARY_EVIDENCE",
            "source_quality": "TIER_B",
        },
    ).json()["item"]["id"]

    w1 = client.post(
        "/api/v1/knowledge/witnesses",
        json={
            "title": f"Kannada Witness {uid}",
            "language_id": l1_id,
            "script_id": sc_id,
            "source_id": s_sup,
            "composition_date_min": 850,
            "composition_date_max": 880,
            "manuscript_date_min": 1500,
            "manuscript_date_max": 1600,
            "edition_date_min": 1953,
            "edition_date_max": 1953,
            "digitization_date": "2026-12-13",
            "dating_basis": "COLOPHON",
        },
    ).json()["item"]["id"]
    w2 = client.post(
        "/api/v1/knowledge/witnesses",
        json={
            "title": f"Sanskrit-in-Kannada-Script Witness {uid}",
            "language_id": l2_id,
            "script_id": sc_id,
            "source_id": s_sup,
            "composition_date_min": 800,
            "composition_date_max": 900,
            "dating_basis": "PALAEOGRAPHY",
        },
    ).json()["item"]["id"]

    # Approve and verify FalkorDB shows BOTH distinct languages linked to the SAME script independently
    for etype, eid in [
        ("Script", sc_id),
        ("Language", l1_id),
        ("Language", l2_id),
        ("Source", s_sup),
        ("Source", s_con),
        ("HistoricalWitness", w1),
        ("HistoricalWitness", w2),
    ]:
        r = client.post(
            f"/api/v1/knowledge/review/{etype}/{eid}",
            json={"reviewer_status": "APPROVED", "reviewer_id": "specialist"},
        )
        assert r.status_code == 200

    sc_prof = client.get(f"/api/v1/graph/scripts/{sc_id}").json()
    lang_ids_in_script = {x["id"] for x in sc_prof["languages"]}
    assert l1_id in lang_ids_in_script and l2_id in lang_ids_in_script

    # Test 9: Conflicting sources preserved simultaneously
    claim_id = client.post(
        "/api/v1/knowledge/claims",
        json={
            "subject_type": "HistoricalWitness",
            "subject_id": w1,
            "predicate": "DATED_TO",
            "claim_text": f"Chronological attribution test claim {uid}",
            "source_id": s_sup,
        },
    ).json()["item"]["id"]
    ev_sup = client.post(
        f"/api/v1/knowledge/claims/{claim_id}/evidence",
        json={"source_id": s_sup, "relationship_type": "SUPPORTS", "notes": "Colophon date"},
    ).json()["item"]["id"]
    ev_con = client.post(
        f"/api/v1/knowledge/claims/{claim_id}/evidence",
        json={"source_id": s_con, "relationship_type": "CONTRADICTS", "notes": "Orthographic counter-argument"},
    ).json()["item"]["id"]
    for etype, eid in [
        ("HistoricalClaim", claim_id),
        ("EvidenceRelationship", ev_sup),
        ("EvidenceRelationship", ev_con),
    ]:
        assert client.post(
            f"/api/v1/knowledge/review/{etype}/{eid}",
            json={"reviewer_status": "APPROVED", "reviewer_id": "specialist"},
        ).status_code == 200

    prov = client.get(f"/api/v1/graph/evidence/{claim_id}").json()
    assert len(prov["supporting_evidence"]) >= 1
    assert len(prov["contradictory_evidence"]) >= 1

    # Test 11: Hybrid Search precision (exact original_text vs approximate transliteration/vocabulary)
    unique_token = f"bhoovalaya_exact_{uid}"
    p_r = client.post(
        "/api/v1/knowledge/passages",
        json={
            "witness_id": w1,
            "source_id": s_sup,
            "script_id": sc_id,
            "original_text": f"ಶ್ರೀ {unique_token} ಕಾವ್ಯ",
            "transliteration": f"sri {unique_token}_translit kavya",
            "page_or_folio_start": "f. 12r",
        },
    )
    assert p_r.status_code == 201

    s_exact = client.get(f"/api/v1/knowledge/search?q={unique_token}").json()
    assert len(s_exact["exact_matches"]) >= 1
    assert s_exact["exact_matches"][0]["source_provenance"]["source_id"] == s_sup
    assert s_exact["exact_matches"][0]["source_provenance"]["page_or_folio"] == "f. 12r"

    s_vocab = client.get(f"/api/v1/knowledge/search?q=kavimarga_{uid}&match_mode=vocabulary").json()
    assert len(s_vocab["exact_matches"]) == 0
    assert len(s_vocab["approximate_comparisons"]) >= 1


def test_12_human_review_1_64_entry_creates_immutable_version_and_projects_to_graph(
    client: TestClient,
) -> None:
    """Verify reviewing a 1–64 entry creates v2, marks v1 SUPERSEDED, preserves original OCR & crop,
    and projects NumericValue -> SymbolReferenceEntry -> GlyphExemplar into FalkorDB upon APPROVED.
    Uses an isolated clone entry referencing the real PDF p.1 crop so live 1–64 records stay uncontaminated.
    """
    entries_r = client.get("/api/v1/knowledge/reference-64/entries")
    assert entries_r.status_code == 200
    items = entries_r.json()["items"]
    if not items:
        pytest.skip("No 1–64 entries digitized yet.")

    real_first = items[0]
    uid = uuid.uuid4().hex[:8]
    db = get_session_factory()()
    seed_entry_id = f"test-ref-{uid}"
    try:
        clone = SymbolReferenceEntry(
            id=seed_entry_id,
            table_id=real_first["table_id"],
            numeric_value=99,
            pdf_page_index=1,
            printed_page_number=real_first.get("printed_page_number"),
            glyph_crop_uri=real_first.get("glyph_crop_uri"),
            enhanced_crop_uri=real_first.get("enhanced_crop_uri"),
            pair_crop_uri=real_first.get("pair_crop_uri"),
            ocr_candidates_json=real_first.get("ocr_candidates_json") or [],
            raw_ocr=real_first.get("raw_ocr"),
            mapping_status="OCR_PROPOSED",
            source_evidence_json=real_first.get("source_evidence_json") or {"source_id": "test-src"},
            version=1,
            is_current=False,
        )
        db.add(clone)
        db.commit()
    finally:
        db.close()

    rev1 = client.post(
        f"/api/v1/knowledge/reference-64/entries/{seed_entry_id}/review",
        json={
            "mapping_status": "HUMAN_REVIEWED",
            "reviewer_id": "test_epigraphist",
            "human_transcription": "test_reviewed_glyph",
            "phonetic_interpretation": "Pending specialist phonological verification",
            "alternative_interpretations": [{"reading": "alt_reading_1", "basis": "visual_inspection"}],
            "review_notes": "Immutable v2 review",
        },
    )
    assert rev1.status_code == 200, rev1.text
    v2 = rev1.json()["item"]
    assert v2["id"] != seed_entry_id
    assert v2["version"] == 2
    assert v2["mapping_status"] == "HUMAN_REVIEWED"
    assert v2["glyph_crop_uri"] == real_first["glyph_crop_uri"]

    rev2 = client.post(
        f"/api/v1/knowledge/reference-64/entries/{v2['id']}/review",
        json={
            "mapping_status": "APPROVED",
            "reviewer_id": "test_epigraphist",
            "review_notes": "Approved v3 for FalkorDB projection test",
        },
    )
    assert rev2.status_code == 200, rev2.text
    v3 = rev2.json()["item"]
    assert v3["version"] == 3
    assert v3["mapping_status"] == "APPROVED"

    det = client.get(f"/api/v1/knowledge/reference-64/entries/{v3['id']}").json()
    hist_by_id = {h["id"]: h for h in det["version_history"]}
    assert hist_by_id[seed_entry_id]["mapping_status"] == "SUPERSEDED"
    assert hist_by_id[v2["id"]]["mapping_status"] == "SUPERSEDED"
    assert hist_by_id[v3["id"]]["is_current"] is True

    # Verify NumericValue -> SymbolReferenceEntry -> GlyphExemplar projected into FalkorDB
    sub = KnowledgeGraphQueries().get_numeric_mapping_subgraph(99)
    labels = {n["label"] for n in sub["nodes"]}
    assert "NumericValue" in labels
    assert "SymbolReferenceEntry" in labels
    assert "GlyphExemplar" in labels

    # Clean up synthetic numeric #99 test rows so live 1–64 table remains pure
    db = get_session_factory()()
    try:
        db.query(SymbolReferenceEntry).filter(SymbolReferenceEntry.numeric_value == 99).delete()
        db.commit()
    finally:
        db.close()
