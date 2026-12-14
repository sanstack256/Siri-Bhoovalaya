"""Phase 21 Final Acceptance Tests (Tests A–J) & Phase 19 Evaluation for Historical Knowledge GraphRAG.

Runs against live PostgreSQL and FalkorDB v4.24.0 using the official `graphrag-sdk` (v1.7.1)
on the isolated GraphRAG graph (`siri_bhoovalaya_historical_rag`).
"""

import json
from types import SimpleNamespace
from unittest.mock import patch
import uuid

from fastapi.testclient import TestClient
import pytest

from siri_bhoovalaya.db.session import get_session_factory
from siri_bhoovalaya.graphrag.evaluation import run_graphrag_evaluation
from siri_bhoovalaya.graphrag.service import get_historical_graphrag_service
from siri_bhoovalaya.main import app

client = TestClient(app)


@pytest.mark.integration
def test_a_to_e_ingestion_graph_construction_vector_multihop_and_hybrid_retrieval():
    """Tests A, B, C, D, E: Real historical corpus ingestion, FalkorDB graph construction,
    native vector retrieval, multi-hop graph retrieval, and separated hybrid retrieval.
    """
    # TEST A — Ingestion of public-domain historical dictionaries, Jain canonical commentaries & primary śloka witnesses
    r_ing = client.post("/api/v1/graphrag/ingest/default-corpus")
    assert r_ing.status_code == 200, r_ing.text
    ing = r_ing.json()
    assert ing["sources_processed"] >= 5

    # TEST B — Isolated FalkorDB graph construction & SDK health
    r_health = client.get("/api/v1/graphrag/health")
    assert r_health.status_code == 200
    health = r_health.json()
    assert health["status"] == "HEALTHY"
    assert health["sdk"]["package"] == "graphrag-sdk"
    assert health["falkordb"]["connected"] is True
    assert health["falkordb"]["isolated_from_primary_graph"] is True
    assert health["falkordb"]["total_nodes"] >= 40
    assert health["falkordb"]["total_relationships"] >= 60
    labels = health["falkordb"]["nodes_by_label"]
    for req_label in ("HistoricalSource", "Document", "Passage", "LexicalEntry", "Lemma", "Language", "Meaning"):
        assert labels.get(req_label, 0) >= 1, f"Missing ontology label {req_label} in FalkorDB GraphRAG"

    # TEST C, D, E — Hybrid Retrieval separating exact, transliteration, vector, and multi-hop graph
    r_ret = client.post("/api/v1/graphrag/retrieve", json={"query": "ಪ್ರಾತಿಹಾರ್ಯ", "top_k": 8})
    assert r_ret.status_code == 200
    ret = r_ret.json()
    assert len(ret["exact_lexical_matches"]) >= 1
    assert ret["exact_lexical_matches"][0]["retrieval_channel"] == "EXACT_LEXICAL"
    assert len(ret["vector_semantic_passages"]) >= 1
    assert ret["vector_semantic_passages"][0]["retrieval_channel"] == "VECTOR_SEMANTIC"
    assert ret["vector_semantic_passages"][0]["vector_distance"] is not None
    assert len(ret["graph_multi_hop_evidence"]) >= 1
    hop0 = ret["graph_multi_hop_evidence"][0]
    assert hop0["retrieval_channel"] == "GRAPH_MULTI_HOP"
    assert hop0["root_word"] is not None
    assert hop0["source_title"] is not None

    # Transliteration retrieval channel works distinctly
    r_tr = client.post("/api/v1/graphrag/retrieve", json={"query": "vaibhava", "top_k": 5})
    assert r_tr.status_code == 200
    assert len(r_tr.json()["transliteration_matches"]) >= 1
    assert r_tr.json()["transliteration_matches"][0]["headword"] == "ವೈಭವ"


@pytest.mark.integration
def test_f_g_h_i_decoded_text_word_meanings_grounded_generation_and_abstention():
    """Tests F, G, H, I: Decoded Kannada text integration, historical word meanings,
    citation-validated grounded interpretation, and strict abstention on unattested text.
    """
    # TEST F & G — Real decoded Siri Bhoovalaya Adhyaya 1 Verse 1 opening
    r_int = client.post(
        "/api/v1/graphrag/interpret",
        json={"decoded_text": "ಅಷ್ಟಮಹಾಪ್ರಾತಿಹಾರ್ಯ ವೈಭವದಿಂದ ಅಷ್ಟಗುಣಗಳೋಳ್ ಜಿನಗೆರಗುವೆನು"},
    )
    assert r_int.status_code == 200
    body = r_int.json()
    lemmas = {w["lemma"]: w for w in body["word_meanings"] if w.get("lemma")}
    for expected_lemma in ("ಅಷ್ಟನ್", "ಮಹತ್", "ಪ್ರಾತಿಹಾರ್ಯ", "ವೈಭವ", "ಗುಣ", "ಜಿನ"):
        assert expected_lemma in lemmas, f"Expected attested lemma '{expected_lemma}' in {list(lemmas.keys())}"
        assert lemmas[expected_lemma]["historical_meaning"]
        assert lemmas[expected_lemma]["source_title"]
    assert len(body["sources_and_evidence"]) >= 2
    assert body["citation_validation"]["valid"] is True
    # Grounded historical semantic English meaning built strictly from FalkorDB witnesses & dictionaries
    assert body["english_meaning"] is not None
    assert "Miraculous" in body["english_meaning"] or "miraculous" in body["english_meaning"].lower()
    assert "LLM_PROVIDER unset" not in body["english_meaning"]
    assert body["translation_status"] == "HISTORICAL_GRAPHRAG_MEANING"
    assert len(body["philosophical_terminology"]) >= 2
    # Verify all 10 Part 6 word-level semantic fields
    sample_w = lemmas["ಪ್ರಾತಿಹಾರ್ಯ"]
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
        assert req_field in sample_w, f"Missing field {req_field}"

    # TEST H — Grounded English interpretation with configured LLM + strict citation validation
    svc = get_historical_graphrag_service()
    valid_pid = body["sources_and_evidence"][0]["citation_id"]
    fake_resp = SimpleNamespace(
        content=json.dumps(
            {
                "english_translation": "With the splendour of the eight great miraculous manifestations, among the eight qualities, I bow to the Jina.",
                "contextual_notes": "Grounded in Monier-Williams (1899) and Kittel (1894).",
                "cited_ids": [valid_pid],
            }
        )
    )
    orig_info = svc.llm_info
    try:
        svc.llm_info = {"configured": True, "provider": "litellm", "model": "test/grounded-llm", "role": "generation"}
        with patch.object(svc.llm, "invoke", return_value=fake_resp):
            db = get_session_factory()()
            try:
                grounded = svc.interpret_decoded_text(db, decoded_text="ಅಷ್ಟಮಹಾಪ್ರಾತಿಹಾರ್ಯ ವೈಭವದಿಂದ")
            finally:
                db.close()
        assert grounded["interpretation_status"] == "GROUNDED_LLM_INTERPRETATION"
        assert grounded["english_translation"] is not None
        assert grounded["citation_validation"]["valid"] is True
        assert valid_pid in grounded["citation_validation"]["valid_citations"]
    finally:
        svc.llm_info = orig_info

    # TEST I — Strict Abstention when no supporting historical evidence exists
    r_abs = client.post("/api/v1/graphrag/interpret", json={"decoded_text": "ಝಙ್ಞೡೠೱೲ"})
    assert r_abs.status_code == 200
    abs_body = r_abs.json()
    assert abs_body["interpretation_status"] == "ABSTAINED_INSUFFICIENT_HISTORICAL_EVIDENCE"
    assert abs_body["english_translation"] is None


@pytest.mark.integration
def test_j_incremental_ingestion_update_dedup_delete_and_gold_evaluation():
    """Test J & Phase 19 Evaluation: Incremental ingestion, unchanged skip (zero duplicates),
    update without recreating graph, authorized delete, and gold-standard metrics.
    """
    uid = uuid.uuid4().hex[:8]
    src_id = f"src-inc-test-{uid}"
    payload_v1 = {
        "id": src_id,
        "title": f"Incremental Test Historical Glossary {uid}",
        "author": "Test Lexicographer",
        "publication_year": 1910,
        "historical_period": "Old Kannada (c. 9th c. CE)",
        "language": "Old Kannada",
        "source_category": "HISTORICAL_DICTIONARY",
        "licence": "Public Domain",
        "entries": [
            {
                "headword": f"ಪರೀಕ್ಷಾ_{uid}",
                "lemma": f"ಪರೀಕ್ಷಾ_{uid}",
                "transliteration": f"pariksha_{uid}",
                "language": "Old Kannada",
                "meanings": [{"meaning": "examination, test (v1)", "evidence_type": "DIRECT_HISTORICAL_ATTESTATION"}],
                "page_or_folio": "p. 1",
            }
        ],
    }

    # 1. Initial ingest
    r1 = client.post("/api/v1/graphrag/ingest/source", json=payload_v1)
    assert r1.status_code == 200, r1.text
    d1 = r1.json()
    assert d1["status"] == "COMPLETED"
    assert d1["ingestion_version"] == 1
    doc_id = d1["document_id"]

    # 2. Re-ingest unchanged -> SKIPPED_UNCHANGED (zero duplicates!)
    r2 = client.post("/api/v1/graphrag/ingest/source", json=payload_v1)
    assert r2.status_code == 200
    assert r2.json()["status"] == "SKIPPED_UNCHANGED"
    assert r2.json()["ingestion_version"] == 1

    # 3. Incremental update -> version 2
    payload_v2 = {**payload_v1, "title": f"Incremental Test Historical Glossary {uid} (Revised Edition)"}
    r3 = client.post("/api/v1/graphrag/ingest/source", json=payload_v2)
    assert r3.status_code == 200
    assert r3.json()["status"] == "COMPLETED"
    assert r3.json()["operation"] == "UPDATE"
    assert r3.json()["ingestion_version"] == 2

    # 4. Authorized delete retracts projection cleanly
    r_del = client.delete(f"/api/v1/graphrag/documents/{doc_id}")
    assert r_del.status_code == 200
    assert r_del.json()["deleted"] is True

    # 5. Gold-standard evaluation benchmark
    db = get_session_factory()()
    try:
        ev = run_graphrag_evaluation(db, k=5)
    finally:
        db.close()
    assert ev["metrics"]["mean_recall_at_k"] >= 1.0
    assert ev["metrics"]["citation_validity_rate"] == 1.0
    assert ev["metrics"]["abstention_accuracy"] == 1.0
