"""Stage 2 Unit, FalkorDB Integration, Historical Data, and End-to-End Tests."""

import uuid
import pytest
from fastapi.testclient import TestClient

from siri_bhoovalaya.db.knowledge_models import (
    EvidenceRelationship,
    HistoricalClaim,
    HistoricalPeriod,
    HistoricalWitness,
    Language,
    LanguageVariety,
    MulaVarna,
    Passage,
    PhoneticRealization,
    PhoneticUnit,
    Script,
    ScriptCharacter,
    SeedImportBatch,
    Source,
    GeoRegion,
    GlyphVariant,
)
from siri_bhoovalaya.db.session import get_session_factory
from siri_bhoovalaya.graph.client import get_graph
from siri_bhoovalaya.knowledge.graph.graph_schema import (
    STAGE2_GRAPH_SCHEMA_VERSION,
    initialize_stage2_graph_schema,
)
from siri_bhoovalaya.knowledge.graph.queries.knowledge_queries import KnowledgeGraphQueries
from siri_bhoovalaya.knowledge.graph.repositories.knowledge_repository import KnowledgeGraphRepository
from siri_bhoovalaya.knowledge.services.normalization import normalize_passage_text
from siri_bhoovalaya.knowledge.services.seed_import import (
    execute_idempotent_seed_import,
    load_default_seed_file,
    validate_seed_payload,
)
from siri_bhoovalaya.knowledge.services.validation import validate_witness_dates
from siri_bhoovalaya.main import app


@pytest.mark.unit
def test_separate_witness_date_validation():
    ok = validate_witness_dates(800, 900, 1400, 1500, 1953, 1953)
    assert ok["valid"] is True
    assert ok["warnings"] == []

    # Inverted interval is an error
    bad = validate_witness_dates(950, 800, None, None, None, None)
    assert bad["valid"] is False

    # Manuscript predating composition raises a scholarly review warning without silent resolution
    warn = validate_witness_dates(900, 950, 700, 750, 1953, 1953)
    assert warn["valid"] is True
    assert len(warn["warnings"]) >= 1


@pytest.mark.unit
def test_passage_normalization_preserves_original_text():
    original = "  ಶ್ರೀ   ಭೂವಲಯ  \n  test  "
    res = normalize_passage_text(original)
    assert res["normalization_version"] == "norm-v1.0"
    assert res["normalized_text"] == "ಶ್ರೀ ಭೂವಲಯ test"
    assert original.startswith("  ")  # original untouched


@pytest.mark.unit
def test_default_seed_catalogue_validates_with_no_fabricated_dates():
    seed = load_default_seed_file()
    report = validate_seed_payload(seed)
    assert report["valid"] is True
    assert report["counts"]["languages"] >= 9
    assert report["counts"]["scripts"] >= 7
    # Ensure distinct Prakrit varieties are never merged into one generic Prakrit
    lang_ids = {l["id"] for l in seed["languages"]}
    assert "lang-jain-ardhamagadhi" in lang_ids
    assert "lang-jain-shauraseni" in lang_ids
    assert "lang-jain-maharashtri" in lang_ids


@pytest.mark.integration
def test_falkordb_stage2_schema_repositories_and_all_queries():
    gname = f"sb_stage2_test_{uuid.uuid4().hex[:8]}"
    try:
        init_res = initialize_stage2_graph_schema(graph_name=gname)
        assert init_res["schema_version"] == STAGE2_GRAPH_SCHEMA_VERSION

        repo = KnowledgeGraphRepository(graph_name=gname)
        q = KnowledgeGraphQueries(graph_name=gname)

        lid, vid, sid, cid, gvid = [f"t-{uuid.uuid4().hex[:8]}" for _ in range(5)]
        pid, rid, src1, src2, wid = [f"t-{uuid.uuid4().hex[:8]}" for _ in range(5)]
        claim_id, ev1, ev2, puid, mvid, prid = [f"t-{uuid.uuid4().hex[:8]}" for _ in range(6)]

        repo.upsert_language(lid, "Old Kannada", native_name="ಹಳಗನ್ನಡ", status="SOURCE_VERIFIED", reviewer_status="APPROVED")
        repo.upsert_language_variety(vid, lid, "Inscriptional Old Kannada", reviewer_status="APPROVED")
        repo.upsert_script(sid, "Early Kannada Script", reviewer_status="APPROVED")
        repo.upsert_script_character(cid, sid, canonical_character="ಕ", unicode_codepoint="U+0C95", transliteration="ka")
        repo.upsert_period(pid, "8th–10th Century CE Window", 700, 800, 900, 1000)
        repo.upsert_region(rid, "Historical Karnataka", modern_comparator="Karnataka, India")
        repo.upsert_source(src1, "Primary Epigraphic Corpus Test", "INSCRIPTION_CATALOGUE", source_quality="TIER_A")
        repo.upsert_source(src2, "Alternative Chronology Study", "SCHOLARLY_ARTICLE", source_quality="TIER_B")
        repo.upsert_glyph_variant(gvid, cid, variant_type="HISTORICAL", historical_period_id=pid, region_id=rid, source_id=src1)
        repo.upsert_witness(
            wid,
            "Test Witness Folio",
            "INSCRIPTION",
            "EPIGRAPHIC_EVIDENCE",
            composition_date_min=800,
            composition_date_max=850,
            manuscript_date_min=800,
            manuscript_date_max=850,
            edition_date_min=1920,
            edition_date_max=1920,
            language_id=lid,
            language_variety_id=vid,
            script_id=sid,
            period_id=pid,
            region_id=rid,
            source_id=src1,
        )
        repo.upsert_claim(claim_id, "HistoricalWitness", wid, "DATED_TO", "Test dating claim", source_id=src1)
        repo.upsert_evidence_relationship(ev1, claim_id, src1, "SUPPORTS", page_or_folio="p. 42")
        repo.upsert_evidence_relationship(ev2, claim_id, src2, "CONTRADICTS", page_or_folio="p. 108", notes="Alternative palaeographic dating")
        repo.upsert_phonetic_unit(puid, "pu-ka", "/ka/")
        repo.upsert_mula_varna(mvid, "mv-test-1", "Test Mula-Varna", source_id=src1)
        repo.upsert_phonetic_realization(prid, mvid, puid, cid, src1)

        # Verify all required FalkorDB queries
        lp = q.get_language_profile(lid)
        assert lp["found"] is True
        assert len(lp["varieties"]) == 1
        assert len(lp["scripts"]) == 1
        assert len(lp["witnesses"]) == 1

        sp = q.get_script_profile(sid)
        assert sp["found"] is True
        assert len(sp["characters"]) == 1
        assert len(sp["languages"]) == 1

        pd = q.discover_period_compatible_languages(750, 900, region_id=rid)
        assert len(pd["items"]) == 1
        assert pd["items"][0]["language_id"] == lid

        wd = q.discover_witnesses(language_id=lid, script_id=sid, region_id=rid)
        assert len(wd["items"]) == 1

        ep = q.get_claim_evidence_provenance(claim_id)
        assert ep["found"] is True
        assert len(ep["supporting_evidence"]) >= 1
        assert len(ep["contradictory_evidence"]) == 1

        ge = q.get_glyph_exemplars(cid)
        assert len(ge["variants"]) == 1

        pr = q.get_phonetic_relationships(mvid)
        assert len(pr["realizations"]) == 1

        ex = q.explore_graph(seed_label="Language", seed_id=lid, depth=1)
        assert len(ex["nodes"]) >= 2
        assert len(ex["edges"]) >= 1
    finally:
        try:
            get_graph(gname).delete()
        except Exception:
            pass


@pytest.mark.integration
def test_stage2_end_to_end_api_review_projection_and_cleanup():
    """Full 16-step Stage 2 E2E test through FastAPI -> PostgreSQL -> Outbox -> FalkorDB -> Graph API."""
    client = TestClient(app)
    tag = uuid.uuid4().hex[:8]
    created_ids: dict[str, str] = {}
    try:
        # 1. Create Language, Script, Character, Source, Witness, Passage, Claim, Supporting + Contradictory Evidence
        lang = client.post("/api/v1/knowledge/languages", json={"canonical_name": f"Test Lang {tag}"}).json()["item"]
        created_ids["lang"] = lang["id"]

        script = client.post("/api/v1/knowledge/scripts", json={"canonical_name": f"Test Script {tag}"}).json()["item"]
        created_ids["script"] = script["id"]

        char = client.post(
            "/api/v1/knowledge/script-characters",
            json={"script_id": script["id"], "canonical_character": None, "transliteration": "unencoded_glyph_1"},
        ).json()["item"]
        created_ids["char"] = char["id"]

        src1 = client.post(
            "/api/v1/knowledge/sources",
            json={"source_type": "CRITICAL_EDITION", "title": f"Test Primary Source {tag}", "source_quality": "TIER_A", "licence": "CC-BY-4.0"},
        ).json()["item"]
        src2 = client.post(
            "/api/v1/knowledge/sources",
            json={"source_type": "SCHOLARLY_ARTICLE", "title": f"Test Dissenting Source {tag}", "source_quality": "TIER_B"},
        ).json()["item"]
        created_ids["src1"] = src1["id"]
        created_ids["src2"] = src2["id"]

        wit = client.post(
            "/api/v1/knowledge/witnesses",
            json={
                "title": f"Test Manuscript {tag}",
                "witness_type": "MANUSCRIPT",
                "dating_basis": "COLOPHON",
                "composition_date_min": 800,
                "composition_date_max": 900,
                "manuscript_date_min": 1400,
                "manuscript_date_max": 1500,
                "edition_date_min": 1953,
                "edition_date_max": 1953,
                "language_id": lang["id"],
                "script_id": script["id"],
                "source_id": src1["id"],
            },
        ).json()["item"]
        created_ids["wit"] = wit["id"]

        passage = client.post(
            "/api/v1/knowledge/passages",
            json={"witness_id": wit["id"], "source_id": src1["id"], "original_text": "  Test   original  passage  ", "page_or_folio_start": "f. 12r"},
        ).json()["item"]
        assert passage["normalized_text"] == "Test original passage"

        claim = client.post(
            "/api/v1/knowledge/claims",
            json={
                "subject_type": "HistoricalWitness",
                "subject_id": wit["id"],
                "predicate": "ATTESTED_LANGUAGE",
                "claim_text": f"Test witness language claim {tag}",
                "source_id": src1["id"],
                "page_or_folio": "p. 14",
            },
        ).json()["item"]
        created_ids["claim"] = claim["id"]

        ev_sup = client.post(
            f"/api/v1/knowledge/claims/{claim['id']}/evidence",
            json={"source_id": src1["id"], "relationship_type": "SUPPORTS", "page_or_folio": "p. 14"},
        ).json()["item"]
        ev_con = client.post(
            f"/api/v1/knowledge/claims/{claim['id']}/evidence",
            json={"source_id": src2["id"], "relationship_type": "CONTRADICTS", "notes": "Alternative interpretation"},
        ).json()["item"]

        # Unapproved records must NOT yet exist in FalkorDB
        assert client.get(f"/api/v1/graph/languages/{lang['id']}").status_code == 404

        # Approve records -> triggers outbox -> FalkorDB projection
        for etype, eid in [
            ("Language", lang["id"]),
            ("Script", script["id"]),
            ("ScriptCharacter", char["id"]),
            ("Source", src1["id"]),
            ("Source", src2["id"]),
            ("HistoricalWitness", wit["id"]),
            ("Passage", passage["id"]),
            ("HistoricalClaim", claim["id"]),
            ("EvidenceRelationship", ev_sup["id"]),
            ("EvidenceRelationship", ev_con["id"]),
        ]:
            r = client.post(f"/api/v1/knowledge/review/{etype}/{eid}", json={"reviewer_status": "APPROVED"})
            assert r.status_code == 200

        # Query FalkorDB Graph API
        gl = client.get(f"/api/v1/graph/languages/{lang['id']}")
        assert gl.status_code == 200
        assert len(gl.json()["scripts"]) == 1
        assert len(gl.json()["witnesses"]) == 1

        ge = client.get(f"/api/v1/graph/evidence/{claim['id']}")
        assert ge.status_code == 200
        assert len(ge.json()["supporting_evidence"]) >= 1
        assert len(ge.json()["contradictory_evidence"]) == 1

        gx = client.get(f"/api/v1/graph/explore?seed_label=Language&seed_id={lang['id']}&depth=1")
        assert gx.status_code == 200
        assert len(gx.json()["nodes"]) >= 2
    finally:
        # Clean up test records from PostgreSQL and FalkorDB so production tables remain clean
        db = get_session_factory()()
        try:
            for model, key in [
                (HistoricalClaim, "claim"),
                (HistoricalWitness, "wit"),
                (Script, "script"),
                (Language, "lang"),
                (Source, "src1"),
                (Source, "src2"),
            ]:
                if key in created_ids:
                    obj = db.query(model).filter(model.id == created_ids[key]).first()
                    if obj:
                        db.delete(obj)
            db.commit()
        finally:
            db.close()
        g = get_graph()
        for eid in created_ids.values():
            try:
                g.query("MATCH (n {id: $id}) DETACH DELETE n", params={"id": eid})
            except Exception:
                pass
