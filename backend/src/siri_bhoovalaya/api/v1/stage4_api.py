"""Stage 4 REST API endpoints: Reference PDF Explorer, Matrix Exemplars, Poem Corpus & Search,
Research Workflows, Evidence Packs, Competing Hypotheses, Adversarial Verification,
Human Decisions, Immutable 27-Section Reports, and Stage 5 Readiness Summary.
"""

import os
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from siri_bhoovalaya.db.session import get_db
from siri_bhoovalaya.db.stage4_models import (
    AgentExecutionEvent,
    AgentTask,
    AgentToolCall,
    ConstraintResult,
    EvidencePack,
    EvidencePackItem,
    Hypothesis,
    HypothesisEvidenceLink,
    MatrixAnnotation,
    MatrixExemplar,
    MatrixExemplarFeature,
    MatrixPoemLink,
    PoemDocument,
    PoemTranscription,
    PoemVerse,
    ReferenceDocument,
    ReferenceDocumentPage,
    ResearchDecision,
    ResearchReport,
    ResearchWorkflow,
    VerificationFinding,
    VerificationRun,
)
from siri_bhoovalaya.knowledge.graph.projections.postgres_to_graph import reconcile_all_graph_outbox
from siri_bhoovalaya.stage4.agents.orchestrator import (
    BudgetExceededError,
    PermissionDeniedToolError,
    ResearchWorkflowOrchestrator,
)
from siri_bhoovalaya.stage4.graph import Stage4GraphRepository
from siri_bhoovalaya.stage4.pdf_reference import (
    compare_matrix_to_exemplars,
    ingest_reference_pdf,
    review_matrix_exemplar,
)
from siri_bhoovalaya.stage4.poem_corpus import (
    digitise_poem_corpus_from_reference_pdf,
    review_poem_verse,
    search_poems,
)
from siri_bhoovalaya.stage4.providers import get_model_registry_status, probe_configured_provider
from siri_bhoovalaya.storage.minio_adapter import get_storage

router = APIRouter(tags=["Stage 4 — PDF, Poem, Research & Verification"])


def _row_dict(obj) -> dict:
    out = {}
    for col in obj.__table__.columns:
        val = getattr(obj, col.name)
        if hasattr(val, "isoformat"):
            val = val.isoformat()
        out[col.name] = val
    return out


# ---------------------------------------------------------------------------
# Pydantic Request Schemas
# ---------------------------------------------------------------------------


class IngestReferencePDFRequest(BaseModel):
    pdf_path: str = Field(default="/app/data/reference/WhatsApp Image 2026-12-13 at 19.49.pdf")
    canonical_filename: str | None = Field(default="WhatsApp Image 2026-12-13 at 19.49.pdf")
    source_alias: str | None = Field(default="sorted_by_page_number.pdf")
    render_dpi: int = Field(default=150, ge=72, le=300)
    max_pages: int | None = Field(default=None, ge=1, le=500)
    also_digitise_poem: bool = Field(default=True)
    reconcile_graph: bool = Field(default=True)


class ReviewMatrixExemplarRequest(BaseModel):
    reviewer_id: str = Field(default="researcher", min_length=1)
    review_status: str = Field(..., pattern="^(AWAITING_REVIEW|REVIEWED|APPROVED|DISPUTED)$")
    reviewer_notes: str | None = None
    verified_rows: int | None = Field(default=None, ge=1, le=200)
    verified_cols: int | None = Field(default=None, ge=1, le=200)
    layout_classification: str | None = None
    printed_page_number: str | None = None
    source_numbering_convention: str | None = None
    documented_rules: list[dict] | None = None
    annotation_updates: list[dict] | None = None


class ReviewPoemVerseRequest(BaseModel):
    reviewer_id: str = Field(default="researcher", min_length=1)
    reviewed_kannada_text: str | None = None
    transliteration: str | None = None
    translation: str | None = None
    verse_number: str | None = None
    printed_page_number: str | None = None
    reviewer_status: str = Field(default="REVIEWED", pattern="^(RAW_OCR_ONLY|NEEDS_CORRECTION|REVIEWED|APPROVED|DISPUTED)$")
    review_notes: str | None = None
    uncertainty_notes: list[str] | None = None


class PoemSearchRequest(BaseModel):
    query: str = Field(default="")
    poem_document_id: str | None = None
    verse_number: str | None = None
    include_raw_ocr: bool = True
    include_transliteration: bool = True
    include_translation: bool = True
    include_synthetic: bool = False
    limit: int = Field(default=20, ge=1, le=100)


class CreateResearchWorkflowRequest(BaseModel):
    research_question: str = Field(..., min_length=5)
    reference_document_id: str | None = None
    matrix_exemplar_id: str | None = None
    decode_run_id: str | None = None
    poem_document_id: str | None = None
    position_id: str | None = None
    matrix_version_id: str | None = None
    bandha_version_id: str | None = None
    mapping_version_id: str | None = None
    use_stage2_mappings: bool = False
    composition_rule_version_id: str | None = None
    chapter_key_id: str | None = None
    submatrix_key_id: str | None = None
    bandha_params: dict | None = None
    candidate_query_override: str | None = None
    created_by: str = Field(default="researcher")
    budget_config: dict | None = None
    include_synthetic_poems: bool = False
    flag_post_hoc_revision: bool = False
    extra_assumptions: list[str] | None = None
    pause_after_step: str | None = None
    run_async: bool = False
    reconcile_graph: bool = True


class WorkflowLifecycleActionRequest(BaseModel):
    actor: str = Field(default="researcher", min_length=1)
    reason: str | None = None
    human_guidance: str | None = None
    from_step: str | None = None


class RecordDecisionRequest(BaseModel):
    decision: str = Field(..., pattern="^(ACCEPTED|REJECTED|NEEDS_MORE_EVIDENCE|ABSTAINED)$")
    decided_by: str = Field(default="researcher", min_length=1)
    explanation: str = Field(..., min_length=5)
    hypothesis_id: str | None = None
    assumptions_acknowledged: list[str] | None = None


# ---------------------------------------------------------------------------
# 1. Reference PDF Endpoints
# ---------------------------------------------------------------------------


@router.post("/reference-documents/ingest")
def api_ingest_reference_pdf(body: IngestReferencePDFRequest, db: Session = Depends(get_db)):
    resolved_path = body.pdf_path
    if not os.path.exists(resolved_path):
        alt = os.path.join(os.getcwd(), body.pdf_path.lstrip("/"))
        if os.path.exists(alt):
            resolved_path = alt
        else:
            raise HTTPException(status_code=404, detail=f"PDF file not found at '{body.pdf_path}'.")
    try:
        ref_doc = ingest_reference_pdf(
            db,
            resolved_path,
            canonical_filename=body.canonical_filename,
            source_alias=body.source_alias,
            render_dpi=body.render_dpi,
            max_pages=body.max_pages,
        )
        poem_doc = None
        if body.also_digitise_poem:
            try:
                poem_doc = digitise_poem_corpus_from_reference_pdf(db, ref_doc.id)
            except Exception:  # noqa: BLE001
                poem_doc = None
        graph_sync = None
        if body.reconcile_graph:
            graph_sync = reconcile_all_graph_outbox(db, batch_size=400)
        return {
            "reference_document": _row_dict(ref_doc),
            "poem_document": _row_dict(poem_doc) if poem_doc else None,
            "graph_sync": graph_sync,
        }
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/reference-documents")
def api_list_reference_documents(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    q = db.query(ReferenceDocument).order_by(ReferenceDocument.created_at.desc())
    total = q.count()
    items = [_row_dict(d) for d in q.offset(offset).limit(limit).all()]
    return {"items": items, "total": total}


@router.get("/reference-documents/{document_id}")
def api_get_reference_document(document_id: str, db: Session = Depends(get_db)):
    doc = db.query(ReferenceDocument).filter(ReferenceDocument.id == document_id).first()
    if doc is None:
        raise HTTPException(status_code=404, detail="ReferenceDocument not found.")
    pages_count = (
        db.query(ReferenceDocumentPage)
        .filter(ReferenceDocumentPage.reference_document_id == doc.id)
        .count()
    )
    exemplars_count = (
        db.query(MatrixExemplar)
        .filter(MatrixExemplar.reference_document_id == doc.id)
        .count()
    )
    poems_count = (
        db.query(PoemDocument)
        .filter(PoemDocument.reference_document_id == doc.id)
        .count()
    )
    # Classification summary
    pages = (
        db.query(ReferenceDocumentPage.page_classification)
        .filter(ReferenceDocumentPage.reference_document_id == doc.id)
        .all()
    )
    class_counts: dict[str, int] = {}
    for (cls,) in pages:
        class_counts[cls] = class_counts.get(cls, 0) + 1
    return {
        "item": _row_dict(doc),
        "pages_inventoried": pages_count,
        "matrix_exemplars_count": exemplars_count,
        "poem_documents_count": poems_count,
        "page_classification_counts": class_counts,
    }


@router.get("/reference-documents/{document_id}/pages")
def api_list_reference_pages(
    document_id: str,
    classification: str | None = None,
    review_status: str | None = None,
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    q = db.query(ReferenceDocumentPage).filter(ReferenceDocumentPage.reference_document_id == document_id)
    if classification:
        q = q.filter(ReferenceDocumentPage.page_classification == classification)
    if review_status:
        q = q.filter(ReferenceDocumentPage.review_status == review_status)
    total = q.count()
    rows = q.order_by(ReferenceDocumentPage.pdf_page_index.asc()).offset(offset).limit(limit).all()
    return {"items": [_row_dict(r) for r in rows], "total": total}


@router.get("/reference-documents/{document_id}/pages/{page_id}")
def api_get_reference_page(document_id: str, page_id: str, db: Session = Depends(get_db)):
    rp = (
        db.query(ReferenceDocumentPage)
        .filter(ReferenceDocumentPage.reference_document_id == document_id, ReferenceDocumentPage.id == page_id)
        .first()
    )
    if rp is None:
        raise HTTPException(status_code=404, detail="ReferenceDocumentPage not found.")
    exemplars = db.query(MatrixExemplar).filter(MatrixExemplar.reference_page_id == rp.id).all()
    verses = db.query(PoemVerse).filter(PoemVerse.reference_page_id == rp.id).all()
    return {
        "item": _row_dict(rp),
        "exemplars": [_row_dict(e) for e in exemplars],
        "poem_verses": [_row_dict(v) for v in verses],
    }


@router.get("/reference-documents/{document_id}/pages/{page_id}/image")
def api_get_reference_page_image(
    document_id: str,
    page_id: str,
    variant: str = Query(default="processed", pattern="^(original|processed|thumbnail|overlay)$"),
    db: Session = Depends(get_db),
):
    rp = (
        db.query(ReferenceDocumentPage)
        .filter(ReferenceDocumentPage.reference_document_id == document_id, ReferenceDocumentPage.id == page_id)
        .first()
    )
    if rp is None:
        raise HTTPException(status_code=404, detail="ReferenceDocumentPage not found.")
    uri_map = {
        "original": rp.original_image_uri,
        "processed": rp.processed_image_uri or rp.original_image_uri,
        "thumbnail": rp.thumbnail_uri or rp.original_image_uri,
        "overlay": rp.overlay_image_uri or rp.processed_image_uri or rp.original_image_uri,
    }
    uri = uri_map[variant]
    if not uri:
        raise HTTPException(status_code=404, detail=f"Image variant '{variant}' unavailable.")
    data = get_storage().get_bytes(uri)
    media = "image/jpeg" if variant == "thumbnail" else "image/png"
    return Response(content=data, media_type=media)


@router.get("/reference-documents/{document_id}/matrix-exemplars")
def api_list_doc_matrix_exemplars(
    document_id: str,
    layout_classification: str | None = None,
    review_status: str | None = None,
    pdf_page_index: int | None = None,
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    q = db.query(MatrixExemplar).filter(MatrixExemplar.reference_document_id == document_id)
    if layout_classification:
        q = q.filter(MatrixExemplar.layout_classification == layout_classification)
    if review_status:
        q = q.filter(MatrixExemplar.review_status == review_status)
    if pdf_page_index is not None:
        q = q.filter(MatrixExemplar.pdf_page_index == pdf_page_index)
    total = q.count()
    rows = q.order_by(MatrixExemplar.pdf_page_index.asc()).offset(offset).limit(limit).all()
    return {"items": [_row_dict(r) for r in rows], "total": total}


@router.get("/reference-documents/{document_id}/graph")
def api_get_reference_doc_graph(document_id: str):
    return Stage4GraphRepository().get_reference_document_graph_summary(document_id)


# ---------------------------------------------------------------------------
# 2. Matrix Exemplar Endpoints
# ---------------------------------------------------------------------------


@router.get("/matrix-exemplars/{exemplar_id}")
def api_get_matrix_exemplar(exemplar_id: str, db: Session = Depends(get_db)):
    ex = db.query(MatrixExemplar).filter(MatrixExemplar.id == exemplar_id).first()
    if ex is None:
        raise HTTPException(status_code=404, detail="MatrixExemplar not found.")
    links = db.query(MatrixPoemLink).filter(MatrixPoemLink.exemplar_id == ex.id).all()
    return {"item": _row_dict(ex), "matrix_poem_links": [_row_dict(lnk) for lnk in links]}


@router.get("/matrix-exemplars/{exemplar_id}/features")
def api_get_matrix_exemplar_features(exemplar_id: str, db: Session = Depends(get_db)):
    ex = db.query(MatrixExemplar).filter(MatrixExemplar.id == exemplar_id).first()
    if ex is None:
        raise HTTPException(status_code=404, detail="MatrixExemplar not found.")
    features = db.query(MatrixExemplarFeature).filter(MatrixExemplarFeature.exemplar_id == ex.id).all()
    annotations = db.query(MatrixAnnotation).filter(MatrixAnnotation.exemplar_id == ex.id).all()
    comparison = compare_matrix_to_exemplars(db, target_exemplar_id=ex.id, top_k=5)
    return {
        "exemplar_id": ex.id,
        "features": [_row_dict(f) for f in features],
        "annotations": [_row_dict(a) for a in annotations],
        "visual_comparison": comparison,
    }


@router.get("/matrix-exemplars/{exemplar_id}/image")
def api_get_matrix_exemplar_image(
    exemplar_id: str,
    variant: str = Query(default="crop", pattern="^(original|crop|overlay)$"),
    db: Session = Depends(get_db),
):
    ex = db.query(MatrixExemplar).filter(MatrixExemplar.id == exemplar_id).first()
    if ex is None:
        raise HTTPException(status_code=404, detail="MatrixExemplar not found.")
    uri = (
        ex.page_image_uri
        if variant == "original"
        else (ex.overlay_uri if variant == "overlay" else (ex.processed_crop_uri or ex.page_image_uri))
    )
    if not uri:
        raise HTTPException(status_code=404, detail="Image unavailable.")
    return Response(content=get_storage().get_bytes(uri), media_type="image/png")


@router.post("/matrix-exemplars/{exemplar_id}/review")
def api_review_matrix_exemplar(
    exemplar_id: str, body: ReviewMatrixExemplarRequest, db: Session = Depends(get_db)
):
    try:
        ex = review_matrix_exemplar(
            db,
            exemplar_id,
            reviewer_id=body.reviewer_id,
            review_status=body.review_status,
            reviewer_notes=body.reviewer_notes,
            verified_rows=body.verified_rows,
            verified_cols=body.verified_cols,
            layout_classification=body.layout_classification,
            printed_page_number=body.printed_page_number,
            source_numbering_convention=body.source_numbering_convention,
            documented_rules=body.documented_rules,
            annotation_updates=body.annotation_updates,
        )
        return {"item": _row_dict(ex)}
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# 3. Poem Endpoints
# ---------------------------------------------------------------------------


@router.post("/poems/digitise/{reference_document_id}")
def api_digitise_poem(reference_document_id: str, db: Session = Depends(get_db)):
    try:
        pdoc = digitise_poem_corpus_from_reference_pdf(db, reference_document_id)
        sync = reconcile_all_graph_outbox(db, batch_size=300)
        return {"poem_document": _row_dict(pdoc), "graph_sync": sync}
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/poems")
def api_list_poems(db: Session = Depends(get_db)):
    docs = db.query(PoemDocument).order_by(PoemDocument.created_at.desc()).all()
    out = []
    for d in docs:
        rec = _row_dict(d)
        rec["verses_count"] = db.query(PoemVerse).filter(PoemVerse.poem_document_id == d.id).count()
        rec["reviewed_verses_count"] = (
            db.query(PoemVerse)
            .filter(PoemVerse.poem_document_id == d.id, PoemVerse.reviewer_status.in_(["REVIEWED", "APPROVED"]))
            .count()
        )
        out.append(rec)
    return {"items": out, "total": len(out)}


@router.get("/poems/{poem_id}")
def api_get_poem(poem_id: str, db: Session = Depends(get_db)):
    doc = db.query(PoemDocument).filter(PoemDocument.id == poem_id).first()
    if doc is None:
        raise HTTPException(status_code=404, detail="PoemDocument not found.")
    links = db.query(MatrixPoemLink).filter(MatrixPoemLink.poem_document_id == doc.id).all()
    return {
        "item": _row_dict(doc),
        "verses_count": db.query(PoemVerse).filter(PoemVerse.poem_document_id == doc.id).count(),
        "matrix_poem_links": [_row_dict(lnk) for lnk in links],
    }


@router.get("/poems/{poem_id}/verses")
def api_list_poem_verses(
    poem_id: str,
    verse_number: str | None = None,
    reviewer_status: str | None = None,
    pdf_page_index: int | None = None,
    limit: int = Query(default=150, ge=1, le=300),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    q = db.query(PoemVerse).filter(PoemVerse.poem_document_id == poem_id)
    if verse_number:
        q = q.filter(PoemVerse.verse_number == verse_number)
    if reviewer_status:
        q = q.filter(PoemVerse.reviewer_status == reviewer_status)
    if pdf_page_index is not None:
        q = q.filter(PoemVerse.pdf_page_index == pdf_page_index)
    total = q.count()
    rows = q.order_by(PoemVerse.pdf_page_index.asc(), PoemVerse.line_reference.asc()).offset(offset).limit(limit).all()
    return {"items": [_row_dict(r) for r in rows], "total": total}


@router.get("/poem-verses/{verse_id}")
def api_get_poem_verse(verse_id: str, db: Session = Depends(get_db)):
    v = db.query(PoemVerse).filter(PoemVerse.id == verse_id).first()
    if v is None:
        raise HTTPException(status_code=404, detail="PoemVerse not found.")
    transcriptions = (
        db.query(PoemTranscription)
        .filter(PoemTranscription.poem_verse_id == v.id)
        .order_by(PoemTranscription.version_number.asc(), PoemTranscription.created_at.asc())
        .all()
    )
    return {"item": _row_dict(v), "transcriptions": [_row_dict(t) for t in transcriptions]}


@router.get("/poem-verses/{verse_id}/image")
def api_get_poem_verse_image(verse_id: str, db: Session = Depends(get_db)):
    v = db.query(PoemVerse).filter(PoemVerse.id == verse_id).first()
    if v is None or not v.original_image_region_uri:
        raise HTTPException(status_code=404, detail="PoemVerse image crop not found.")
    return Response(content=get_storage().get_bytes(v.original_image_region_uri), media_type="image/png")


@router.post("/poem-verses/{verse_id}/review")
def api_review_poem_verse(
    verse_id: str, body: ReviewPoemVerseRequest, db: Session = Depends(get_db)
):
    try:
        v = review_poem_verse(
            db,
            verse_id,
            reviewer_id=body.reviewer_id,
            reviewed_kannada_text=body.reviewed_kannada_text,
            transliteration=body.transliteration,
            translation=body.translation,
            verse_number=body.verse_number,
            printed_page_number=body.printed_page_number,
            reviewer_status=body.reviewer_status,
            review_notes=body.review_notes,
            uncertainty_notes=body.uncertainty_notes,
        )
        return {"item": _row_dict(v)}
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/poems/search")
def api_search_poems(body: PoemSearchRequest, db: Session = Depends(get_db)):
    return search_poems(
        db,
        query=body.query,
        poem_document_id=body.poem_document_id,
        verse_number=body.verse_number,
        include_raw_ocr=body.include_raw_ocr,
        include_transliteration=body.include_transliteration,
        include_translation=body.include_translation,
        include_synthetic=body.include_synthetic,
        limit=body.limit,
    )


# ---------------------------------------------------------------------------
# 4. Research Workflow, Evidence, Hypotheses, Verification, Decisions & Reports
# ---------------------------------------------------------------------------


@router.get("/research/workflows")
def api_list_research_workflows(
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    q = db.query(ResearchWorkflow).order_by(ResearchWorkflow.created_at.desc())
    total = q.count()
    items = [_row_dict(w) for w in q.offset(offset).limit(limit).all()]
    return {"items": items, "total": total}


@router.get("/models/status")
def api_models_status():
    """Return provider-independent LLM status and per-agent routing without exposing secrets."""
    return get_model_registry_status()


@router.post("/models/probe")
def api_models_probe():
    """Actively probe the configured external LLM provider endpoint."""
    return probe_configured_provider()


@router.post("/research/workflows", status_code=201)
def api_create_research_workflow(body: CreateResearchWorkflowRequest, db: Session = Depends(get_db)):
    orch = ResearchWorkflowOrchestrator(db)
    try:
        wf = orch.create_and_run_workflow(
            research_question=body.research_question,
            reference_document_id=body.reference_document_id,
            matrix_exemplar_id=body.matrix_exemplar_id,
            decode_run_id=body.decode_run_id,
            poem_document_id=body.poem_document_id,
            position_id=body.position_id,
            matrix_version_id=body.matrix_version_id,
            bandha_version_id=body.bandha_version_id,
            mapping_version_id=body.mapping_version_id,
            use_stage2_mappings=body.use_stage2_mappings,
            composition_rule_version_id=body.composition_rule_version_id,
            chapter_key_id=body.chapter_key_id,
            submatrix_key_id=body.submatrix_key_id,
            bandha_params=body.bandha_params,
            candidate_query_override=body.candidate_query_override,
            created_by=body.created_by,
            budget_config=body.budget_config,
            include_synthetic_poems=body.include_synthetic_poems,
            flag_post_hoc_revision=body.flag_post_hoc_revision,
            extra_assumptions=body.extra_assumptions,
            pause_after_step="PLAN_CREATED" if body.run_async else body.pause_after_step,
        )
        if body.run_async:
            from siri_bhoovalaya.workers.tasks import run_research_workflow_task

            async_res = run_research_workflow_task.delay(wf.id, "PHASE_A_PERCEPTION")
            wf.celery_task_id = async_res.id
            db.commit()
            db.refresh(wf)
        elif body.reconcile_graph:
            reconcile_all_graph_outbox(db, batch_size=200)
        return {"item": _row_dict(wf)}
    except BudgetExceededError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except PermissionDeniedToolError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@router.post("/investigations", status_code=201)
def api_launch_investigation(body: CreateResearchWorkflowRequest, db: Session = Depends(get_db)):
    """Direct Section 14 position/matrix/Bandha/research-question investigation entrypoint."""
    return api_create_research_workflow(body, db)


@router.post("/research/workflows/{workflow_id}/pause")
def api_pause_workflow(
    workflow_id: str,
    body: WorkflowLifecycleActionRequest | None = None,
    db: Session = Depends(get_db),
):
    wf = db.query(ResearchWorkflow).filter(ResearchWorkflow.id == workflow_id).first()
    if wf is None:
        raise HTTPException(status_code=404, detail="ResearchWorkflow not found.")
    orch = ResearchWorkflowOrchestrator(db)
    try:
        wf = orch.pause_workflow(
            wf,
            actor=body.actor if body else "researcher",
            reason=(body.reason if body and body.reason else "Paused by user"),
        )
        return {"item": _row_dict(wf)}
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/research/workflows/{workflow_id}/resume")
def api_resume_workflow(
    workflow_id: str,
    body: WorkflowLifecycleActionRequest | None = None,
    db: Session = Depends(get_db),
):
    wf = db.query(ResearchWorkflow).filter(ResearchWorkflow.id == workflow_id).first()
    if wf is None:
        raise HTTPException(status_code=404, detail="ResearchWorkflow not found.")
    orch = ResearchWorkflowOrchestrator(db)
    try:
        wf = orch.resume_workflow(
            wf,
            actor=body.actor if body else "researcher",
            human_guidance=body.human_guidance if body else None,
        )
        reconcile_all_graph_outbox(db, batch_size=200)
        return {"item": _row_dict(wf)}
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/research/workflows/{workflow_id}/retry")
def api_retry_workflow(
    workflow_id: str,
    body: WorkflowLifecycleActionRequest | None = None,
    db: Session = Depends(get_db),
):
    wf = db.query(ResearchWorkflow).filter(ResearchWorkflow.id == workflow_id).first()
    if wf is None:
        raise HTTPException(status_code=404, detail="ResearchWorkflow not found.")
    orch = ResearchWorkflowOrchestrator(db)
    try:
        wf = orch.retry_workflow(
            wf,
            actor=body.actor if body else "researcher",
            from_step=body.from_step if body else None,
        )
        reconcile_all_graph_outbox(db, batch_size=200)
        return {"item": _row_dict(wf)}
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/research/workflows/{workflow_id}/cancel")
def api_cancel_workflow(
    workflow_id: str,
    body: WorkflowLifecycleActionRequest | None = None,
    db: Session = Depends(get_db),
):
    wf = db.query(ResearchWorkflow).filter(ResearchWorkflow.id == workflow_id).first()
    if wf is None:
        raise HTTPException(status_code=404, detail="ResearchWorkflow not found.")
    orch = ResearchWorkflowOrchestrator(db)
    wf = orch.cancel_workflow(
        wf,
        actor=body.actor if body else "researcher",
        reason=(body.reason if body and body.reason else "Cancelled by user"),
    )
    return {"item": _row_dict(wf)}


@router.get("/research/workflows/{workflow_id}")
def api_get_research_workflow(workflow_id: str, db: Session = Depends(get_db)):
    wf = db.query(ResearchWorkflow).filter(ResearchWorkflow.id == workflow_id).first()
    if wf is None:
        raise HTTPException(status_code=404, detail="ResearchWorkflow not found.")
    tasks = db.query(AgentTask).filter(AgentTask.workflow_id == wf.id).order_by(AgentTask.started_at.asc()).all()
    events = (
        db.query(AgentExecutionEvent)
        .filter(AgentExecutionEvent.workflow_id == wf.id)
        .order_by(AgentExecutionEvent.created_at.asc())
        .all()
    )
    tool_calls = (
        db.query(AgentToolCall)
        .filter(AgentToolCall.workflow_id == wf.id)
        .order_by(AgentToolCall.created_at.asc())
        .all()
    )
    decisions = (
        db.query(ResearchDecision)
        .filter(ResearchDecision.workflow_id == wf.id)
        .order_by(ResearchDecision.created_at.desc())
        .all()
    )
    reports = (
        db.query(ResearchReport)
        .filter(ResearchReport.workflow_id == wf.id)
        .order_by(ResearchReport.version_number.desc())
        .all()
    )
    return {
        "item": _row_dict(wf),
        "agent_tasks": [_row_dict(t) for t in tasks],
        "execution_events": [_row_dict(e) for e in events],
        "tool_calls": [_row_dict(tc) for tc in tool_calls],
        "decisions": [_row_dict(d) for d in decisions],
        "report_versions": [
            {"id": r.id, "version_number": r.version_number, "report_hash": r.report_hash, "created_at": r.created_at.isoformat()}
            for r in reports
        ],
    }


@router.get("/research/workflows/{workflow_id}/evidence")
def api_get_workflow_evidence(workflow_id: str, db: Session = Depends(get_db)):
    packs = (
        db.query(EvidencePack)
        .filter(EvidencePack.workflow_id == workflow_id)
        .order_by(EvidencePack.version.desc())
        .all()
    )
    if not packs:
        return {"packs": [], "latest_pack": None, "items": []}
    latest = packs[0]
    items = db.query(EvidencePackItem).filter(EvidencePackItem.evidence_pack_id == latest.id).all()
    return {
        "packs": [_row_dict(p) for p in packs],
        "latest_pack": _row_dict(latest),
        "items": [_row_dict(i) for i in items],
    }


@router.get("/research/workflows/{workflow_id}/hypotheses")
def api_get_workflow_hypotheses(workflow_id: str, db: Session = Depends(get_db)):
    hyps = (
        db.query(Hypothesis)
        .filter(Hypothesis.workflow_id == workflow_id)
        .order_by(Hypothesis.rank_order.asc())
        .all()
    )
    out = []
    for h in hyps:
        c_res = (
            db.query(ConstraintResult)
            .filter(ConstraintResult.workflow_id == workflow_id, ConstraintResult.hypothesis_id == h.id)
            .all()
        )
        v_runs = (
            db.query(VerificationRun)
            .filter(VerificationRun.workflow_id == workflow_id, VerificationRun.hypothesis_id == h.id)
            .order_by(VerificationRun.created_at.desc())
            .all()
        )
        vr_ids = [vr.id for vr in v_runs]
        v_findings = (
            db.query(VerificationFinding).filter(VerificationFinding.verification_run_id.in_(vr_ids)).all()
            if vr_ids
            else []
        )
        ev_links = db.query(HypothesisEvidenceLink).filter(HypothesisEvidenceLink.hypothesis_id == h.id).all()
        out.append(
            {
                "hypothesis": _row_dict(h),
                "hard_constraints": [_row_dict(c) for c in c_res],
                "verification_runs": [_row_dict(vr) for vr in v_runs],
                "adversarial_findings": [_row_dict(f) for f in v_findings],
                "evidence_links": [_row_dict(lnk) for lnk in ev_links],
            }
        )
    return {"items": out, "total": len(out)}


@router.post("/research/workflows/{workflow_id}/verify")
def api_verify_workflow(workflow_id: str, db: Session = Depends(get_db)):
    wf = db.query(ResearchWorkflow).filter(ResearchWorkflow.id == workflow_id).first()
    if wf is None:
        raise HTTPException(status_code=404, detail="ResearchWorkflow not found.")
    orch = ResearchWorkflowOrchestrator(db)
    vruns = orch.run_verification_stage(wf)
    return {"workflow_id": wf.id, "verification_runs": [_row_dict(vr) for vr in vruns]}


@router.post("/research/workflows/{workflow_id}/decision")
def api_record_workflow_decision(
    workflow_id: str, body: RecordDecisionRequest, db: Session = Depends(get_db)
):
    wf = db.query(ResearchWorkflow).filter(ResearchWorkflow.id == workflow_id).first()
    if wf is None:
        raise HTTPException(status_code=404, detail="ResearchWorkflow not found.")
    orch = ResearchWorkflowOrchestrator(db)
    try:
        dec, report = orch.record_human_decision(
            wf,
            decision=body.decision,
            decided_by=body.decided_by,
            explanation=body.explanation,
            hypothesis_id=body.hypothesis_id,
            assumptions_acknowledged=body.assumptions_acknowledged,
        )
        return {"decision": _row_dict(dec), "report": _row_dict(report)}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/research/workflows/{workflow_id}/report")
def api_get_workflow_report(
    workflow_id: str,
    version: int | None = None,
    db: Session = Depends(get_db),
):
    q = db.query(ResearchReport).filter(ResearchReport.workflow_id == workflow_id)
    if version is not None:
        q = q.filter(ResearchReport.version_number == version)
    report = q.order_by(ResearchReport.version_number.desc()).first()
    if report is None:
        raise HTTPException(status_code=404, detail="ResearchReport not found.")
    return {"item": _row_dict(report)}


@router.get("/stage4/summary")
def api_stage4_summary(db: Session = Depends(get_db)):
    """Stage 5 readiness interface exposing live Stage 4 corpus, exemplar, poem, and research counts."""
    return {
        "reference_documents": db.query(ReferenceDocument).count(),
        "reference_pages": db.query(ReferenceDocumentPage).count(),
        "matrix_exemplars": db.query(MatrixExemplar).count(),
        "matrix_annotations_unresolved": db.query(MatrixAnnotation)
        .filter(MatrixAnnotation.interpretation_status == "UNRESOLVED")
        .count(),
        "poem_documents": db.query(PoemDocument).count(),
        "poem_verses_total": db.query(PoemVerse).filter(PoemVerse.is_synthetic_test.is_(False)).count(),
        "poem_verses_reviewed": db.query(PoemVerse)
        .filter(PoemVerse.is_synthetic_test.is_(False), PoemVerse.reviewer_status.in_(["REVIEWED", "APPROVED"]))
        .count(),
        "matrix_poem_links_confirmed": db.query(MatrixPoemLink)
        .filter(MatrixPoemLink.confirmation_status == "SOURCE_CONFIRMED")
        .count(),
        "matrix_poem_links_proposed": db.query(MatrixPoemLink)
        .filter(MatrixPoemLink.confirmation_status == "PROPOSED_AWAITING_REVIEW")
        .count(),
        "research_workflows": db.query(ResearchWorkflow).count(),
        "hypotheses_total": db.query(Hypothesis).count(),
        "reports_published": db.query(ResearchReport).count(),
    }
