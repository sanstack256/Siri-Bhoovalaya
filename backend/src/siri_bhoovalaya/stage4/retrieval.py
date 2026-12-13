"""Stage 4 Metadata-First Historical Research Retrieval Engine & Versioned Evidence Packs.

Follows Section 8.1 and 8.2 retrieval ordering strictly:
1. Supplied poem corpus first (reviewed Kannada, alternative OCR, normalized, transliteration separately)
2. Matrix-linked poem retrieval
3. Stage 2 Historical metadata filtering (languages, varieties, scripts, periods, regions, genres)
4. Exact & full-text passage retrieval preserving composition vs manuscript vs edition dates separately
5. Active counter-evidence retrieval (CONTRADICTS / QUALIFIES claims + negative-search coverage)
6. Evidence-quality ranking (Tier A > B > C > D, APPROVED/SOURCE_VERIFIED > DRAFT)
"""

from datetime import datetime, timezone
import hashlib
import json
import uuid
from sqlalchemy.orm import Session

from siri_bhoovalaya.db.knowledge_models import (
    EvidenceRelationship,
    Genre,
    GeoRegion,
    HistoricalClaim,
    HistoricalPeriod,
    HistoricalWitness,
    Language,
    LanguageVariety,
    Passage,
    Script,
    Source,
)
from siri_bhoovalaya.db.stage4_models import (
    EvidencePack,
    EvidencePackItem,
    MatrixPoemLink,
    PoemVerse,
)
from siri_bhoovalaya.knowledge.services.normalization import normalize_passage_text
from siri_bhoovalaya.stage4.poem_corpus import search_poems

_TIER_RANK = {"TIER_A": 4, "TIER_B": 3, "TIER_C": 2, "TIER_D": 1}
_REVIEW_RANK = {"APPROVED": 4, "SOURCE_VERIFIED": 4, "EXPERT_REVIEWED": 4, "REVIEWED": 3, "DRAFT": 1, "RAW_OCR_ONLY": 1, "RESEARCH_PENDING": 1}


def _sha256_canonical(obj: object) -> str:
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def build_evidence_pack(
    db: Session,
    *,
    workflow_id: str,
    query_text: str,
    matrix_exemplar_id: str | None = None,
    poem_document_id: str | None = None,
    language_filter: str | None = None,
    script_filter: str | None = None,
    period_min_year: int | None = None,
    period_max_year: int | None = None,
    include_synthetic_poems: bool = False,
    max_items: int = 40,
) -> tuple[EvidencePack, list[EvidencePackItem]]:
    """Execute ordered Section 8.1/8.2 retrieval and persist a versioned EvidencePack."""
    existing_count = db.query(EvidencePack).filter(EvidencePack.workflow_id == workflow_id).count()
    version = existing_count + 1
    now_iso = datetime.now(timezone.utc).isoformat()

    retrieval_plan: list[dict] = []
    negative_searches: list[dict] = []
    raw_items: list[dict] = []

    q_clean = (query_text or "").strip()
    q_norm = normalize_passage_text(q_clean)["normalized_text"] if q_clean else ""

    # ------------------------------------------------------------------
    # Step 1 & 2: Supplied Poem Corpus Search FIRST (Section 8.2)
    # ------------------------------------------------------------------
    poem_res = search_poems(
        db,
        query=q_clean,
        poem_document_id=poem_document_id,
        include_raw_ocr=True,
        include_transliteration=True,
        include_translation=True,
        include_synthetic=include_synthetic_poems,
        limit=12,
    )
    retrieval_plan.append(
        {
            "step": 1,
            "method": "supplied_poem_corpus_search",
            "query": q_clean,
            "exact_hits": len(poem_res["exact_matches"]),
            "near_partial_hits": len(poem_res["near_and_partial_matches"]),
            "total_verses_searched": poem_res["total_verses_searched"],
        }
    )

    all_poem_hits = poem_res["exact_matches"] + poem_res["near_and_partial_matches"]
    if not all_poem_hits:
        negative_searches.append(
            {
                "corpus": "supplied_pdf_poem_corpus",
                "filters": {"poem_document_id": poem_document_id, "include_synthetic": include_synthetic_poems},
                "method": "exact_normalized_and_fuzzy_verse_search",
                "query": q_clean,
                "timestamp": now_iso,
                "coverage_limitation": (
                    f"Searched {poem_res['total_verses_searched']} segmented poem records; "
                    "unreviewed raw OCR errors or missing verses may limit recall."
                ),
            }
        )
    else:
        for hit in all_poem_hits[:10]:
            ev_cat = (
                "DIRECT_SUPPORT"
                if hit["match_type"] == "EXACT" and hit["is_direct_match"]
                else ("CONTEXTUAL_SUPPORT" if hit["match_type"] in ("NEAR_EXACT", "PARTIAL", "PHONETIC") else "UNCERTAIN")
            )
            raw_items.append(
                {
                    "source_id": None,
                    "witness_id": None,
                    "passage_id": None,
                    "poem_verse_id": hit["verse_id"],
                    "source_page_or_folio": f"PDF p.{hit['pdf_page_index']} (printed: {hit['printed_page_number'] or 'unverified'}), verse {hit['verse_number'] or 'unnumbered'}",
                    "original_text": hit["reviewed_kannada_text"] or hit["raw_ocr_text"],
                    "normalised_text": hit["normalised_text"],
                    "language_variety": "Kannada (supplied PDF verse corpus)",
                    "script": "Kannada",
                    "period": "Unverified (supplied reference PDF)",
                    "region": "Unverified",
                    "genre": "Verse / Poetic",
                    "source_reliability": "SUPPLIED_PRIMARY_VISUAL_REFERENCE",
                    "reviewer_status": hit["reviewer_status"],
                    "retrieval_query": q_clean,
                    "retrieval_method": f"poem_search:{hit['matched_layer']}",
                    "relevance_explanation": (
                        f"Matched supplied poem via {hit['matched_layer']} as {hit['match_type']} "
                        f"(similarity={hit['similarity_score']}, direct={hit['is_direct_match']})."
                    ),
                    "evidence_category": ev_cat,
                    "match_classification": hit["match_type"],
                    "metadata_json": {
                        "pdf_page_index": hit["pdf_page_index"],
                        "printed_page_number": hit["printed_page_number"],
                        "verse_number": hit["verse_number"],
                        "similarity_score": hit["similarity_score"],
                        "generic_short_warning": hit.get("generic_short_warning", False),
                        "original_image_region_uri": hit.get("original_image_region_uri"),
                    },
                    "_rank": 50 + int(hit["similarity_score"] * 20),
                }
            )

    # Step 2: Matrix-linked poem records
    if matrix_exemplar_id:
        links = (
            db.query(MatrixPoemLink)
            .filter(MatrixPoemLink.exemplar_id == matrix_exemplar_id)
            .all()
        )
        retrieval_plan.append(
            {
                "step": 2,
                "method": "matrix_linked_poem_lookup",
                "matrix_exemplar_id": matrix_exemplar_id,
                "links_found": len(links),
            }
        )
        for lnk in links[:5]:
            raw_items.append(
                {
                    "source_id": None,
                    "witness_id": None,
                    "passage_id": None,
                    "poem_verse_id": lnk.poem_verse_id,
                    "source_page_or_folio": f"PDF p.{lnk.pdf_page_index or '?'}",
                    "original_text": lnk.source_evidence_text,
                    "normalised_text": None,
                    "language_variety": "Kannada",
                    "script": "Kannada",
                    "period": None,
                    "region": None,
                    "genre": "Matrix-Poem Cross-Reference",
                    "source_reliability": "PROPOSED_UNVERIFIED" if lnk.confirmation_status != "SOURCE_CONFIRMED" else "SOURCE_CONFIRMED",
                    "reviewer_status": lnk.confirmation_status,
                    "retrieval_query": matrix_exemplar_id,
                    "retrieval_method": "matrix_poem_link",
                    "relevance_explanation": f"Matrix-to-poem link ({lnk.link_type}), status={lnk.confirmation_status}.",
                    "evidence_category": "CONTEXTUAL_SUPPORT" if lnk.confirmation_status == "SOURCE_CONFIRMED" else "UNCERTAIN",
                    "match_classification": "INTERPRETIVE" if lnk.confirmation_status != "SOURCE_CONFIRMED" else "EXACT",
                    "metadata_json": {"link_id": lnk.id, "confirmation_status": lnk.confirmation_status},
                    "_rank": 40 if lnk.confirmation_status == "SOURCE_CONFIRMED" else 20,
                }
            )

    # ------------------------------------------------------------------
    # Steps 3–7: Stage 2 Historical Knowledge Base Metadata-First Retrieval
    # ------------------------------------------------------------------
    sources_map = {s.id: s for s in db.query(Source).all()}
    witnesses_map = {w.id: w for w in db.query(HistoricalWitness).all()}
    varieties_map = {v.id: v for v in db.query(LanguageVariety).all()}
    languages_map = {lang.id: lang for lang in db.query(Language).all()}
    scripts_map = {s.id: s for s in db.query(Script).all()}
    regions_map = {r.id: r for r in db.query(GeoRegion).all()}
    genres_map = {g.id: g for g in db.query(Genre).all()}
    periods_map = {p.id: p for p in db.query(HistoricalPeriod).all()}

    passages = db.query(Passage).all()
    matched_passages = 0
    for p in passages:
        w = witnesses_map.get(p.witness_id)
        src = sources_map.get(p.source_id)
        lv = varieties_map.get(p.language_variety_id) if p.language_variety_id else None
        lang = languages_map.get(lv.parent_language_id) if lv else None
        scr = scripts_map.get(w.script_id) if (w and w.script_id) else None
        reg = regions_map.get(w.region_id) if (w and w.region_id) else None
        gen = genres_map.get(w.genre_id) if (w and w.genre_id) else None

        # Metadata compatibility filters (never override with vector similarity!)
        if language_filter:
            l_names = " ".join(
                filter(None, [lv.canonical_name if lv else None, lang.canonical_name if lang else None])
            ).lower()
            if language_filter.lower() not in l_names:
                continue
        if script_filter:
            s_name = (scr.canonical_name if scr else p.original_script or "").lower()
            if script_filter.lower() not in s_name:
                continue
        if period_min_year is not None and w and w.composition_date_max is not None:
            if w.composition_date_max < period_min_year:
                continue
        if period_max_year is not None and w and w.composition_date_min is not None:
            if w.composition_date_min > period_max_year:
                continue

        haystack = " ".join(filter(None, [p.original_text, p.normalized_text, p.transliteration, p.translation])).lower()
        q_tokens = [tok for tok in q_norm.lower().split() if len(tok) >= 2]
        hit_exact = bool(q_norm and len(q_norm) >= 3 and q_norm.lower() in haystack)
        hit_tok = bool(q_tokens and any(tok in haystack for tok in q_tokens))
        if q_norm and not (hit_exact or hit_tok):
            continue

        matched_passages += 1
        tier = src.source_quality if src else "TIER_D"
        rank_score = _TIER_RANK.get(tier, 1) * 10 + _REVIEW_RANK.get(p.reviewer_status, 1) * 5 + (15 if hit_exact else 5)
        raw_items.append(
            {
                "source_id": p.source_id,
                "witness_id": p.witness_id,
                "passage_id": p.id,
                "poem_verse_id": None,
                "source_page_or_folio": f"{p.page_or_folio_start or ''}-{p.page_or_folio_end or ''}".strip("-") or (w.page_or_folio if w else None),
                "original_text": p.original_text,
                "normalised_text": p.normalized_text,
                "language_variety": lv.canonical_name if lv else (lang.canonical_name if lang else None),
                "script": scr.canonical_name if scr else p.original_script,
                "period": (
                    f"comp:{w.composition_date_min}..{w.composition_date_max} / ms:{w.manuscript_date_min}..{w.manuscript_date_max} / ed:{src.publication_year if src else None}"
                    if w
                    else None
                ),
                "region": reg.canonical_name if reg else None,
                "genre": gen.canonical_name if gen else None,
                "source_reliability": tier,
                "reviewer_status": p.reviewer_status,
                "retrieval_query": q_clean,
                "retrieval_method": "stage2_metadata_and_lexical_passage_retrieval",
                "relevance_explanation": (
                    f"Stage 2 passage from witness '{w.title if w else p.witness_id}' "
                    f"(source quality={tier}, exact_match={hit_exact}). "
                    "Composition, manuscript, and edition dates preserved separately."
                ),
                "evidence_category": "DIRECT_SUPPORT" if hit_exact else "CONTEXTUAL_SUPPORT",
                "match_classification": "EXACT" if hit_exact else "PARTIAL",
                "metadata_json": {
                    "composition_date_min": w.composition_date_min if w else None,
                    "composition_date_max": w.composition_date_max if w else None,
                    "manuscript_date_min": w.manuscript_date_min if w else None,
                    "manuscript_date_max": w.manuscript_date_max if w else None,
                    "edition_year": src.publication_year if src else None,
                    "dating_basis": w.dating_basis if w else None,
                    "licence": p.licence,
                },
                "_rank": rank_score,
            }
        )

    retrieval_plan.append(
        {
            "step": 3,
            "method": "stage2_historical_passage_retrieval",
            "passages_scanned": len(passages),
            "passages_matched": matched_passages,
            "filters": {
                "language": language_filter,
                "script": script_filter,
                "period_min_year": period_min_year,
                "period_max_year": period_max_year,
            },
        }
    )
    if matched_passages == 0:
        negative_searches.append(
            {
                "corpus": "stage2_historical_passages",
                "filters": {
                    "language": language_filter,
                    "script": script_filter,
                    "period_min_year": period_min_year,
                    "period_max_year": period_max_year,
                },
                "method": "metadata_filtered_lexical_search",
                "query": q_clean,
                "timestamp": now_iso,
                "coverage_limitation": (
                    f"Scanned {len(passages)} Stage 2 historical passages; zero matched query/filters. "
                    "Additional reviewed primary witnesses, inscriptions, and grammars may be needed."
                ),
            }
        )

    # ------------------------------------------------------------------
    # Step 9: Active Counter-Evidence Retrieval (CONTRADICTS / QUALIFIES)
    # ------------------------------------------------------------------
    claims_map = {c.id: c for c in db.query(HistoricalClaim).all()}
    counter_rels = (
        db.query(EvidenceRelationship)
        .filter(EvidenceRelationship.relationship_type.in_(["CONTRADICTS", "QUALIFIES", "UNCERTAIN"]))
        .all()
    )
    counter_found = 0
    for rel in counter_rels[:15]:
        claim = claims_map.get(rel.claim_id)
        src = sources_map.get(rel.source_id)
        if not claim:
            continue
        counter_found += 1
        cat = "DIRECT_CONTRADICTION" if rel.relationship_type == "CONTRADICTS" else "CONTEXTUAL_CONTRADICTION"
        raw_items.append(
            {
                "source_id": rel.source_id,
                "witness_id": None,
                "passage_id": None,
                "poem_verse_id": None,
                "source_page_or_folio": claim.page_or_folio,
                "original_text": f"[{rel.relationship_type}] {claim.claim_text}" + (f" — {rel.notes}" if rel.notes else ""),
                "normalised_text": None,
                "language_variety": None,
                "script": None,
                "period": f"{claim.date_min}..{claim.date_max}" if (claim.date_min or claim.date_max) else None,
                "region": regions_map[claim.region_id].canonical_name if (claim.region_id and claim.region_id in regions_map) else None,
                "genre": "Historical Claim / Counter-Evidence",
                "source_reliability": src.source_quality if src else "TIER_D",
                "reviewer_status": claim.reviewer_status,
                "retrieval_query": f"counter_evidence:{q_clean}",
                "retrieval_method": "stage2_active_counter_evidence_retrieval",
                "relevance_explanation": f"Retrieved explicit {rel.relationship_type} evidence against claim {claim.id}.",
                "evidence_category": cat,
                "match_classification": "UNCERTAIN",
                "metadata_json": {"claim_id": claim.id, "relationship_type": rel.relationship_type},
                "_rank": 45,
            }
        )

    retrieval_plan.append(
        {
            "step": 9,
            "method": "active_counter_evidence_retrieval",
            "counter_evidence_found": counter_found,
        }
    )
    if counter_found == 0:
        negative_searches.append(
            {
                "corpus": "stage2_evidence_relationships_contradictions",
                "filters": {"relationship_type": ["CONTRADICTS", "QUALIFIES", "UNCERTAIN"]},
                "method": "active_counter_evidence_scan",
                "query": q_clean,
                "timestamp": now_iso,
                "coverage_limitation": "No recorded CONTRADICTS/QUALIFIES relationships exist in the current Stage 2 catalogue; absence of counter-evidence is NOT proof of correctness.",
            }
        )

    # Sort by quality & relevance rank, cap to budget max_items
    raw_items.sort(key=lambda x: x.get("_rank", 0), reverse=True)
    raw_items = raw_items[:max_items]

    # Compute reproducible corpus snapshot hash across Stage 2 + Stage 4 poem counts and returned items
    snapshot_payload = {
        "poem_verses_total": db.query(PoemVerse).count(),
        "stage2_passages_total": len(passages),
        "stage2_sources_total": len(sources_map),
        "stage2_claims_total": len(claims_map),
        "stage2_languages_total": len(languages_map),
        "stage2_scripts_total": len(scripts_map),
        "stage2_periods_total": len(periods_map),
        "returned_keys": [
            (it.get("poem_verse_id"), it.get("passage_id"), it.get("source_id"), it.get("evidence_category"))
            for it in raw_items
        ],
    }
    corpus_snapshot_hash = _sha256_canonical(snapshot_payload)

    cat_counts: dict[str, int] = {}
    for it in raw_items:
        cat_counts[it["evidence_category"]] = cat_counts.get(it["evidence_category"], 0) + 1

    pack = EvidencePack(
        id=str(uuid.uuid4()),
        workflow_id=workflow_id,
        version=version,
        corpus_snapshot_hash=corpus_snapshot_hash,
        retrieval_plan_json=retrieval_plan,
        negative_searches_json=negative_searches,
        summary_json={
            "total_items": len(raw_items),
            "category_counts": cat_counts,
            "negative_search_count": len(negative_searches),
            "has_reviewed_exact_poem_match": any(
                it.get("poem_verse_id") and it.get("match_classification") == "EXACT" and it.get("evidence_category") == "DIRECT_SUPPORT"
                for it in raw_items
            ),
            "has_counter_evidence": any(
                it["evidence_category"] in ("DIRECT_CONTRADICTION", "CONTEXTUAL_CONTRADICTION") for it in raw_items
            ),
        },
    )
    db.add(pack)
    db.flush()

    persisted_items: list[EvidencePackItem] = []
    for it in raw_items:
        it_clean = {k: v for k, v in it.items() if k != "_rank"}
        row = EvidencePackItem(id=str(uuid.uuid4()), evidence_pack_id=pack.id, **it_clean)
        db.add(row)
        persisted_items.append(row)

    db.commit()
    db.refresh(pack)
    return pack, persisted_items
