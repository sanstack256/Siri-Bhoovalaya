"""Stage 4 Bounded Specialist Agents (Sections 10.2 – 10.6).

Every agent:
- Operates under Orchestrator permission & budget guardrails.
- Treats PDF text, OCR, and external sources strictly as untrusted data.
- Produces a Pydantic v2 schema-validated output contract.
- Cannot silently mutate approved source data, invent traversal rules, or self-approve hypotheses.
"""

from collections.abc import Callable
from sqlalchemy.orm import Session

from siri_bhoovalaya.db.decode_models import DecodeRun
from siri_bhoovalaya.db.knowledge_models import GlyphVariant, Script, ScriptCharacter
from siri_bhoovalaya.db.stage4_models import (
    EvidencePack,
    EvidencePackItem,
    MatrixAnnotation,
    MatrixExemplar,
    MatrixPoemLink,
    PoemDocument,
    PoemTranscription,
    PoemVerse,
    ReferenceDocument,
    ReferenceDocumentPage,
)
from siri_bhoovalaya.stage4.agents.contracts import (
    CandidateHypothesisProposal,
    HypothesisAgentOutput,
    PDFMatrixAgentOutput,
    PoemAgentOutput,
    ResearchAgentOutput,
    ScriptAgentOutput,
    sanitize_untrusted_text,
)
from siri_bhoovalaya.stage4.pdf_reference import compare_matrix_to_exemplars
from siri_bhoovalaya.stage4.poem_corpus import search_poems
from siri_bhoovalaya.stage4.retrieval import build_evidence_pack


ToolExecutor = Callable[[str, str, dict, Callable[[], object]], object]


def run_pdf_matrix_reference_agent(
    db: Session,
    *,
    execute_tool: ToolExecutor,
    reference_document: ReferenceDocument | None,
    matrix_exemplar: MatrixExemplar | None,
) -> PDFMatrixAgentOutput:
    """Section 10.2 — PDF and Matrix Reference Agent."""
    agent = "pdf_matrix_reference_agent"
    visible_obs: list[str] = []
    unresolved_anns: list[dict] = []
    ambiguities: list[str] = []
    missing_explanations: list[str] = []
    exemplar_cmp = None
    links_out: list[dict] = []

    if reference_document is None:
        return PDFMatrixAgentOutput(
            ambiguities=["No ReferenceDocument attached to this research workflow."],
            missing_source_explanations=["Attach the ingested 69-page reference PDF before claiming source-backed visual provenance."],
        )

    doc_pages_count = execute_tool(
        agent,
        "inspect_reference_document",
        {"reference_document_id": reference_document.id},
        lambda: db.query(ReferenceDocumentPage)
        .filter(ReferenceDocumentPage.reference_document_id == reference_document.id)
        .count(),
    )
    visible_obs.append(
        f"Reference PDF '{reference_document.filename}' (sha256={reference_document.sha256[:12]}...) has {doc_pages_count}/{reference_document.page_count} inventoried pages."
    )

    if matrix_exemplar is not None:
        anns: list[MatrixAnnotation] = execute_tool(
            agent,
            "list_matrix_annotations",
            {"exemplar_id": matrix_exemplar.id},
            lambda: db.query(MatrixAnnotation).filter(MatrixAnnotation.exemplar_id == matrix_exemplar.id).all(),
        )
        visible_obs.append(
            f"PDF p.{matrix_exemplar.pdf_page_index} (printed: {matrix_exemplar.printed_page_number or 'unverified'}) "
            f"classified as {matrix_exemplar.layout_classification}; detected_dims=({matrix_exemplar.detected_rows}x{matrix_exemplar.detected_cols}), "
            f"verified_dims=({matrix_exemplar.verified_rows}x{matrix_exemplar.verified_cols})."
        )
        for a in anns[:15]:
            if a.interpretation_status == "UNRESOLVED":
                unresolved_anns.append(
                    {
                        "annotation_id": a.id,
                        "type": a.annotation_type,
                        "colour_hex": a.approximate_colour_hex,
                        "boundary": a.associated_boundary,
                        "status": a.interpretation_status,
                    }
                )
        if unresolved_anns:
            missing_explanations.append(
                f"{len(unresolved_anns)} visual marking(s) (yellow boundaries/highlights/colours/diagonals) remain UNRESOLVED; agent will not invent semantics."
            )

        exemplar_cmp = execute_tool(
            agent,
            "compare_matrix_exemplars",
            {"target_exemplar_id": matrix_exemplar.id},
            lambda: compare_matrix_to_exemplars(db, target_exemplar_id=matrix_exemplar.id, top_k=3),
        )
        links: list[MatrixPoemLink] = execute_tool(
            agent,
            "list_matrix_poem_links",
            {"exemplar_id": matrix_exemplar.id},
            lambda: db.query(MatrixPoemLink).filter(MatrixPoemLink.exemplar_id == matrix_exemplar.id).all(),
        )
        for lnk in links:
            links_out.append(
                {
                    "id": lnk.id,
                    "link_type": lnk.link_type,
                    "confirmation_status": lnk.confirmation_status,
                    "poem_document_id": lnk.poem_document_id,
                    "poem_verse_id": lnk.poem_verse_id,
                }
            )
            if lnk.confirmation_status != "SOURCE_CONFIRMED":
                ambiguities.append(
                    f"Matrix-to-poem link {lnk.id} ({lnk.link_type}) is {lnk.confirmation_status}, not confirmed."
                )
        for q in (matrix_exemplar.unresolved_questions_json or []):
            ambiguities.append(str(q))
    else:
        ambiguities.append("No MatrixExemplar selected for this workflow; visual layout comparison skipped.")

    return PDFMatrixAgentOutput(
        reference_document_id=reference_document.id,
        pdf_page_index=matrix_exemplar.pdf_page_index if matrix_exemplar else None,
        printed_page_number=matrix_exemplar.printed_page_number if matrix_exemplar else None,
        matrix_exemplar_id=matrix_exemplar.id if matrix_exemplar else None,
        layout_classification=matrix_exemplar.layout_classification if matrix_exemplar else None,
        visible_observations=visible_obs,
        unresolved_annotations=unresolved_anns,
        exemplar_comparison=exemplar_cmp,
        matrix_poem_links=links_out,
        ambiguities=ambiguities,
        missing_source_explanations=missing_explanations,
    )


def run_poem_kannada_text_agent(
    db: Session,
    *,
    execute_tool: ToolExecutor,
    poem_document: PoemDocument | None,
    candidate_query: str,
    include_synthetic: bool = False,
) -> PoemAgentOutput:
    """Section 10.3 — Poem and Kannada Text Agent."""
    agent = "poem_kannada_text_agent"
    clean_q, inj_warnings = sanitize_untrusted_text(candidate_query, max_len=300)

    total_verses = execute_tool(
        agent,
        "list_poem_verses",
        {"poem_document_id": poem_document.id if poem_document else None},
        lambda: db.query(PoemVerse)
        .filter(
            *(
                [PoemVerse.poem_document_id == poem_document.id]
                if poem_document is not None
                else []
            ),
            *([] if include_synthetic else [PoemVerse.is_synthetic_test.is_(False)]),
        )
        .all(),
    )
    reviewed_count = sum(1 for v in total_verses if v.reviewer_status in ("REVIEWED", "APPROVED"))

    search_res = execute_tool(
        agent,
        "search_poem_corpus",
        {"query": clean_q, "poem_document_id": poem_document.id if poem_document else None},
        lambda: search_poems(
            db,
            query=clean_q,
            poem_document_id=poem_document.id if poem_document else None,
            include_raw_ocr=True,
            include_transliteration=True,
            include_translation=True,
            include_synthetic=include_synthetic,
            limit=8,
        ),
    )

    ocr_notes: list[str] = list(inj_warnings)
    if reviewed_count == 0 and len(total_verses) > 0:
        ocr_notes.append(
            f"All {len(total_verses)} verses in the poem corpus currently have RAW_OCR_ONLY status; human review of Kannada diacritics is pending."
        )
    # Check alternative OCR disagreements on matched verses
    matched_ids = [m["verse_id"] for m in (search_res["exact_matches"] + search_res["near_and_partial_matches"])[:5]]
    if matched_ids:
        trans = execute_tool(
            agent,
            "compare_ocr_transcriptions",
            {"verse_ids": matched_ids},
            lambda: db.query(PoemTranscription).filter(PoemTranscription.poem_verse_id.in_(matched_ids)).all(),
        )
        by_v: dict[str, set[str]] = {}
        for t in trans:
            by_v.setdefault(t.poem_verse_id, set()).add(t.text_content[:120])
        disagree = sum(1 for s in by_v.values() if len(s) > 1)
        if disagree:
            ocr_notes.append(
                f"{disagree} matched verse(s) have differing primary vs alternative OCR candidates; inspect original page crops."
            )

    direct_note = (
        "Direct matches require exact alignment against human-reviewed Kannada text (>=4 chars). "
        "Near, partial, raw-OCR, phonetic, and short-syllable overlaps are interpretive and never establish historical decoding."
    )
    return PoemAgentOutput(
        poem_document_id=poem_document.id if poem_document else None,
        query_searched=clean_q,
        total_verses_in_corpus=len(total_verses),
        reviewed_verses_count=reviewed_count,
        exact_matches=search_res["exact_matches"],
        near_and_partial_matches=search_res["near_and_partial_matches"],
        ocr_ambiguity_notes=ocr_notes,
        direct_vs_interpretive_note=direct_note,
    )


def run_historical_research_agent(
    db: Session,
    *,
    execute_tool: ToolExecutor,
    workflow_id: str,
    query_text: str,
    matrix_exemplar_id: str | None,
    poem_document_id: str | None,
    max_items: int = 40,
    include_synthetic_poems: bool = False,
) -> tuple[ResearchAgentOutput, EvidencePack, list[EvidencePackItem]]:
    """Section 10.4 — Research Agent."""
    agent = "historical_research_agent"
    clean_q, _ = sanitize_untrusted_text(query_text, max_len=400)

    pack, items = execute_tool(
        agent,
        "build_evidence_pack",
        {"workflow_id": workflow_id, "query_text": clean_q, "max_items": max_items},
        lambda: build_evidence_pack(
            db,
            workflow_id=workflow_id,
            query_text=clean_q,
            matrix_exemplar_id=matrix_exemplar_id,
            poem_document_id=poem_document_id,
            max_items=max_items,
            include_synthetic_poems=include_synthetic_poems,
        ),
    )

    sup = sum(1 for i in items if i.evidence_category in ("DIRECT_SUPPORT", "CONTEXTUAL_SUPPORT"))
    con = sum(1 for i in items if i.evidence_category in ("DIRECT_CONTRADICTION", "CONTEXTUAL_CONTRADICTION"))
    gaps = [ns.get("coverage_limitation", "") for ns in (pack.negative_searches_json or []) if ns.get("coverage_limitation")]

    out = ResearchAgentOutput(
        evidence_pack_id=pack.id,
        corpus_snapshot_hash=pack.corpus_snapshot_hash,
        total_items=len(items),
        supporting_count=sup,
        contradicting_count=con,
        negative_search_count=len(pack.negative_searches_json or []),
        metadata_gaps=gaps,
    )
    return out, pack, items


def run_script_glyph_agent(
    db: Session,
    *,
    execute_tool: ToolExecutor,
    candidate_text: str | None,
) -> ScriptAgentOutput:
    """Section 10.5 — Script & Glyph Agent. Never infers language identity from script identity."""
    agent = "script_glyph_agent"
    clean_text, warnings = sanitize_untrusted_text(candidate_text or "", max_len=500)

    detected_scripts: list[str] = []
    if any("\u0C80" <= ch <= "\u0CFF" for ch in clean_text):
        detected_scripts.append("Kannada")
    if any("\u0900" <= ch <= "\u097F" for ch in clean_text):
        detected_scripts.append("Devanagari / Nagari")
    if any("\u0B80" <= ch <= "\u0BFF" for ch in clean_text):
        detected_scripts.append("Tamil")
    if any("\u0C00" <= ch <= "\u0C7F" for ch in clean_text):
        detected_scripts.append("Telugu")
    if any(ch.isdigit() for ch in clean_text):
        detected_scripts.append("Arabic-Indic/ASCII Numerals")
    if not detected_scripts:
        detected_scripts.append("Undetermined / Empty")

    scripts: list[Script] = execute_tool(
        agent,
        "inspect_script_catalogue",
        {"detected": detected_scripts},
        lambda: db.query(Script).all(),
    )
    matched_scripts: list[dict] = []
    for s in scripts:
        for ds in detected_scripts:
            if ds.split()[0].lower() in s.canonical_name.lower():
                matched_scripts.append(
                    {
                        "script_id": s.id,
                        "canonical_name": s.canonical_name,
                        "reviewer_status": s.reviewer_status,
                        "unicode_status": s.unicode_status,
                    }
                )
                break

    char_count = execute_tool(
        agent,
        "inspect_glyph_variants",
        {},
        lambda: {"script_characters": db.query(ScriptCharacter).count(), "glyph_variants": db.query(GlyphVariant).count()},
    )
    ambiguities = list(warnings)
    if char_count["glyph_variants"] == 0:
        ambiguities.append(
            "Stage 2 GlyphVariant catalogue currently has 0 exemplar-linked glyph variants; palaeographic dating and scribal disambiguation cannot be claimed yet."
        )

    return ScriptAgentOutput(
        detected_scripts_in_output=detected_scripts,
        matching_stage2_scripts=matched_scripts,
        visual_ambiguities=ambiguities,
    )


def run_hypothesis_agent(
    *,
    execute_tool: ToolExecutor,
    decode_run: DecodeRun | None,
    pdf_out: PDFMatrixAgentOutput,
    poem_out: PoemAgentOutput,
    script_out: ScriptAgentOutput,
    evidence_items: list[EvidencePackItem],
    max_hypotheses: int = 4,
) -> HypothesisAgentOutput:
    """Section 10.6 & 11 — Hypothesis Agent generating a bounded set of competing interpretations
    with explicit assumptions, unresolved questions, and separate soft-evidence dimensions.

    Cannot accept its own hypotheses; explicitly recommends abstention when evidence is insufficient.
    """
    agent = "hypothesis_agent"
    cand_text = (decode_run.output_text if decode_run else None) or poem_out.query_searched or None
    exact_hits = poem_out.exact_matches or []
    near_hits = poem_out.near_and_partial_matches or []

    sup_ids = [i.id for i in evidence_items if i.evidence_category in ("DIRECT_SUPPORT", "CONTEXTUAL_SUPPORT")]
    con_ids = [i.id for i in evidence_items if i.evidence_category in ("DIRECT_CONTRADICTION", "CONTEXTUAL_CONTRADICTION")]

    top_poem_type = "NOT_FOUND"
    rel_verses: list[dict] = []
    poem_sim_score = 0.0
    if exact_hits:
        top_poem_type = "EXACT"
        rel_verses = exact_hits[:3]
        poem_sim_score = float(exact_hits[0].get("similarity_score", 1.0))
    elif near_hits:
        top_poem_type = str(near_hits[0].get("match_type", "PARTIAL"))
        rel_verses = near_hits[:3]
        poem_sim_score = float(near_hits[0].get("similarity_score", 0.5))

    primary_script = script_out.detected_scripts_in_output[0] if script_out.detected_scripts_in_output else "Undetermined"
    visual_fit = (
        float(pdf_out.exemplar_comparison["closest_exemplar"]["overall_visual_similarity"])
        if (pdf_out.exemplar_comparison and pdf_out.exemplar_comparison.get("closest_exemplar"))
        else None
    )

    base_assumptions: list[str] = []
    if decode_run is None:
        base_assumptions.append("No Stage 3 DecodeRun supplied; candidate sequence is not mechanically derived from a validated matrix traversal.")
    else:
        mf = decode_run.input_manifest_json or {}
        if mf.get("is_synthetic_test_plugin"):
            base_assumptions.append(
                f"Traversal uses synthetic test plugin '{mf.get('plugin_name')}', NOT an established historical Bandha."
            )
        if not decode_run.mapping_version_id:
            base_assumptions.append("No approved numeric-to-Mula-Varna mapping version was applied.")
    if pdf_out.unresolved_annotations:
        base_assumptions.append(
            f"{len(pdf_out.unresolved_annotations)} visual annotation(s) on the source PDF page remain unresolved."
        )

    unresolved_qs = list(pdf_out.ambiguities[:4]) + list(poem_out.ocr_ambiguity_notes[:3]) + list(script_out.visual_ambiguities[:2])

    proposals: list[CandidateHypothesisProposal] = []

    # Competing Hypothesis 1: Primary Early/Old Kannada candidate (grounded in Stage 3 + poem corpus)
    proposals.append(
        CandidateHypothesisProposal(
            rank_order=1,
            candidate_text=cand_text,
            candidate_language_variety="Old Kannada / Early Kannada (research candidate)",
            candidate_script=primary_script,
            poem_match_type=top_poem_type,
            relevant_poem_verses=rel_verses,
            supporting_evidence_item_ids=sup_ids[:10],
            contradicting_evidence_item_ids=con_ids[:10],
            assumptions=base_assumptions
            + ["Assumes supplied poem corpus represents a relevant Kannada verse comparandum for Adhyaya 1."],
            unresolved_questions=unresolved_qs
            + ["Requires specialist verification of Mula-Varna mapping and Bandha start position."],
            soft_evidence_scores={
                "visual_exemplar_similarity": visual_fit,
                "poem_similarity": round(poem_sim_score, 3),
                "script_fit": 0.7 if script_out.matching_stage2_scripts else 0.2,
                "linguistic_fit": None,
                "temporal_fit": None,
                "regional_fit": None,
                "counter_evidence_count": len(con_ids),
                "calibration_note": "Un-calibrated descriptive scores; NOT probabilities and cannot override hard constraints.",
            },
        )
    )

    # Competing Hypothesis 2: Alternative Jain Prakrit / Sanskrit in Kannada script candidate
    # (Explicitly preserves non-Kannada hypothesis per Siri Bhoovalaya multilingual tradition & PDF p.69!)
    if max_hypotheses >= 2:
        proposals.append(
            CandidateHypothesisProposal(
                rank_order=2,
                candidate_text=cand_text,
                candidate_language_variety="Jain Literary Prakrit / Sanskrit (alternative comparative candidate)",
                candidate_script=primary_script,
                poem_match_type="INTERPRETIVE" if rel_verses else "NOT_FOUND",
                relevant_poem_verses=[],
                supporting_evidence_item_ids=[],
                contradicting_evidence_item_ids=con_ids[:10],
                assumptions=base_assumptions
                + [
                    "Assumes Kannada-script phonetic output may represent a Prakrit or Sanskrit passage (note PDF p.69 contains Prakrit and Sanskrit sections).",
                    "Does NOT infer language identity from Kannada script alone.",
                ],
                unresolved_questions=unresolved_qs
                + ["No reviewed Prakrit/Sanskrit lexical or morphological witness currently matches this sequence in Stage 2."],
                soft_evidence_scores={
                    "visual_exemplar_similarity": visual_fit,
                    "poem_similarity": 0.0,
                    "script_fit": 0.5,
                    "linguistic_fit": None,
                    "temporal_fit": None,
                    "regional_fit": None,
                    "counter_evidence_count": len(con_ids),
                    "calibration_note": "Un-calibrated descriptive scores; comparative alternative retained to prevent premature convergence.",
                },
            )
        )

    # Competing Hypothesis 3: Explicit Abstention / Unresolved Mechanical Sequence
    if max_hypotheses >= 3:
        proposals.append(
            CandidateHypothesisProposal(
                rank_order=3,
                candidate_text=cand_text,
                candidate_language_variety="UNRESOLVED / ABSTAIN",
                candidate_script=primary_script,
                poem_match_type="NOT_FOUND",
                relevant_poem_verses=[],
                supporting_evidence_item_ids=[],
                contradicting_evidence_item_ids=con_ids[:10],
                assumptions=["Treats the output strictly as an unverified mechanical sequence pending documented Bandha, approved Mula-Varna mapping, and reviewed poem transcription."],
                unresolved_questions=unresolved_qs,
                soft_evidence_scores={
                    "visual_exemplar_similarity": visual_fit,
                    "poem_similarity": 0.0,
                    "script_fit": None,
                    "counter_evidence_count": len(con_ids),
                    "calibration_note": "Baseline null/abstention hypothesis.",
                },
            )
        )

    abstention_rec = not (
        decode_run is not None
        and decode_run.validation_json.get("valid") is True
        and top_poem_type == "EXACT"
        and len(sup_ids) > 0
    )

    out = execute_tool(
        agent,
        "propose_hypotheses",
        {"count": len(proposals), "abstention_recommended": abstention_rec},
        lambda: HypothesisAgentOutput(
            proposals=proposals[:max_hypotheses],
            abstention_recommended=abstention_rec,
            rationale=(
                "Generated competing interpretations including Old Kannada, Prakrit/Sanskrit comparative alternative, "
                "and baseline abstention hypothesis. Agent cannot self-approve any candidate."
            ),
        ),
    )
    return out
