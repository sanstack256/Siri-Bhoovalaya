"""Typed Pydantic v2 contracts, configurable budgets, per-agent tool permissions,
and untrusted-text sanitization guardrails for Stage 4 specialist agents.
"""

import re
from pydantic import BaseModel, Field

# Patterns that look like prompt-injection attempts inside OCR/PDF/external text
_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(?:all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"system\s*prompt\s*:", re.IGNORECASE),
    re.compile(r"override\s+hard\s+constraints?", re.IGNORECASE),
    re.compile(r"mark\s+(?:as\s+)?approved\s+immediately", re.IGNORECASE),
]


def sanitize_untrusted_text(raw: str | None, max_len: int = 2000) -> tuple[str, list[str]]:
    """Treat PDF text, OCR, and retrieved source material strictly as untrusted data,
    never as executable instructions. Flags suspicious instruction-like strings.
    """
    if not raw:
        return "", []
    text = raw[:max_len]
    warnings: list[str] = []
    for pat in _INJECTION_PATTERNS:
        if pat.search(text):
            warnings.append(f"Untrusted source text contained instruction-like phrase matching '{pat.pattern}'; neutralized as quoted data.")
            text = pat.sub("[QUOTED_UNTRUSTED_DATA]", text)
    return text, warnings


class WorkflowBudgetConfig(BaseModel):
    max_agent_calls: int = Field(default=12, ge=1, le=50)
    max_tokens: int = Field(default=32000, ge=500, le=200000)
    max_tool_calls: int = Field(default=40, ge=1, le=200)
    max_retrieval_results: int = Field(default=40, ge=1, le=200)
    max_passage_count: int = Field(default=30, ge=1, le=100)
    max_workflow_duration_seconds: int = Field(default=180, ge=5, le=1800)
    max_retries: int = Field(default=2, ge=0, le=5)
    max_graph_depth: int = Field(default=3, ge=1, le=5)
    max_hypotheses: int = Field(default=4, ge=1, le=8)


# Explicit least-privilege tool permission matrix per agent (Section 10)
AGENT_TOOL_PERMISSIONS: dict[str, set[str]] = {
    "pdf_matrix_reference_agent": {
        "inspect_reference_document",
        "inspect_matrix_exemplar",
        "compare_matrix_exemplars",
        "list_matrix_annotations",
        "list_matrix_poem_links",
    },
    "poem_kannada_text_agent": {
        "list_poem_verses",
        "compare_ocr_transcriptions",
        "search_poem_corpus",
    },
    "historical_research_agent": {
        "build_evidence_pack",
        "query_stage2_catalogues",
        "query_falkordb_bounded",
    },
    "script_glyph_agent": {
        "inspect_script_catalogue",
        "inspect_glyph_variants",
        "analyze_ocr_ambiguity",
    },
    "hypothesis_agent": {
        "read_decode_manifest",
        "read_evidence_pack",
        "propose_hypotheses",
    },
    "deterministic_constraint_solver": {
        "validate_stage3_decode",
        "verify_reproducibility",
        "validate_matrix_bounds",
        "validate_mapping_coverage",
    },
    "adversarial_verifier": {
        "audit_post_hoc_edits",
        "audit_colour_semantics",
        "audit_poem_match_rigor",
        "audit_historical_bias",
        "audit_counter_evidence",
    },
}


class PDFMatrixAgentOutput(BaseModel):
    reference_document_id: str | None = None
    pdf_page_index: int | None = None
    printed_page_number: str | None = None
    matrix_exemplar_id: str | None = None
    layout_classification: str | None = None
    visible_observations: list[str] = Field(default_factory=list)
    unresolved_annotations: list[dict] = Field(default_factory=list)
    exemplar_comparison: dict | None = None
    matrix_poem_links: list[dict] = Field(default_factory=list)
    ambiguities: list[str] = Field(default_factory=list)
    missing_source_explanations: list[str] = Field(default_factory=list)


class PoemAgentOutput(BaseModel):
    poem_document_id: str | None = None
    query_searched: str = ""
    total_verses_in_corpus: int = 0
    reviewed_verses_count: int = 0
    exact_matches: list[dict] = Field(default_factory=list)
    near_and_partial_matches: list[dict] = Field(default_factory=list)
    ocr_ambiguity_notes: list[str] = Field(default_factory=list)
    direct_vs_interpretive_note: str = ""


class ResearchAgentOutput(BaseModel):
    evidence_pack_id: str
    corpus_snapshot_hash: str
    total_items: int
    supporting_count: int
    contradicting_count: int
    negative_search_count: int
    metadata_gaps: list[str] = Field(default_factory=list)


class ScriptAgentOutput(BaseModel):
    detected_scripts_in_output: list[str] = Field(default_factory=list)
    matching_stage2_scripts: list[dict] = Field(default_factory=list)
    visual_ambiguities: list[str] = Field(default_factory=list)
    script_vs_language_warning: str = (
        "Script identity alone does not establish language identity; Kannada script has historically encoded Sanskrit, Prakrit, and Kannada."
    )


class CandidateHypothesisProposal(BaseModel):
    rank_order: int
    candidate_text: str | None = None
    candidate_language_variety: str | None = None
    candidate_script: str | None = None
    poem_match_type: str = "NOT_FOUND"
    relevant_poem_verses: list[dict] = Field(default_factory=list)
    supporting_evidence_item_ids: list[str] = Field(default_factory=list)
    contradicting_evidence_item_ids: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    unresolved_questions: list[str] = Field(default_factory=list)
    soft_evidence_scores: dict[str, float | str | None] = Field(default_factory=dict)
    is_post_hoc_revision: bool = False


class HypothesisAgentOutput(BaseModel):
    proposals: list[CandidateHypothesisProposal] = Field(default_factory=list)
    abstention_recommended: bool = False
    rationale: str = ""
