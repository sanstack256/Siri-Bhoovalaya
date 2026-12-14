"""Comprehensive Acceptance Tests (Criteria 1–15) for Siri Bhoovalaya Intelligence Layer,
Cross-Bandha Analysis, Cross-Shloka Discovery, Intelligence Memory & FalkorDB Obsidian Knowledge Graph.

Uses actual verified Siri Bhoovalaya data (Adhyaya 1 Puta 1 immutable Chakra v2, 64 Mūla Varṇas,
verified Bandhas, and authenticated FalkorDB GraphRAG historical corpus). Never fabricates findings.
"""

from __future__ import annotations

import time
from fastapi.testclient import TestClient
import pytest

from siri_bhoovalaya.intelligence.bandha_analysis import build_bandha_profile, compare_bandha_profiles
from siri_bhoovalaya.intelligence.phonetic_analysis import normalize_numeric_sequence_to_phonetic
from siri_bhoovalaya.intelligence.scoring import (
    longest_common_contiguous_subsequences,
    ngram_dice_similarity,
    normalized_lcs_ratio,
)
from siri_bhoovalaya.intelligence.shloka_analysis import VerifiedShlokaRecord, compare_shloka_pair
from siri_bhoovalaya.main import app

client = TestClient(app)


@pytest.mark.unit
def test_criteria_1_to_6_deterministic_sequences_bandhas_shlokas_and_phonetics():
    """Criteria 1, 2, 3, 4, 6: Identical numerical sequences, distinct traversal paths, explainable Bandha comparison,
    repeated śloka detection, and 64-symbol phonetic normalization."""
    # Criterion 1: Two identical numerical sequences score 1.0 exactly
    seq = [1, 58, 38, 1, 52, 1, 60, 2, 48, 54, 2, 43, 4]
    assert ngram_dice_similarity(seq, list(seq), n=3) == 1.0
    assert normalized_lcs_ratio(seq, list(seq)) == 1.0
    sub = longest_common_contiguous_subsequences(seq, list(seq), min_len=4)
    assert len(sub) == 1 and sub[0]["length"] == len(seq)

    # Criterion 2 & 3: Similar vs non-identical traversal paths are cleanly distinguished & explainable
    grid = {(r, c): [((r + c) % 64) + 1] for r in range(1, 28) for c in range(1, 28)}
    steps_a = [{"row": 1, "col": c, "edge_type_from_prev": "STEP", "is_arrow_transition": False, "is_toroidal_wrap": False} for c in range(1, 15)]
    steps_b = [{"row": 1, "col": c, "edge_type_from_prev": "STEP", "is_arrow_transition": False, "is_toroidal_wrap": False} for c in range(1, 8)]
    steps_c = [{"row": r, "col": 1, "edge_type_from_prev": "STEP", "is_arrow_transition": False, "is_toroidal_wrap": False} for r in range(1, 15)]

    prof_a = build_bandha_profile(
        profile_id="tp:a", bandha_id="CHAKRA_BANDHA", bandha_name="Chakra Bandha", puta_id="puta:1",
        chakra_id="chakra:1", matrix_version_id="v2", direction="NORTH_EAST",
        directed_steps=steps_a, numeric_grid=grid, rows=27, cols=27, source_provenance="test",
    )
    prof_b = build_bandha_profile(
        profile_id="tp:b", bandha_id="SHRENI_BANDHA", bandha_name="Shreni Bandha", puta_id="puta:1",
        chakra_id="chakra:1", matrix_version_id="v2", direction="NORTH_EAST",
        directed_steps=steps_b, numeric_grid=grid, rows=27, cols=27, source_provenance="test",
    )
    prof_c = build_bandha_profile(
        profile_id="tp:c", bandha_id="NAVAMANKA_BANDHA", bandha_name="Navamanka Bandha", puta_id="puta:1",
        chakra_id="chakra:1", matrix_version_id="v2", direction="SOUTH_EAST",
        directed_steps=steps_c, numeric_grid=grid, rows=27, cols=27, source_provenance="test",
    )

    cmp_ab = compare_bandha_profiles(prof_a, prof_b, source_content_hash="h1")
    cmp_ac = compare_bandha_profiles(prof_a, prof_c, source_content_hash="h1")
    assert cmp_ab["algorithmic_relationship"] == "EXACT_SUBPATH_CONTAINMENT"
    assert cmp_ab["similarity"]["subpath_containment"] == 1.0
    assert cmp_ab["similarity"]["path"] > cmp_ac["similarity"]["path"]
    assert cmp_ab["similarity"]["direction"] > cmp_ac["similarity"]["direction"]
    assert len(cmp_ab["matching_coordinate_subpaths"]) >= 1
    assert "Mathematical similarity" in cmp_ab["explanation"]

    # Criterion 6: Phonetic normalization respects verified 64 Mūla Varṇa table (incl. #13 = ಳ್)
    phon = normalize_numeric_sequence_to_phonetic([48, 17, 13, 45, 1])  # ಪೇಳ್ದ
    assert phon["mula_varna_sequence"] == ["ಪ್", "ಏ", "ಳ್", "ದ್", "ಅ"]
    assert phon["normalized_phonetic_tokens"] == ["p", "ē", "ḷ", "d", "a"]
    assert phon["cv_pattern"] == "CVCCV"

    # Criterion 4: Exact repeated ślokas detected with 1.0 numerical, phonetic & lexical similarity
    dummy_w = [{"original_word": "ಭೂವಲಯ", "normalized_form": "ಭೂವಲಯ", "candidate_lemma": "ಭೂವಲಯ", "language": "Old Kannada", "part_of_speech": "noun", "evidence_status": "DIRECT_HISTORICAL_ATTESTATION"}]
    sh1 = VerifiedShlokaRecord(
        shloka_id="sh:1", label="1S", title="Shloka 1", puta_id="puta:1", chakra_id="chakra:1",
        matrix_version_id="v2", bandha_id="CHAKRA_BANDHA", traversal_path_id="tp:1", color_hex="#C0392B",
        step_start=1, step_end=13, coords=[(1, i) for i in range(1, 14)], numeric_sequence=seq,
        mula_varna_sequence=phon["mula_varna_sequence"], normalized_phonetic_tokens=phon["normalized_phonetic_tokens"],
        syllables=phon["syllables"], cv_pattern=phon["cv_pattern"], decoded_kannada="ಅಷ್ಟಮಹಾಪ್ರಾತಿಹಾರ್ಯ",
        published_witness_kannada=None, transliteration=None, english_meaning="Eight great miracles",
        historical_context=None, languages=["Old Kannada"], word_meanings=dummy_w,
        morphological_profile={"suffix_markers": ["-inda (instrumental)"], "pos_sequence": ["noun"]},
        concepts=[{"concept_id": "concept:c1", "name": "C1"}],
        sources_and_evidence=[{"citation_id": "cit:1", "source_id": "src-1"}],
        alternative_interpretations=[], embedding=[1.0, 0.0, 0.0],
    )
    sh2 = VerifiedShlokaRecord(**{**sh1.__dict__, "shloka_id": "sh:2", "puta_id": "puta:2"})
    dup = compare_shloka_pair(sh1, sh2, source_content_hash="h1")
    assert dup["match_category"] == "EXACT_REPEATED_SHLOKA"
    assert dup["is_cross_puta"] is True
    assert dup["similarity"]["numerical"] == 1.0
    assert dup["similarity"]["phonetic"] == 1.0
    assert dup["similarity"]["lexical"] == 1.0


@pytest.mark.integration
def test_criteria_5_to_15_live_falkordb_intelligence_obsidian_graph_memory_and_cache():
    """Criteria 5, 7, 8, 9, 10, 11, 12, 13, 14, 15 against actual verified Siri Bhoovalaya corpus in PostgreSQL + FalkorDB."""
    # Sync intelligence layer (fresh build)
    r_sync = client.post("/api/v1/intelligence/sync", json={"force_rebuild": True})
    assert r_sync.status_code == 200, r_sync.text
    s1 = r_sync.json()
    assert s1["status"] == "SYNCED"
    assert s1["nodes_synced"] >= 80
    assert s1["relationships_synced"] >= 150
    assert s1["bandha_comparisons"] >= 10
    assert s1["shloka_comparisons"] == 28  # C(8, 2) = 28 verified Adhyaya 1 Puta 1 śloka/colophon pairs

    # Criterion 14a: Repeated sync with unchanged corpus hits version-aware cache immediately!
    r_sync_cached = client.post("/api/v1/intelligence/sync", json={"force_rebuild": False})
    assert r_sync_cached.status_code == 200
    assert r_sync_cached.json()["status"] == "CACHE_HIT_UNCHANGED"

    # Criterion 14b: Cache invalidation forces fresh recomputation
    r_inv = client.post("/api/v1/intelligence/cache/invalidate")
    assert r_inv.status_code == 200
    r_sync_after = client.post("/api/v1/intelligence/sync", json={"force_rebuild": False})
    assert r_sync_after.status_code == 200
    assert r_sync_after.json()["status"] == "SYNCED"

    # Criterion 9 & 11: Global Graph stored in FalkorDB, hides MatrixCells by default, filters cleanly
    t0 = time.perf_counter()
    r_global = client.get("/api/v1/intelligence/graph/global")
    global_ms = (time.perf_counter() - t0) * 1000.0
    assert r_global.status_code == 200
    g_body = r_global.json()
    assert g_body["mode"] == "GLOBAL"
    assert global_ms < 2500.0  # Criterion 15: Responsive graph query
    ntypes_present = {n["node_type"] for n in g_body["nodes"]}
    for required_nt in ("Puta", "Chakra", "Bandha", "TraversalPath", "Shloka", "Word", "Lemma", "Concept", "HistoricalSource", "SemanticInterpretation"):
        assert required_nt in ntypes_present, f"Missing expected node type {required_nt} in FalkorDB global graph"
    assert "MatrixCell" not in ntypes_present  # Must NOT dump 729 cells into global graph by default!

    # Global Graph filters work accurately
    r_filt = client.get("/api/v1/intelligence/graph/global?node_types=Shloka,Concept&language=Old%20Kannada")
    assert r_filt.status_code == 200
    assert all(n["node_type"] in ("Shloka", "Concept") for n in r_filt.json()["nodes"])

    # Criterion 10: Local Graph returns correct neighbors at Depth 1 & Depth 2 + on-demand MatrixCell expansion
    shloka_1_id = "shloka:adhyaya1_puta1_1S"
    r_loc1 = client.get(f"/api/v1/intelligence/graph/local/{shloka_1_id}?depth=1")
    assert r_loc1.status_code == 200
    loc1 = r_loc1.json()
    assert loc1["center_node_id"] == shloka_1_id
    assert loc1["returned_counts"]["nodes"] >= 8
    assert not any(n["node_type"] == "MatrixCell" for n in loc1["nodes"])

    r_loc2 = client.get(f"/api/v1/intelligence/graph/local/{shloka_1_id}?depth=2")
    assert r_loc2.status_code == 200
    assert r_loc2.json()["returned_counts"]["nodes"] >= loc1["returned_counts"]["nodes"]

    r_exp = client.post(f"/api/v1/intelligence/graph/local/{shloka_1_id}/expand-cells", json={"limit": 12})
    assert r_exp.status_code == 200
    exp_body = r_exp.json()
    assert exp_body["expanded_cells_count"] == 12
    assert any(n["node_type"] == "MatrixCell" for n in exp_body["local_graph"]["nodes"])

    # Criterion 12: Clicking a Shloka node opens full verified source record
    r_nd = client.get(f"/api/v1/intelligence/nodes/{shloka_1_id}")
    assert r_nd.status_code == 200
    nd = r_nd.json()
    assert nd["node"]["node_type"] == "Shloka"
    assert nd["node"]["metadata"]["decoded_kannada"].startswith("ಅಷ್ಟಮಹಾಪ್ರಾತಿಹಾರ್ಯ")
    assert nd["node"]["metadata"]["english_meaning"]
    assert len(nd["node"]["metadata"]["numeric_sequence"]) == 96
    assert nd["total_connections"] >= 5

    # Criterion 13: Clicking a relationship explains WHY it exists with supporting evidence
    sample_edge_id = loc1["edges"][0]["edge_id"]
    r_ed = client.get(f"/api/v1/intelligence/relationships/{sample_edge_id}")
    assert r_ed.status_code == 200
    ed = r_ed.json()
    assert ed["relationship"]["explanation"]
    assert ed["source_node"]["id"]
    assert ed["target_node"]["id"]

    # Criterion 5 & 7: Shared Kannada words, shared concepts, similar ślokas & similar Bandhas
    r_words = client.get("/api/v1/intelligence/shared-words")
    assert r_words.status_code == 200
    shared_lemmas = {w["lemma"] for w in r_words.json()["items"]}
    assert "ಭೂವಲಯ" in shared_lemmas
    assert "ಮಂಗಳ" in shared_lemmas

    r_concepts = client.get("/api/v1/intelligence/shared-concepts")
    assert r_concepts.status_code == 200
    assert r_concepts.json()["total"] >= 3

    r_sh = client.get("/api/v1/intelligence/shlokas/similar")
    assert r_sh.status_code == 200
    sh_items = r_sh.json()["items"]
    assert len(sh_items) >= 10
    sim0 = sh_items[0]["similarity"]
    for dim in ("numerical", "phonetic", "lexical", "grammatical", "semantic", "historical"):
        assert dim in sim0
    assert len(sh_items[0]["evidence_ids"]) >= 1

    r_ba = client.get("/api/v1/intelligence/bandhas/similar")
    assert r_ba.status_code == 200
    ba_items = r_ba.json()["items"]
    assert len(ba_items) >= 5
    assert any(
        (b["matched_elements"] or {}).get("algorithmic_relationship") == "EXACT_SUBPATH_CONTAINMENT"
        for b in ba_items
    )

    # Criterion 8: Candidate discoveries are NOT auto-verified; Accept & Reject persist across re-sync!
    target_disc = sh_items[0]["discovery_id"]
    target_disc_2 = sh_items[1]["discovery_id"]
    assert sh_items[0]["verification_status"] in ("CANDIDATE", "ACCEPTED")

    r_acc = client.post(
        f"/api/v1/intelligence/discoveries/{target_disc}/verify",
        json={"decision": "ACCEPTED", "reviewer_id": "test-scholar", "note": "Confirmed shared lexical/thematic evidence."},
    )
    assert r_acc.status_code == 200
    assert r_acc.json()["verification_status"] == "ACCEPTED"

    r_rej = client.post(
        f"/api/v1/intelligence/discoveries/{target_disc_2}/verify",
        json={"decision": "REJECTED", "reviewer_id": "test-scholar", "note": "Coincidental overlap rejected."},
    )
    assert r_rej.status_code == 200
    assert r_rej.json()["verification_status"] == "REJECTED"

    # Re-sync must NEVER erase ACCEPTED or resurface REJECTED as an active candidate!
    r_resync = client.post("/api/v1/intelligence/sync", json={"force_rebuild": True})
    assert r_resync.status_code == 200
    r_active = client.get("/api/v1/intelligence/discoveries?discovery_type=SHLOKA_SIMILARITY&limit=100")
    active_ids = {x["discovery_id"]: x["verification_status"] for x in r_active.json()["items"]}
    assert active_ids.get(target_disc) == "ACCEPTED"
    assert target_disc_2 not in active_ids  # Rejected discovery stays hidden from active discoveries!

    # Reset test verification state back to CANDIDATE cleanly so workspace starts clean
    client.post(f"/api/v1/intelligence/discoveries/{target_disc}/verify", json={"decision": "CANDIDATE", "reviewer_id": "test-cleanup"})
    client.post(f"/api/v1/intelligence/discoveries/{target_disc_2}/verify", json={"decision": "CANDIDATE", "reviewer_id": "test-cleanup"})

    # Discovery Workspace Overview returns complete live summary
    r_ws = client.get("/api/v1/intelligence/workspace")
    assert r_ws.status_code == 200
    ws = r_ws.json()
    assert ws["corpus_summary"]["verified_shlokas"] == 8
    assert len(ws["repeated_numerical_patterns"]) >= 1
    assert len(ws["repeated_phonetic_patterns"]) >= 1
    assert len(ws["recommendations"]) >= 1
