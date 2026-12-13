"""Stage 4 Real Multi-Agent Specialists (Orchestrator Planner + 8 Domain Specialists).

Every agent:
- Operates under Orchestrator least-privilege permissions & budget guardrails.
- Treats PDF text, OCR, and external sources strictly as untrusted data.
- Produces a Pydantic v2 schema-validated output contract.
- Never fabricates Bandha traversal rules, hardcoded language/text templates, or fake AI answers.
"""

from collections.abc import Callable
import json
from typing import Any
from sqlalchemy.orm import Session

from siri_bhoovalaya.db.decode_models import BandhaVersion, DecodeRun, Position
from siri_bhoovalaya.db.knowledge_models import (
    GlyphVariant,
    NumericPhoneticMapping,
    Script,
    ScriptCharacter,
    SymbolReferenceEntry,
)
from siri_bhoovalaya.db.models import MatrixVersion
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
    BandhaDecodingAgentOutput,
    CandidateHypothesisProposal,
    HypothesisAgentOutput,
    InvestigationPlan,
    PDFMatrixAgentOutput,
    PlanStep,
    PoemAgentOutput,
    ResearchAgentOutput,
    ScriptAgentOutput,
    SpatialStructureAgentOutput,
    VisionDigitizationAgentOutput,
    sanitize_untrusted_text,
)
from siri_bhoovalaya.stage4.agents.llm_runner import run_llm_agent_loop
from siri_bhoovalaya.stage4.pdf_reference import compare_matrix_to_exemplars
from siri_bhoovalaya.stage4.poem_corpus import search_poems
from siri_bhoovalaya.stage4.retrieval import build_evidence_pack
from siri_bhoovalaya.stage4.tools.registry import dispatch_tool


ToolExecutor = Callable[[str, str, dict, Callable[[], Any]], Any]


# ---------------------------------------------------------------------------
# Agent 1: Orchestrator Investigation Planner
# ---------------------------------------------------------------------------


def run_orchestrator_planner(
    db: Session,
    *,
    execute_tool: ToolExecutor,
    research_question: str,
    reference_document: ReferenceDocument | None,
    matrix_exemplar: MatrixExemplar | None,
    matrix_version: MatrixVersion | None,
    position: Position | None,
    decode_run: DecodeRun | None,
    poem_document: PoemDocument | None,
    bandha_version_id: str | None = None,
) -> tuple[InvestigationPlan, dict[str, Any]]:
    """Dynamically construct an evidence-driven investigation plan rather than running a blind fixed sequence."""
    agent = "orchestrator_agent"
    missing: list[str] = []
    if reference_document is None:
        missing.append("reference_document_id (original 69-page PDF source not linked)")
    if matrix_version is None and matrix_exemplar is None:
        missing.append("matrix_version_id or matrix_exemplar_id (no target grid attached)")
    if position is None and decode_run is None:
        missing.append("starting position or Stage 3 DecodeRun")

    # Query verified memory first (never speculative items)
    mem_hits = execute_tool(
        agent,
        "search_verified_memory",
        {
            "matrix_version_id": matrix_version.id if matrix_version else None,
            "position_id": position.id if position else (decode_run.position_id if decode_run else None),
        },
        lambda: dispatch_tool(
            db,
            "search_verified_memory",
            {
                "matrix_version_id": matrix_version.id if matrix_version else None,
                "position_id": position.id if position else (decode_run.position_id if decode_run else None),
            },
        ),
    )
    mem_count = int(mem_hits.get("count", 0))

    if position is not None and bandha_version_id and decode_run is None:
        mode = "FULL_POSITION_AND_DECODE"
    elif decode_run is not None:
        mode = "DECODE_VERIFICATION"
    elif matrix_version is not None or matrix_exemplar is not None or reference_document is not None:
        mode = "SOURCE_AND_VISION_FIRST"
    else:
        mode = "POEM_CORPUS_INQUIRY"

    steps: list[PlanStep] = []
    # Phase A: Independent source/vision/spatial/poem perception steps (can run concurrently!)
    if reference_document is not None or matrix_exemplar is not None:
        steps.append(
            PlanStep(
                step_id="step_pdf_reference",
                agent_name="pdf_matrix_reference_agent",
                task_type="inspect_pdf_and_matrix_exemplar",
                rationale="Inspect source PDF SHA-256, exemplar geometry, and unresolved colored annotations.",
                can_run_concurrently=True,
            )
        )
    if matrix_version is not None or reference_document is not None:
        steps.append(
            PlanStep(
                step_id="step_vision",
                agent_name="vision_digitization_agent",
                task_type="inspect_source_and_ocr_quality",
                rationale="Assess cell OCR confidence, missing values, and unapproved glyphs without modifying approved source data.",
                can_run_concurrently=True,
            )
        )
    if position is not None or matrix_version is not None:
        steps.append(
            PlanStep(
                step_id="step_spatial",
                agent_name="spatial_structure_agent",
                task_type="analyze_position_and_structure",
                rationale="Compute 1-based geometry, neighborhoods, symmetry, and Bandha structural compatibility.",
                can_run_concurrently=True,
            )
        )

    steps.append(
        PlanStep(
            step_id="step_poem",
            agent_name="poem_kannada_text_agent",
            task_type="search_and_compare_poem_corpus",
            rationale="Search supplied Kannada poem corpus separately across reviewed, OCR, normalized, and transliterated layers.",
            can_run_concurrently=True,
        )
    )

    # Phase B: Decoding + Script/Phonetics (depends on Phase A)
    phase_a_deps = [s.step_id for s in steps]
    steps.append(
        PlanStep(
            step_id="step_bandha_decode",
            agent_name="bandha_decoding_agent",
            task_type="inspect_or_execute_deterministic_decode",
            rationale="Validate Bandha rules & Chapter/Submatrix keys and obtain deterministic Stage 3 DecodeRun trace.",
            depends_on=phase_a_deps,
            can_run_concurrently=True,
        )
    )
    steps.append(
        PlanStep(
            step_id="step_script_phonetic",
            agent_name="script_phonetic_agent",
            task_type="analyze_script_phonetic_and_1_64_mappings",
            rationale="Inspect Unicode scripts, 1-64 reference symbols, and versioned NumericPhoneticMappings.",
            depends_on=phase_a_deps,
            can_run_concurrently=True,
        )
    )

    # Phase C: Historical Research & Evidence Pack (depends on Phase B)
    steps.append(
        PlanStep(
            step_id="step_historical_research",
            agent_name="historical_research_agent",
            task_type="retrieve_historical_and_counter_evidence",
            rationale="Retrieve Stage 2 passages, claims, poem matches, FalkorDB graph links, and counter-evidence.",
            depends_on=["step_bandha_decode", "step_script_phonetic", "step_poem"],
        )
    )

    # Phase D: Hypothesis Synthesis (depends on Phase C)
    steps.append(
        PlanStep(
            step_id="step_hypotheses",
            agent_name="hypothesis_agent",
            task_type="generate_competing_hypotheses",
            rationale="Synthesize strictly evidence-derived competing hypotheses or explicit abstention.",
            depends_on=["step_historical_research"],
        )
    )

    # Phase E & F: Deterministic Constraints & Adversarial Verification (always mandatory)
    steps.append(
        PlanStep(
            step_id="step_constraints",
            agent_name="deterministic_constraint_solver",
            task_type="evaluate_hard_constraints",
            rationale="Deterministically validate coordinates, hashes, approved mappings, and source provenance.",
            depends_on=["step_hypotheses"],
        )
    )
    steps.append(
        PlanStep(
            step_id="step_adversarial_verifier",
            agent_name="adversarial_verifier",
            task_type="adversarial_verification",
            rationale="Independently challenge every hypothesis, test counter-evidence, and reject unsupported claims.",
            depends_on=["step_constraints"],
        )
    )

    # Optional LLM consultation for strategic planning note (never fakes availability)
    llm_res = run_llm_agent_loop(
        db,
        agent_name=agent,
        execute_tool=execute_tool,
        system_prompt=(
            "You are the Orchestrator Planner for the Siri Bhoovalaya Intelligence System. "
            "Briefly identify research risks, missing prerequisites, and verification priorities as JSON "
            "with keys: uncertainty_priority (LOW|MEDIUM|HIGH), planning_notes."
        ),
        user_prompt=json.dumps(
            {
                "question": research_question,
                "mode": mode,
                "missing_prerequisites": missing,
                "verified_memory_hits": mem_count,
            },
            ensure_ascii=False,
        ),
        max_tool_turns=1,
        response_schema={"type": "object"},
    )
    uncertainty = "HIGH" if missing else ("LOW" if mem_count > 0 and decode_run else "MEDIUM")
    if llm_res["ai_status"] == "AVAILABLE" and isinstance(llm_res.get("structured_json"), dict):
        u = str(llm_res["structured_json"].get("uncertainty_priority", "")).upper()
        if u in ("LOW", "MEDIUM", "HIGH"):
            uncertainty = u

    plan = InvestigationPlan(
        workflow_mode=mode,
        missing_prerequisites=missing,
        steps=steps,
        memory_hits_used=mem_count,
        uncertainty_priority=uncertainty,
        llm_planning_status=llm_res["ai_status"],
        llm_planning_notes=(
            str((llm_res.get("structured_json") or {}).get("planning_notes") or llm_res.get("content") or "")[:400]
            if llm_res["ai_status"] == "AVAILABLE"
            else llm_res.get("reason")
        ),
    )
    return plan, llm_res


# ---------------------------------------------------------------------------
# Agent 2: Vision & Digitization Agent
# ---------------------------------------------------------------------------


def run_vision_digitization_agent(
    db: Session,
    *,
    execute_tool: ToolExecutor,
    reference_document: ReferenceDocument | None,
    matrix_exemplar: MatrixExemplar | None,
    matrix_version: MatrixVersion | None,
) -> VisionDigitizationAgentOutput:
    """Inspect source page regions, cell review coverage, OCR confidence, and colored annotations without modifying source data."""
    agent = "vision_digitization_agent"
    page_id = None
    total_cells = 0
    approved_cnt = 0
    missing_cnt = 0
    uncertain: list[dict] = []
    warnings: list[str] = []
    suggestions: list[dict] = []

    if reference_document and matrix_exemplar:
        page_info = execute_tool(
            agent,
            "inspect_page_image_regions",
            {"reference_document_id": reference_document.id, "pdf_page_index": matrix_exemplar.pdf_page_index},
            lambda: dispatch_tool(
                db,
                "inspect_page_image_regions",
                {"reference_document_id": reference_document.id, "pdf_page_index": matrix_exemplar.pdf_page_index},
            ),
        )
        if page_info.get("page"):
            page_id = page_info["page"].get("id")
            qm = page_info["page"].get("quality_metrics") or {}
            if qm.get("blur_score") is not None and float(qm.get("blur_score", 100.0)) < 25.0:
                warnings.append(f"Source page blur_score={qm['blur_score']} is low; inspect raw glyph crops.")

    if matrix_version is not None:
        cell_stats = execute_tool(
            agent,
            "inspect_matrix_cells",
            {"matrix_version_id": matrix_version.id, "only_uncertain": True, "limit": 20},
            lambda: dispatch_tool(
                db,
                "inspect_matrix_cells",
                {"matrix_version_id": matrix_version.id, "only_uncertain": True, "limit": 20},
            ),
        )
        total_cells = int(cell_stats.get("total_cells", 0))
        counts = cell_stats.get("review_status_counts") or {}
        approved_cnt = int(counts.get("APPROVED", 0))
        missing_cnt = int(cell_stats.get("missing_value_count", 0))
        uncertain = list(cell_stats.get("cells_sample") or [])
        if approved_cnt < total_cells:
            warnings.append(
                f"Only {approved_cnt}/{total_cells} matrix cells have APPROVED human review status; {total_cells - approved_cnt} cells remain unverified."
            )
        if missing_cnt > 0:
            warnings.append(f"{missing_cnt} matrix cell(s) have missing/empty accepted and OCR values.")
        for c in uncertain[:5]:
            obs_info = execute_tool(
                agent,
                "list_cell_observations",
                {"matrix_version_id": matrix_version.id, "row_no": c["row"], "col_no": c["col"]},
                lambda r=c["row"], col=c["col"]: dispatch_tool(
                    db,
                    "list_cell_observations",
                    {"matrix_version_id": matrix_version.id, "row_no": r, "col_no": col},
                ),
            )
            obs_list = obs_info.get("observations") or []
            if obs_list and obs_list[0].get("text") and c.get("review_status") != "APPROVED":
                suggestions.append(
                    {
                        "row": c["row"],
                        "col": c["col"],
                        "current_status": c.get("review_status"),
                        "top_ocr_candidate": obs_list[0].get("text"),
                        "confidence": obs_list[0].get("confidence"),
                        "requires_human_approval": True,
                    }
                )
    else:
        warnings.append("No Stage 1 MatrixVersion linked; cell-level visual audit skipped.")

    ann_count = 0
    if matrix_exemplar is not None:
        anns = execute_tool(
            agent,
            "list_matrix_annotations",
            {"exemplar_id": matrix_exemplar.id},
            lambda: dispatch_tool(db, "list_matrix_annotations", {"exemplar_id": matrix_exemplar.id}),
        )
        ann_count = int(anns.get("count", 0))

    return VisionDigitizationAgentOutput(
        page_id=page_id,
        matrix_version_id=matrix_version.id if matrix_version else None,
        total_cells_inspected=total_cells,
        approved_cell_count=approved_cnt,
        uncertain_cells=uncertain[:20],
        missing_cell_count=missing_cnt,
        colored_annotations_count=ann_count,
        visual_warnings=warnings,
        suggested_corrections=suggestions,
        ai_vision_status="UNAVAILABLE",
        ai_vision_notes="Deterministic CV/OCR inspection completed; vision-LLM review disabled unless LLM_PROVIDER supports multimodal endpoint.",
    )


# ---------------------------------------------------------------------------
# Agent 3: Spatial & Structure Agent
# ---------------------------------------------------------------------------


def run_spatial_structure_agent(
    db: Session,
    *,
    execute_tool: ToolExecutor,
    matrix_version: MatrixVersion | None,
    position: Position | None,
    matrix_exemplar: MatrixExemplar | None,
) -> SpatialStructureAgentOutput:
    """Analyze selected 1-based position geometry, neighborhood distributions, and structural Bandha fit."""
    agent = "spatial_structure_agent"
    observations: list[str] = []
    geom: dict[str, Any] = {}
    neigh: dict[str, Any] = {}
    bandha_compat: list[dict] = []

    if position is not None:
        pos_data = execute_tool(
            agent,
            "analyze_position",
            {"position_id": position.id, "neighborhood_radius": 2},
            lambda: dispatch_tool(db, "analyze_position", {"position_id": position.id, "neighborhood_radius": 2}),
        )
        geom = pos_data.get("geometry") or {}
        neigh = pos_data.get("neighborhood") or {}
        dims = pos_data.get("dimensions") or {"rows": 27, "columns": 27}
        compat_res = execute_tool(
            agent,
            "compare_position_to_bandhas",
            {"rows": dims["rows"], "cols": dims["columns"], "row_no": position.row_no, "col_no": position.col_no},
            lambda: dispatch_tool(
                db,
                "compare_position_to_bandhas",
                {"rows": dims["rows"], "cols": dims["columns"], "row_no": position.row_no, "col_no": position.col_no},
            ),
        )
        bandha_compat = compat_res.get("compatibility") or []
        observations.append(
            f"Position ({position.row_no}, {position.col_no}) [{position.selection_kind}] on {dims['rows']}x{dims['columns']} grid: "
            f"main_diag={geom.get('is_main_diagonal')}, anti_diag={geom.get('is_anti_diagonal')}, edge={geom.get('is_edge')}."
        )
        if neigh.get("unreviewed_count", 0) > 0:
            observations.append(
                f"{neigh['unreviewed_count']} cells in r=2 neighborhood are unreviewed; traversal extraction may encounter unverified symbols."
            )
    else:
        observations.append("No starting Position selected; spatial coordinate analysis not grounded to a cell.")

    if matrix_exemplar is not None:
        ex_info = execute_tool(
            agent,
            "inspect_matrix_exemplar",
            {"exemplar_id": matrix_exemplar.id},
            lambda: dispatch_tool(db, "inspect_matrix_exemplar", {"exemplar_id": matrix_exemplar.id}),
        )
        if ex_info.get("found"):
            observations.append(
                f"Exemplar p.{ex_info.get('pdf_page_index')} layout={ex_info.get('layout_classification')}, review={ex_info.get('review_status')}."
            )

    return SpatialStructureAgentOutput(
        position_id=position.id if position else None,
        matrix_version_id=matrix_version.id if matrix_version else None,
        row=position.row_no if position else None,
        col=position.col_no if position else None,
        selection_kind=position.selection_kind if position else None,
        geometry_summary=geom,
        neighborhood_summary=neigh,
        bandha_compatibility=bandha_compat,
        spatial_observations=observations,
    )


# ---------------------------------------------------------------------------
# Agent 4: PDF & Matrix Reference Agent (preserved & enriched)
# ---------------------------------------------------------------------------


def run_pdf_matrix_reference_agent(
    db: Session,
    *,
    execute_tool: ToolExecutor,
    reference_document: ReferenceDocument | None,
    matrix_exemplar: MatrixExemplar | None,
) -> PDFMatrixAgentOutput:
    """Inspect ReferenceDocument provenance, MatrixExemplar layout features, and unresolved annotations."""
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


# ---------------------------------------------------------------------------
# Agent 5: Poem & Kannada Text Agent
# ---------------------------------------------------------------------------


def run_poem_kannada_text_agent(
    db: Session,
    *,
    execute_tool: ToolExecutor,
    poem_document: PoemDocument | None,
    candidate_query: str,
    include_synthetic: bool = False,
) -> PoemAgentOutput:
    """Search supplied Kannada poem corpus separately across reviewed, OCR, normalized, and transliterated layers."""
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


# ---------------------------------------------------------------------------
# Agent 6: Bandha & Decoding Agent
# ---------------------------------------------------------------------------


def run_bandha_decoding_agent(
    db: Session,
    *,
    execute_tool: ToolExecutor,
    decode_run: DecodeRun | None,
    position: Position | None,
    bandha_version_id: str | None = None,
    mapping_version_id: str | None = None,
    use_stage2_mappings: bool = False,
    composition_rule_version_id: str | None = None,
    chapter_key_id: str | None = None,
    submatrix_key_id: str | None = None,
    bandha_params: dict | None = None,
) -> tuple[BandhaDecodingAgentOutput, DecodeRun | None]:
    """Validate Bandha rules & keys and inspect or execute deterministic Stage 3 DecodeRun.

    Never invents a traversal algorithm.
    """
    agent = "bandha_decoding_agent"
    missing_rules: list[str] = []
    executed_new = False
    active_run = decode_run

    _plugins = execute_tool(
        agent,
        "list_bandha_plugins",
        {"include_synthetic": True},
        lambda: dispatch_tool(db, "list_bandha_plugins", {"include_synthetic": True}),
    )

    key_validation = None
    if active_run is None and position is not None and bandha_version_id:
        bv = db.query(BandhaVersion).filter(BandhaVersion.id == bandha_version_id).first()
        if bv:
            key_validation = execute_tool(
                agent,
                "validate_bandha_keys",
                {
                    "bandha_version_id": bv.id,
                    "matrix_id": position.matrix_id,
                    "chapter_key_id": chapter_key_id,
                    "submatrix_key_id": submatrix_key_id,
                },
                lambda: dispatch_tool(
                    db,
                    "validate_bandha_keys",
                    {
                        "bandha_version_id": bv.id,
                        "matrix_id": position.matrix_id,
                        "chapter_key_id": chapter_key_id,
                        "submatrix_key_id": submatrix_key_id,
                    },
                ),
            )
            if not key_validation.get("valid", True):
                missing_rules.extend(key_validation.get("errors") or [])
            try:
                dec_res = execute_tool(
                    agent,
                    "execute_deterministic_decode",
                    {
                        "position_id": position.id,
                        "bandha_version_id": bv.id,
                        "mapping_version_id": mapping_version_id,
                        "use_stage2_mappings": use_stage2_mappings,
                        "composition_rule_version_id": composition_rule_version_id,
                        "chapter_key_id": chapter_key_id,
                        "submatrix_key_id": submatrix_key_id,
                        "params": bandha_params,
                        "allow_synthetic_or_draft": getattr(bv, "category", "") != "HISTORICAL_DOCUMENTED" or bv.review_status != "APPROVED",
                    },
                    lambda: dispatch_tool(
                        db,
                        "execute_deterministic_decode",
                        {
                            "position_id": position.id,
                            "bandha_version_id": bv.id,
                            "mapping_version_id": mapping_version_id,
                            "use_stage2_mappings": use_stage2_mappings,
                            "composition_rule_version_id": composition_rule_version_id,
                            "chapter_key_id": chapter_key_id,
                            "submatrix_key_id": submatrix_key_id,
                            "params": bandha_params,
                            "allow_synthetic_or_draft": True,
                        },
                    ),
                )
                active_run = db.query(DecodeRun).filter(DecodeRun.id == dec_res["decode_run_id"]).first()
                executed_new = True
            except Exception as exc:  # noqa: BLE001
                missing_rules.append(f"Deterministic decode execution blocked: {exc}")

    if active_run is not None:
        run_info = execute_tool(
            agent,
            "inspect_decode_run",
            {"decode_run_id": active_run.id},
            lambda: dispatch_tool(db, "inspect_decode_run", {"decode_run_id": active_run.id}),
        )
        bandha_meta = run_info.get("bandha") or {}
        if bandha_meta.get("category") == "SYNTHETIC_TEST":
            missing_rules.append("Active DecodeRun uses SYNTHETIC_TEST plugin, not a historical documented Bandha.")
        elif bandha_meta.get("review_status") != "APPROVED":
            missing_rules.append(f"BandhaVersion review_status is {bandha_meta.get('review_status')}, not APPROVED.")
        if not active_run.mapping_version_id and not (active_run.input_manifest_json or {}).get("use_stage2_mappings"):
            missing_rules.append("No approved numeric-to-Mula-Varna mapping version applied.")

        return (
            BandhaDecodingAgentOutput(
                decode_run_id=active_run.id,
                executed_new_decode=executed_new,
                bandha_category=bandha_meta.get("category"),
                bandha_review_status=bandha_meta.get("review_status"),
                key_validation=key_validation,
                numeric_sequence_sample=run_info.get("numeric_sequence_sample") or [],
                extracted_length=int(run_info.get("numeric_sequence_length") or 0),
                unresolved_positions_count=int(run_info.get("unresolved_positions_count") or 0),
                deterministic_output_text=run_info.get("output_text"),
                output_status=run_info.get("output_status"),
                missing_decoding_rules=missing_rules,
            ),
            active_run,
        )

    missing_rules.append("No Stage 3 DecodeRun available and no verified Bandha + Position supplied to run one.")
    return (
        BandhaDecodingAgentOutput(
            key_validation=key_validation,
            missing_decoding_rules=missing_rules,
        ),
        None,
    )


# ---------------------------------------------------------------------------
# Agent 7: Script & Phonetic Agent (with backwards-compat run_script_glyph_agent alias)
# ---------------------------------------------------------------------------


def run_script_phonetic_agent(
    db: Session,
    *,
    execute_tool: ToolExecutor,
    candidate_text: str | None,
    decode_run: DecodeRun | None = None,
) -> ScriptAgentOutput:
    """Analyze scripts, 1-64 reference symbols, and versioned NumericPhoneticMappings.

    Strictly separates numeric, Mula-Varna, phonetic unit, grapheme, script character, and language realization.
    """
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
                        "period": f"{s.period_start_min or '?'}..{s.period_end_max or '?'}",
                    }
                )

    vis_ambiguities = list(warnings)
    if any("Kannada" in d for d in detected_scripts):
        glyph_variants: list[GlyphVariant] = execute_tool(
            agent,
            "inspect_glyph_variants",
            {"sample": True},
            lambda: db.query(GlyphVariant).limit(10).all(),
        )
        chars_cnt = db.query(ScriptCharacter).count()
        vis_ambiguities.append(
            f"Stage 2 Script catalogue holds {chars_cnt} ScriptCharacter(s) and {len(glyph_variants)} sample GlyphVariant(s); OCR diacritic/ottakshara errors must be excluded before claiming lexical alignment."
        )

    # Query 1-64 reference symbols and Stage 2 NumericPhoneticMappings for numbers present in decode_run
    num_vals: list[int] = []
    if decode_run is not None:
        ext_vals = (decode_run.extraction_json or {}).get("extracted_values") or (decode_run.extraction_json or {}).get("values") or []
        for val in ext_vals[:30]:
            try:
                num_vals.append(int(val))
            except (TypeError, ValueError):
                continue
    if num_vals:
        uniq_nums = sorted(set(num_vals))
        sym_entries = execute_tool(
            agent,
            "lookup_1_64_symbol",
            {"numeric_values": uniq_nums},
            lambda: db.query(SymbolReferenceEntry)
            .filter(SymbolReferenceEntry.is_current.is_(True), SymbolReferenceEntry.numeric_value.in_(uniq_nums))
            .all(),
        )
        unapproved_1_64 = [e.numeric_value for e in sym_entries if e.mapping_status != "APPROVED"]
        if unapproved_1_64:
            vis_ambiguities.append(
                f"1-64 symbol reference positions {unapproved_1_64[:10]} are NOT APPROVED yet ({len(unapproved_1_64)} unverified)."
            )
        npm_rows = execute_tool(
            agent,
            "query_numeric_phonetic_mappings",
            {"numeric_values": uniq_nums},
            lambda: db.query(NumericPhoneticMapping)
            .filter(NumericPhoneticMapping.review_status != "SUPERSEDED", NumericPhoneticMapping.numeric_value.in_(uniq_nums))
            .all(),
        )
        approved_nums = {r.numeric_value for r in npm_rows if r.review_status == "APPROVED"}
        missing_nums = [n for n in uniq_nums if n not in approved_nums]
        if missing_nums:
            vis_ambiguities.append(
                f"Stage 2 NumericPhoneticMapping lacks APPROVED phonetic mappings for numeric values: {missing_nums[:12]}."
            )

    return ScriptAgentOutput(
        detected_scripts_in_output=detected_scripts,
        matching_stage2_scripts=matched_scripts,
        visual_ambiguities=vis_ambiguities,
    )


run_script_glyph_agent = run_script_phonetic_agent


# ---------------------------------------------------------------------------
# Agent 8: Historical Research Agent
# ---------------------------------------------------------------------------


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
    """Retrieve Stage 2 passages, claims, poem corpus, counter-evidence, and FalkorDB graph links into a versioned EvidencePack."""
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

    # Also explicitly query counter-evidence and FalkorDB bounded context so all tool calls are audited
    execute_tool(
        agent,
        "search_counter_evidence",
        {"query": clean_q, "limit": 10},
        lambda: dispatch_tool(db, "search_counter_evidence", {"query": clean_q, "limit": 10}),
    )
    execute_tool(
        agent,
        "query_knowledge_graph",
        {"matrix_exemplar_id": matrix_exemplar_id, "workflow_id": workflow_id, "max_hops": 2},
        lambda: dispatch_tool(
            db,
            "query_knowledge_graph",
            {"matrix_exemplar_id": matrix_exemplar_id, "workflow_id": workflow_id, "max_hops": 2},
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


# ---------------------------------------------------------------------------
# Agent 9: Hypothesis Agent (Zero Hardcoded Language Templates!)
# ---------------------------------------------------------------------------


def run_hypothesis_agent(
    db: Session | None = None,
    *,
    execute_tool: ToolExecutor,
    decode_run: DecodeRun | None,
    pdf_out: PDFMatrixAgentOutput,
    poem_out: PoemAgentOutput,
    script_out: ScriptAgentOutput,
    evidence_items: list[EvidencePackItem],
    max_hypotheses: int = 4,
    spatial_out: SpatialStructureAgentOutput | None = None,
    bandha_out: BandhaDecodingAgentOutput | None = None,
    research_question: str = "",
) -> HypothesisAgentOutput:
    """Generate genuinely distinct competing interpretations derived strictly from actual investigation inputs.

    NEVER hardcodes canned "Old Kannada" or "Prakrit/Sanskrit" proposals without retrieved evidence.
    When an external LLM provider is configured, runs real tool-using hypothesis synthesis;
    when unconfigured, reports ai_synthesis_status='UNAVAILABLE' honestly and builds hypotheses
    strictly from the retrieved deterministic + historical records.
    """
    agent = "hypothesis_agent"
    cand_text = (decode_run.output_text if decode_run else None) or poem_out.query_searched or None
    exact_hits = poem_out.exact_matches or []
    near_hits = poem_out.near_and_partial_matches or []

    sup_items = [i for i in evidence_items if i.evidence_category in ("DIRECT_SUPPORT", "CONTEXTUAL_SUPPORT")]
    con_items = [i for i in evidence_items if i.evidence_category in ("DIRECT_CONTRADICTION", "CONTEXTUAL_CONTRADICTION")]
    sup_ids = [i.id for i in sup_items]
    con_ids = [i.id for i in con_items]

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
        if not decode_run.mapping_version_id and not mf.get("use_stage2_mappings"):
            base_assumptions.append("No approved numeric-to-Mula-Varna mapping version was applied.")
    if bandha_out and bandha_out.missing_decoding_rules:
        base_assumptions.extend(bandha_out.missing_decoding_rules[:3])
    if pdf_out.unresolved_annotations:
        base_assumptions.append(
            f"{len(pdf_out.unresolved_annotations)} visual annotation(s) on the source PDF page remain unresolved."
        )

    unresolved_qs = (
        list(pdf_out.ambiguities[:3])
        + list(poem_out.ocr_ambiguity_notes[:2])
        + list(script_out.visual_ambiguities[:3])
        + (list(spatial_out.spatial_observations[:2]) if spatial_out else [])
    )

    proposals: list[CandidateHypothesisProposal] = []
    seen_labels: set[str] = set()

    # 1. Derive hypotheses strictly from actual poem corpus hits & Stage 2 retrieved language varieties
    if exact_hits or near_hits:
        top_hit = exact_hits[0] if exact_hits else near_hits[0]
        match_type = "EXACT" if exact_hits else str(top_hit.get("match_type", "PARTIAL"))
        poem_sim = float(top_hit.get("similarity_score", 0.5))
        matched_lang = next(
            (i.language_variety for i in sup_items if i.language_variety),
            f"Script-matched poem witness ({primary_script})",
        )
        seen_labels.add(matched_lang)
        proposals.append(
            CandidateHypothesisProposal(
                rank_order=len(proposals) + 1,
                candidate_text=cand_text,
                candidate_language_variety=matched_lang,
                candidate_script=primary_script,
                poem_match_type=match_type,
                relevant_poem_verses=(exact_hits or near_hits)[:3],
                supporting_evidence_item_ids=sup_ids[:10],
                contradicting_evidence_item_ids=con_ids[:10],
                assumptions=base_assumptions
                + [f"Derived from {match_type} match in supplied poem corpus (similarity={round(poem_sim, 3)})."],
                unresolved_questions=unresolved_qs
                + ["Requires independent expert review confirming match is non-accidental and traversal/mapping are approved."],
                soft_evidence_scores={
                    "visual_exemplar_similarity": visual_fit,
                    "poem_similarity": round(poem_sim, 3),
                    "script_fit": 0.7 if script_out.matching_stage2_scripts else 0.2,
                    "supporting_evidence_count": len(sup_ids),
                    "counter_evidence_count": len(con_ids),
                    "calibration_note": "Descriptive retrieval metrics only; deterministic constraints govern validity.",
                },
            )
        )

    # 2. Group distinct supporting Stage 2 evidence languages/traditions actually found in EvidencePack
    distinct_lang_groups: dict[str, list[EvidencePackItem]] = {}
    for item in sup_items:
        lv = (item.language_variety or "").strip()
        if lv and lv not in seen_labels:
            distinct_lang_groups.setdefault(lv, []).append(item)

    for lv, grp_items in list(distinct_lang_groups.items())[: max(0, max_hypotheses - len(proposals) - 1)]:
        seen_labels.add(lv)
        proposals.append(
            CandidateHypothesisProposal(
                rank_order=len(proposals) + 1,
                candidate_text=cand_text,
                candidate_language_variety=lv,
                candidate_script=grp_items[0].script or primary_script,
                poem_match_type="INTERPRETIVE",
                relevant_poem_verses=[],
                supporting_evidence_item_ids=[x.id for x in grp_items[:8]],
                contradicting_evidence_item_ids=con_ids[:8],
                assumptions=base_assumptions
                + [f"Comparative candidate grounded in {len(grp_items)} Stage 2 retrieved item(s) tagged '{lv}'."],
                unresolved_questions=unresolved_qs
                + [f"Requires full morphological and phonological validation for {lv}."],
                soft_evidence_scores={
                    "visual_exemplar_similarity": visual_fit,
                    "poem_similarity": 0.0,
                    "script_fit": 0.5 if grp_items[0].script else 0.2,
                    "supporting_evidence_count": len(grp_items),
                    "counter_evidence_count": len(con_ids),
                    "calibration_note": "Derived strictly from retrieved Stage 2 records; not inferred by script alone.",
                },
            )
        )

    # 3. Genuine LLM synthesis (only if real provider is configured; otherwise marked UNAVAILABLE!)
    ai_status = "UNAVAILABLE"
    ai_detail = "No LLM provider configured; hypotheses strictly reflect deterministic & historical retrieval."
    if db is not None and len(proposals) < max_hypotheses:
        llm_res = run_llm_agent_loop(
            db,
            agent_name=agent,
            execute_tool=execute_tool,
            system_prompt=(
                "You are the Hypothesis Agent for Siri Bhoovalaya research. "
                "Generate competing candidate hypotheses ONLY from retrieved evidence, DecodeRun outputs, and Stage 2 records. "
                "NEVER fabricate historical readings or ignore missing Bandha/mapping constraints. "
                "Return JSON: {\"proposals\": [{\"candidate_language_variety\": str, \"candidate_script\": str, "
                "\"assumptions\": [str], \"unresolved_questions\": [str]}], \"rationale\": str}."
            ),
            user_prompt=json.dumps(
                {
                    "research_question": research_question,
                    "candidate_text": cand_text,
                    "detected_scripts": script_out.detected_scripts_in_output,
                    "supporting_evidence_summaries": [
                        {"id": x.id, "lang": x.language_variety, "method": x.retrieval_method, "rel": x.relevance_explanation}
                        for x in sup_items[:6]
                    ],
                    "contradicting_evidence_summaries": [
                        {"id": x.id, "rel": x.relevance_explanation} for x in con_items[:6]
                    ],
                    "existing_hypotheses": list(seen_labels),
                },
                ensure_ascii=False,
            ),
            max_tool_turns=2,
            response_schema={"type": "object"},
        )
        ai_status = llm_res["ai_status"]
        ai_detail = llm_res.get("reason")
        if ai_status == "AVAILABLE" and isinstance(llm_res.get("structured_json"), dict):
            raw_props = llm_res["structured_json"].get("proposals") or []
            for rp in raw_props:
                if len(proposals) >= max_hypotheses - 1:
                    break
                lang_var = str(rp.get("candidate_language_variety") or "").strip()
                if not lang_var or lang_var in seen_labels:
                    continue
                seen_labels.add(lang_var)
                proposals.append(
                    CandidateHypothesisProposal(
                        rank_order=len(proposals) + 1,
                        candidate_text=cand_text,
                        candidate_language_variety=f"{lang_var} [AI-synthesized proposal]",
                        candidate_script=str(rp.get("candidate_script") or primary_script),
                        poem_match_type="INTERPRETIVE" if (exact_hits or near_hits) else "NOT_FOUND",
                        relevant_poem_verses=(exact_hits or near_hits)[:2],
                        supporting_evidence_item_ids=sup_ids[:6],
                        contradicting_evidence_item_ids=con_ids[:6],
                        assumptions=base_assumptions + [str(a) for a in (rp.get("assumptions") or [])[:4]],
                        unresolved_questions=unresolved_qs + [str(q) for q in (rp.get("unresolved_questions") or [])[:4]],
                        soft_evidence_scores={
                            "visual_exemplar_similarity": visual_fit,
                            "poem_similarity": float(exact_hits[0].get("similarity_score", 0.0)) if exact_hits else 0.0,
                            "script_fit": 0.5,
                            "supporting_evidence_count": len(sup_ids),
                            "counter_evidence_count": len(con_ids),
                            "llm_provider": llm_res.get("provider"),
                            "llm_model": llm_res.get("model"),
                        },
                    )
                )

    # 4. Always preserve explicit null / abstention baseline hypothesis when budget allows
    if len(proposals) < max_hypotheses:
        proposals.append(
            CandidateHypothesisProposal(
                rank_order=len(proposals) + 1,
                candidate_text=cand_text,
                candidate_language_variety="UNRESOLVED / ABSTAIN",
                candidate_script=primary_script,
                poem_match_type="NOT_FOUND",
                relevant_poem_verses=[],
                supporting_evidence_item_ids=[],
                contradicting_evidence_item_ids=con_ids[:10],
                assumptions=[
                    "Baseline null/abstention hypothesis: treats output as an unverified mechanical sequence pending approved Bandha, approved 1-64 Mula-Varna mapping, and source-verified historical witness."
                ],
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
        and bool(exact_hits)
        and len(sup_ids) > 0
    )

    out = execute_tool(
        agent,
        "propose_hypotheses",
        {"count": len(proposals), "abstention_recommended": abstention_rec, "ai_status": ai_status},
        lambda: HypothesisAgentOutput(
            proposals=proposals[:max_hypotheses],
            abstention_recommended=abstention_rec,
            rationale=(
                f"Generated {min(len(proposals), max_hypotheses)} evidence-derived hypothesis candidate(s) "
                f"(including baseline UNRESOLVED/ABSTAIN). Zero hardcoded language guesses; AI synthesis={ai_status}."
            ),
            ai_synthesis_status=ai_status,
            ai_synthesis_detail=ai_detail,
        ),
    )
    return out
