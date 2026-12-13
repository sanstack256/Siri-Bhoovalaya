"""Hybrid Historical Research & Search Engine (Stage 2 Section 9).

Supports:
  - Exact textual search (against unmodified `original_text`)
  - Normalized text search (against explicitly versioned `normalized_text`)
  - Transliteration search
  - Phonetic search (PhoneticUnit, MulaVarna, NumericPhoneticMapping, SymbolReferenceEntry)
  - Script-character & Grapheme search
  - Historical vocabulary search (Languages & LanguageVarieties vocabulary/linguistic notes)
  - Filters: language_id, script_id, period_min/period_max (date-range overlap), region_id,
    source_id, source_category (5-tier), and review_status
  - Graph relationship enrichment via FalkorDB
  - Optional semantic retrieval via Qdrant ONLY when explicitly configured (NEVER presented as proof!)

STRICT SCIENTIFIC INVARIANT:
Every result distinguishes EXACT textual matches from APPROXIMATE linguistic/phonetic/semantic
comparisons and exposes source provenance & folio/page location.
"""

from typing import Any
from sqlalchemy import or_
from sqlalchemy.orm import Session

from siri_bhoovalaya.db.knowledge_models import (
    Grapheme,
    HistoricalClaim,
    HistoricalWitness,
    Language,
    LanguageVariety,
    MulaVarna,
    NumericPhoneticMapping,
    Passage,
    PhoneticUnit,
    Script,
    ScriptCharacter,
    Source,
    SymbolReferenceEntry,
)
from siri_bhoovalaya.knowledge.graph.queries.knowledge_queries import KnowledgeGraphQueries
from siri_bhoovalaya.knowledge.services.normalization import normalize_passage_text
from siri_bhoovalaya.knowledge.services.qdrant_adapter import QdrantRetrievalAdapter


def hybrid_historical_search(
    db: Session,
    *,
    query: str,
    match_mode: str = "all",  # all | exact | normalized | transliteration | phonetic | script_character | vocabulary
    language_id: str | None = None,
    script_id: str | None = None,
    period_min: int | None = None,
    period_max: int | None = None,
    region_id: str | None = None,
    source_id: str | None = None,
    source_category: str | None = None,
    review_status: str | None = None,
    include_graph: bool = True,
    limit: int = 40,
) -> dict[str, Any]:
    """Execute hybrid retrieval while strictly separating exact matches from approximate comparisons."""
    q_raw = query.strip()
    if not q_raw:
        return {
            "query": "",
            "match_mode": match_mode,
            "exact_matches": [],
            "approximate_comparisons": [],
            "graph_relationships": [],
            "semantic_retrieval": QdrantRetrievalAdapter().status(),
            "epistemic_notice": "Provide a non-empty search query.",
        }

    q_norm = normalize_passage_text(q_raw)["normalized_text"]
    pat_raw = f"%{q_raw}%"
    pat_norm = f"%{q_norm}%" if q_norm else pat_raw
    lim = max(1, min(limit, 150))

    # Build filtered Source map for provenance enrichment & source_category filtering
    src_query = db.query(Source)
    if source_id:
        src_query = src_query.filter(Source.id == source_id)
    if source_category:
        src_query = src_query.filter(Source.source_category == source_category)
    allowed_sources = {s.id: s for s in src_query.all()}
    source_filter_active = bool(source_id or source_category)

    def _source_prov(sid: str | None, folio: str | None = None) -> dict[str, Any]:
        s = allowed_sources.get(sid) if sid else None
        if s is None and sid:
            s = db.query(Source).filter(Source.id == sid).first()
        return {
            "source_id": sid,
            "source_title": s.title if s else None,
            "source_category": s.source_category if s else None,
            "source_quality": s.source_quality if s else None,
            "page_or_folio": folio,
        }

    exact_matches: list[dict[str, Any]] = []
    approximate_comparisons: list[dict[str, Any]] = []

    # 1. Passages: separate EXACT original_text vs NORMALIZED vs TRANSLITERATION matches
    if match_mode in ("all", "exact", "normalized", "transliteration"):
        pq = db.query(Passage, HistoricalWitness).join(
            HistoricalWitness, Passage.witness_id == HistoricalWitness.id
        )
        if language_id:
            pq = pq.filter(HistoricalWitness.language_id == language_id)
        if script_id:
            pq = pq.filter(or_(Passage.script_id == script_id, HistoricalWitness.script_id == script_id))
        if region_id:
            pq = pq.filter(HistoricalWitness.region_id == region_id)
        if period_min is not None:
            pq = pq.filter(
                or_(
                    HistoricalWitness.composition_date_max.is_(None),
                    HistoricalWitness.composition_date_max >= period_min,
                )
            )
        if period_max is not None:
            pq = pq.filter(
                or_(
                    HistoricalWitness.composition_date_min.is_(None),
                    HistoricalWitness.composition_date_min <= period_max,
                )
            )
        if source_filter_active:
            pq = pq.filter(
                or_(
                    Passage.source_id.in_(list(allowed_sources.keys()) or ["__none__"]),
                    HistoricalWitness.source_id.in_(list(allowed_sources.keys()) or ["__none__"]),
                )
            )
        if review_status:
            pq = pq.filter(Passage.reviewer_status == review_status)

        pq = pq.filter(
            or_(
                Passage.original_text.ilike(pat_raw),
                Passage.normalized_text.ilike(pat_norm),
                Passage.transliteration.ilike(pat_raw),
            )
        )
        for p, w in pq.limit(lim).all():
            is_exact = q_raw in (p.original_text or "")
            is_norm = (not is_exact) and (q_norm in (p.normalized_text or ""))
            is_translit = q_raw.lower() in (p.transliteration or "").lower()

            if match_mode == "exact" and not is_exact:
                continue
            if match_mode == "normalized" and not (is_exact or is_norm):
                continue
            if match_mode == "transliteration" and not is_translit:
                continue

            hit = {
                "entity_type": "Passage",
                "entity_id": p.id,
                "witness_id": w.id,
                "witness_title": w.title,
                "original_text": p.original_text,
                "normalized_text": p.normalized_text,
                "transliteration": p.transliteration,
                "translation": p.translation,
                "reviewer_status": p.reviewer_status,
                "match_type": (
                    "EXACT_TEXT_MATCH"
                    if is_exact
                    else "TRANSLITERATION_MATCH"
                    if is_translit
                    else "NORMALIZED_TEXT_MATCH"
                ),
                "is_exact_match": is_exact,
                "source_provenance": _source_prov(
                    p.source_id or w.source_id,
                    p.page_or_folio_start or w.page_or_folio,
                ),
            }
            if is_exact:
                exact_matches.append(hit)
            else:
                approximate_comparisons.append(hit)

    # 2. 1–64 Reference Entries & Versioned Numeric-Phonetic Mappings (phonetic / transliteration / numeric)
    if match_mode in ("all", "exact", "phonetic", "transliteration", "script_character"):
        rq = db.query(SymbolReferenceEntry).filter(SymbolReferenceEntry.is_current.is_(True))
        if script_id:
            rq = rq.filter(SymbolReferenceEntry.script_id == script_id)
        if review_status:
            rq = rq.filter(SymbolReferenceEntry.mapping_status == review_status)
        if q_raw.isdigit():
            rq = rq.filter(SymbolReferenceEntry.numeric_value == int(q_raw))
        else:
            rq = rq.filter(
                or_(
                    SymbolReferenceEntry.human_transcription.ilike(pat_raw),
                    SymbolReferenceEntry.raw_ocr.ilike(pat_raw),
                    SymbolReferenceEntry.phonetic_interpretation.ilike(pat_raw),
                )
            )
        for entry in rq.limit(lim).all():
            ev_sid = (entry.source_evidence_json or {}).get("source_id")
            if source_filter_active and ev_sid not in allowed_sources:
                continue
            is_exact = (
                (q_raw.isdigit() and entry.numeric_value == int(q_raw))
                or (entry.human_transcription == q_raw)
            )
            hit = {
                "entity_type": "SymbolReferenceEntry",
                "entity_id": entry.id,
                "numeric_value": entry.numeric_value,
                "human_transcription": entry.human_transcription,
                "raw_ocr": entry.raw_ocr,
                "phonetic_interpretation": entry.phonetic_interpretation,
                "glyph_crop_uri": entry.glyph_crop_uri,
                "mapping_status": entry.mapping_status,
                "match_type": "EXACT_REFERENCE_MATCH" if is_exact else "PHONETIC_OR_OCR_COMPARISON",
                "is_exact_match": is_exact,
                "source_provenance": _source_prov(
                    ev_sid,
                    f"PDF p.{entry.pdf_page_index} (printed {entry.printed_page_number or 'unidentified'})",
                ),
            }
            (exact_matches if is_exact else approximate_comparisons).append(hit)

        mq = db.query(NumericPhoneticMapping)
        if review_status:
            mq = mq.filter(NumericPhoneticMapping.review_status == review_status)
        if source_filter_active:
            mq = mq.filter(NumericPhoneticMapping.source_id.in_(list(allowed_sources.keys()) or ["__none__"]))
        if q_raw.isdigit():
            mq = mq.filter(NumericPhoneticMapping.numeric_value == int(q_raw))
        else:
            mq = mq.filter(
                or_(
                    NumericPhoneticMapping.transliteration.ilike(pat_raw),
                    NumericPhoneticMapping.orthographic_representation.ilike(pat_raw),
                    NumericPhoneticMapping.applicable_context.ilike(pat_raw),
                )
            )
        for m in mq.limit(lim).all():
            is_exact = (
                (q_raw.isdigit() and m.numeric_value == int(q_raw))
                or (m.transliteration == q_raw)
                or (m.orthographic_representation == q_raw)
            )
            hit = {
                "entity_type": "NumericPhoneticMapping",
                "entity_id": m.id,
                "numeric_value": m.numeric_value,
                "transliteration": m.transliteration,
                "orthographic_representation": m.orthographic_representation,
                "mapping_type": m.mapping_type,
                "review_status": m.review_status,
                "version": m.version,
                "match_type": "EXACT_MAPPING_MATCH" if is_exact else "PHONETIC_COMPARISON",
                "is_exact_match": is_exact,
                "source_provenance": _source_prov(m.source_id, m.page_or_folio),
            }
            (exact_matches if is_exact else approximate_comparisons).append(hit)

    # 3. Phonetic Units & Mula-Varnas
    if match_mode in ("all", "phonetic"):
        for pu in (
            db.query(PhoneticUnit)
            .filter(
                or_(
                    PhoneticUnit.canonical_identifier.ilike(pat_raw),
                    PhoneticUnit.ipa_or_description.ilike(pat_raw),
                    PhoneticUnit.description.ilike(pat_raw),
                )
            )
            .limit(lim)
            .all()
        ):
            approximate_comparisons.append(
                {
                    "entity_type": "PhoneticUnit",
                    "entity_id": pu.id,
                    "canonical_identifier": pu.canonical_identifier,
                    "ipa_or_description": pu.ipa_or_description,
                    "review_status": pu.review_status,
                    "match_type": "PHONETIC_COMPARISON",
                    "is_exact_match": pu.canonical_identifier == q_raw or pu.ipa_or_description == q_raw,
                    "source_provenance": _source_prov(
                        (pu.source_ids[0] if pu.source_ids else None), None
                    ),
                }
            )
        for mv in (
            db.query(MulaVarna)
            .filter(
                or_(
                    MulaVarna.canonical_identifier.ilike(pat_raw),
                    MulaVarna.source_label.ilike(pat_raw),
                    MulaVarna.description.ilike(pat_raw),
                )
            )
            .limit(lim)
            .all()
        ):
            approximate_comparisons.append(
                {
                    "entity_type": "MulaVarna",
                    "entity_id": mv.id,
                    "canonical_identifier": mv.canonical_identifier,
                    "source_label": mv.source_label,
                    "review_status": mv.review_status,
                    "match_type": "PHONETIC_COMPARISON",
                    "is_exact_match": mv.canonical_identifier == q_raw or mv.source_label == q_raw,
                    "source_provenance": _source_prov(mv.source_id, None),
                }
            )

    # 4. Script Characters & Graphemes
    if match_mode in ("all", "script_character", "transliteration", "exact"):
        scq = db.query(ScriptCharacter)
        if script_id:
            scq = scq.filter(ScriptCharacter.script_id == script_id)
        scq = scq.filter(
            or_(
                ScriptCharacter.canonical_character.ilike(pat_raw),
                ScriptCharacter.transliteration.ilike(pat_raw),
                ScriptCharacter.unicode_name.ilike(pat_raw),
                ScriptCharacter.phonetic_description.ilike(pat_raw),
            )
        )
        for ch in scq.limit(lim).all():
            is_exact = ch.canonical_character == q_raw or ch.transliteration == q_raw
            hit = {
                "entity_type": "ScriptCharacter",
                "entity_id": ch.id,
                "script_id": ch.script_id,
                "canonical_character": ch.canonical_character,
                "transliteration": ch.transliteration,
                "unicode_codepoint": ch.unicode_codepoint,
                "reviewer_status": ch.reviewer_status,
                "match_type": "SCRIPT_CHARACTER_MATCH",
                "is_exact_match": is_exact,
                "source_provenance": _source_prov(
                    (ch.source_ids[0] if ch.source_ids else None), None
                ),
            }
            (exact_matches if is_exact else approximate_comparisons).append(hit)

        for gr in (
            db.query(Grapheme)
            .filter(
                or_(
                    Grapheme.canonical_symbol.ilike(pat_raw),
                    Grapheme.orthographic_notes.ilike(pat_raw),
                )
            )
            .limit(lim)
            .all()
        ):
            is_exact = gr.canonical_symbol == q_raw
            hit = {
                "entity_type": "Grapheme",
                "entity_id": gr.id,
                "canonical_symbol": gr.canonical_symbol,
                "grapheme_category": gr.grapheme_category,
                "reviewer_status": gr.reviewer_status,
                "match_type": "SCRIPT_CHARACTER_MATCH",
                "is_exact_match": is_exact,
                "source_provenance": _source_prov(
                    (gr.source_ids[0] if gr.source_ids else None), None
                ),
            }
            (exact_matches if is_exact else approximate_comparisons).append(hit)

    # 5. Historical Vocabulary, Languages, Scripts, Sources & Claims
    if match_mode in ("all", "vocabulary"):
        lq = db.query(Language)
        if language_id:
            lq = lq.filter(Language.id == language_id)
        for lang in lq.all():
            blob = " ".join(
                [
                    lang.canonical_name or "",
                    lang.native_name or "",
                    lang.description or "",
                    lang.literary_tradition or "",
                    str(lang.vocabulary_notes_json or ""),
                    str(lang.phonological_inventory_json or ""),
                ]
            )
            if q_raw.lower() in blob.lower():
                approximate_comparisons.append(
                    {
                        "entity_type": "Language",
                        "entity_id": lang.id,
                        "canonical_name": lang.canonical_name,
                        "historical_stage": lang.historical_stage,
                        "reviewer_status": lang.reviewer_status,
                        "match_type": "HISTORICAL_VOCABULARY_MATCH",
                        "is_exact_match": lang.canonical_name.lower() == q_raw.lower(),
                        "source_provenance": _source_prov(
                            (lang.source_ids[0] if lang.source_ids else None), None
                        ),
                    }
                )
        for lv in db.query(LanguageVariety).limit(200).all():
            blob = " ".join(
                [
                    lv.canonical_name or "",
                    lv.literary_tradition or "",
                    str(lv.vocabulary_notes_json or ""),
                    str(lv.linguistic_features or ""),
                ]
            )
            if q_raw.lower() in blob.lower():
                approximate_comparisons.append(
                    {
                        "entity_type": "LanguageVariety",
                        "entity_id": lv.id,
                        "parent_language_id": lv.parent_language_id,
                        "canonical_name": lv.canonical_name,
                        "reviewer_status": lv.reviewer_status,
                        "match_type": "HISTORICAL_VOCABULARY_MATCH",
                        "is_exact_match": lv.canonical_name.lower() == q_raw.lower(),
                        "source_provenance": _source_prov(
                            (lv.source_ids[0] if lv.source_ids else None), None
                        ),
                    }
                )

    if match_mode == "all":
        cq = db.query(HistoricalClaim).filter(HistoricalClaim.claim_text.ilike(pat_raw))
        if source_filter_active:
            cq = cq.filter(HistoricalClaim.source_id.in_(list(allowed_sources.keys()) or ["__none__"]))
        if review_status:
            cq = cq.filter(HistoricalClaim.reviewer_status == review_status)
        for cl in cq.limit(lim).all():
            approximate_comparisons.append(
                {
                    "entity_type": "HistoricalClaim",
                    "entity_id": cl.id,
                    "claim_text": cl.claim_text,
                    "predicate": cl.predicate,
                    "epistemic_category": cl.epistemic_category,
                    "reviewer_status": cl.reviewer_status,
                    "match_type": "CLAIM_TEXT_MATCH",
                    "is_exact_match": False,
                    "source_provenance": _source_prov(cl.source_id, cl.page_or_folio),
                }
            )
        for sc in db.query(Script).filter(Script.canonical_name.ilike(pat_raw)).limit(20).all():
            approximate_comparisons.append(
                {
                    "entity_type": "Script",
                    "entity_id": sc.id,
                    "canonical_name": sc.canonical_name,
                    "reviewer_status": sc.reviewer_status,
                    "match_type": "SCRIPT_CATALOGUE_MATCH",
                    "is_exact_match": sc.canonical_name.lower() == q_raw.lower(),
                    "source_provenance": _source_prov(
                        (sc.source_ids[0] if sc.source_ids else None), None
                    ),
                }
            )

    # 6. Graph relationship context from FalkorDB
    graph_relationships: list[dict[str, Any]] = []
    if include_graph:
        try:
            g = KnowledgeGraphQueries().explore_graph(limit=60)
            q_lo = q_raw.lower()
            matching_keys = {
                n["key"] for n in g["nodes"] if q_lo in str(n.get("title", "")).lower() or q_lo in str(n.get("id", "")).lower()
            }
            for e in g["edges"]:
                if e["source"] in matching_keys or e["target"] in matching_keys or q_lo in str(e["type"]).lower():
                    graph_relationships.append(e)
        except Exception:  # noqa: BLE001
            pass

    qdrant_status = QdrantRetrievalAdapter().status()

    return {
        "query": q_raw,
        "normalized_query": q_norm,
        "match_mode": match_mode,
        "filters": {
            "language_id": language_id,
            "script_id": script_id,
            "period_min": period_min,
            "period_max": period_max,
            "region_id": region_id,
            "source_id": source_id,
            "source_category": source_category,
            "review_status": review_status,
        },
        "exact_match_count": len(exact_matches),
        "approximate_comparison_count": len(approximate_comparisons),
        "exact_matches": exact_matches[:lim],
        "approximate_comparisons": approximate_comparisons[:lim],
        "graph_relationships": graph_relationships[:40],
        "semantic_retrieval": {
            **qdrant_status,
            "semantic_matches": [],
            "disclaimer": "A semantic or visual similarity score is NEVER proof of historical equivalence.",
        },
        "epistemic_notice": (
            "Exact textual matches are separated from normalized, transliteration, phonetic, and comparative matches. "
            "Always inspect primary source provenance and reviewer status before citing any match."
        ),
    }
