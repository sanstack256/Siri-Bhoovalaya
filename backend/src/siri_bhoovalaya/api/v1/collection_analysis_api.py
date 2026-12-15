"""Complete Chakra Collection Analysis, Batch Orchestration, Position Intelligence,
Side-by-Side Comparison, and 22-Section Report REST API.
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from siri_bhoovalaya.analysis.cell_and_position import get_cell_position_intelligence
from siri_bhoovalaya.analysis.collection import (
    compare_matrices_side_by_side,
    run_collection_cross_matrix_analysis,
)
from siri_bhoovalaya.analysis.engine import get_chakra_analysis_engine
from siri_bhoovalaya.db.analysis_models import (
    ChakraAnalysisDecision,
    ChakraAnalysisRun,
    ChakraBatchJob,
    ChakraCrossMatrixLink,
    ChakraDetectedPattern,
)
from siri_bhoovalaya.db.models import Matrix, MatrixVersion
from siri_bhoovalaya.db.session import get_db
from siri_bhoovalaya.services.collection_digitizer import digitize_all_reference_pdf_matrices
from siri_bhoovalaya.storage.minio_adapter import get_storage

router = APIRouter(prefix="/collection", tags=["Chakra Collection Analysis & Reports"])


class DigitizeCollectionRequest(BaseModel):
    page_indices: list[int] | None = None
    dpi: int = Field(default=160, ge=110, le=300)
    ocr_workers: int = Field(default=6, ge=1, le=8)
    force_redigitize_unverified: bool = False
    async_mode: bool = False


class BatchAnalyzeRequest(BaseModel):
    scope: str = Field(
        default="ALL_COLLECTION",
        description="SINGLE | SELECTED | ALL_APPROVED | ALL_COLLECTION | RETRY_FAILED | RESUME",
    )
    matrix_ids: list[str] | None = None
    concurrency: int = Field(default=3, ge=1, le=6)
    force_reanalyze: bool = False
    async_mode: bool = False
    requested_by: str = Field(default="researcher", min_length=1, max_length=128)


class AnalyzeSingleRequest(BaseModel):
    force: bool = False


class DecisionRequest(BaseModel):
    matrix_id: str = Field(..., min_length=1)
    target_type: str = Field(..., description="REPORT | PATTERN | HYPOTHESIS | CROSS_MATRIX_LINK")
    target_id: str = Field(..., min_length=1)
    decision: str = Field(..., description="APPROVED | REJECTED | NEEDS_REVIEW | DEFERRED")
    reviewer_id: str = Field(default="researcher", min_length=1, max_length=128)
    rationale: str | None = Field(default=None, max_length=2000)
    analysis_run_id: str | None = None


@router.get("/dashboard")
def api_collection_dashboard(
    pdf_page: int | None = Query(default=None, ge=1),
    dimensions: str | None = Query(default=None),
    analysis_status: str | None = Query(default=None),
    bandha_available: bool | None = Query(default=None),
    review_status: str | None = Query(default=None),
    duplicate_only: bool = Query(default=False),
    page_category: str | None = Query(default=None),
    search: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    """Return all 14 live persisted Collection KPIs, filterable matrix list, facets, and recent batch jobs."""
    return get_chakra_analysis_engine().get_collection_dashboard(
        db,
        pdf_page=pdf_page,
        dimensions=dimensions,
        analysis_status=analysis_status,
        bandha_available=bandha_available,
        review_status=review_status,
        duplicate_only=duplicate_only,
        page_category=page_category,
        search=search,
    )


@router.post("/digitize-all")
def api_digitize_pdf_collection(
    body: DigitizeCollectionRequest | None = None,
    db: Session = Depends(get_db),
):
    """Idempotently digitize all matrix occurrences from sorted_by_page_number.pdf into PostgreSQL."""
    req = body or DigitizeCollectionRequest()
    if req.async_mode:
        from siri_bhoovalaya.workers.tasks import digitize_pdf_collection_task

        task = digitize_pdf_collection_task.delay(
            page_indices=req.page_indices,
            dpi=req.dpi,
            ocr_workers=req.ocr_workers,
            force_redigitize_unverified=req.force_redigitize_unverified,
        )
        return {"status": "QUEUED", "celery_task_id": task.id}

    return digitize_all_reference_pdf_matrices(
        db,
        page_indices=req.page_indices,
        dpi=req.dpi,
        ocr_workers=req.ocr_workers,
        force_redigitize_unverified=req.force_redigitize_unverified,
    )


@router.post("/batch/run")
def api_run_batch_analysis(
    body: BatchAnalyzeRequest | None = None,
    db: Session = Depends(get_db),
):
    """Run batch Chakra analysis (Single, Selected, All Approved, All Collection, Retry Failed, Resume)."""
    req = body or BatchAnalyzeRequest()
    if req.async_mode:
        from siri_bhoovalaya.workers.tasks import run_chakra_analysis_batch_task

        job = ChakraBatchJob(
            id=str(uuid.uuid4()),
            scope=req.scope.upper(),
            matrix_ids_json=req.matrix_ids or [],
            concurrency=req.concurrency,
            force_reanalyze=req.force_reanalyze,
            status="QUEUED",
            total_matrices=len(req.matrix_ids or []),
            per_matrix_status_json={},
            error_log_json=[],
            requested_by=req.requested_by,
        )
        db.add(job)
        db.commit()
        task = run_chakra_analysis_batch_task.delay(
            scope=req.scope,
            matrix_ids=req.matrix_ids,
            concurrency=req.concurrency,
            force_reanalyze=req.force_reanalyze,
            requested_by=req.requested_by,
            existing_job_id=job.id if req.matrix_ids else None,
        )
        job.celery_task_id = task.id
        db.commit()
        return {"status": "QUEUED", "job_id": job.id, "celery_task_id": task.id}

    return get_chakra_analysis_engine().run_batch(
        db,
        scope=req.scope,
        matrix_ids=req.matrix_ids,
        concurrency=req.concurrency,
        force_reanalyze=req.force_reanalyze,
        requested_by=req.requested_by,
    )


@router.get("/batch/jobs")
def api_list_batch_jobs(limit: int = Query(default=20, ge=1, le=100), db: Session = Depends(get_db)):
    """List persisted Chakra collection batch analysis jobs."""
    jobs = db.query(ChakraBatchJob).order_by(ChakraBatchJob.created_at.desc()).limit(limit).all()
    return {
        "total": len(jobs),
        "items": [
            {
                "job_id": j.id,
                "scope": j.scope,
                "status": j.status,
                "concurrency": j.concurrency,
                "total_matrices": j.total_matrices,
                "completed_count": j.completed_count,
                "partial_count": j.partial_count,
                "failed_count": j.failed_count,
                "skipped_count": j.skipped_count,
                "error_count": len(j.error_log_json or []),
                "celery_task_id": j.celery_task_id,
                "requested_by": j.requested_by,
                "started_at": j.started_at.isoformat() if j.started_at else None,
                "completed_at": j.completed_at.isoformat() if j.completed_at else None,
                "created_at": j.created_at.isoformat(),
            }
            for j in jobs
        ],
    }


@router.get("/batch/jobs/{job_id}")
def api_get_batch_job(job_id: str, db: Session = Depends(get_db)):
    """Inspect detailed per-matrix status, errors, and progress for a batch analysis job."""
    j = db.query(ChakraBatchJob).filter(ChakraBatchJob.id == job_id).first()
    if j is None:
        raise HTTPException(status_code=404, detail="Batch job not found.")
    return {
        "job_id": j.id,
        "scope": j.scope,
        "status": j.status,
        "concurrency": j.concurrency,
        "force_reanalyze": j.force_reanalyze,
        "total_matrices": j.total_matrices,
        "completed_count": j.completed_count,
        "partial_count": j.partial_count,
        "failed_count": j.failed_count,
        "skipped_count": j.skipped_count,
        "per_matrix_status": j.per_matrix_status_json or {},
        "errors": j.error_log_json or [],
        "celery_task_id": j.celery_task_id,
        "started_at": j.started_at.isoformat() if j.started_at else None,
        "completed_at": j.completed_at.isoformat() if j.completed_at else None,
        "created_at": j.created_at.isoformat(),
    }


@router.post("/matrices/{matrix_id}/analyze")
def api_analyze_single_matrix(
    matrix_id: str,
    body: AnalyzeSingleRequest | None = None,
    db: Session = Depends(get_db),
):
    """Run or re-run the complete 10-stage Chakra Analysis Engine on one matrix."""
    try:
        return get_chakra_analysis_engine().analyze_matrix(
            db, matrix_id, force=bool(body.force) if body else False
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/matrices/{matrix_id}/analysis")
def api_get_matrix_analysis(
    matrix_id: str,
    auto_run_if_missing: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    """Return the latest complete Chakra Intelligence Profile, 22-section Report, Patterns, Decisions & Cross-Matrix Links."""
    m = db.query(Matrix).filter(Matrix.id == matrix_id).first()
    if m is None:
        raise HTTPException(status_code=404, detail="Matrix not found.")

    run = (
        db.query(ChakraAnalysisRun)
        .filter(ChakraAnalysisRun.matrix_id == matrix_id, ChakraAnalysisRun.is_latest.is_(True))
        .first()
    )
    if run is None and auto_run_if_missing:
        get_chakra_analysis_engine().analyze_matrix(db, matrix_id, force=False)
        run = (
            db.query(ChakraAnalysisRun)
            .filter(ChakraAnalysisRun.matrix_id == matrix_id, ChakraAnalysisRun.is_latest.is_(True))
            .first()
        )
    if run is None:
        return {
            "matrix_id": matrix_id,
            "matrix_type": m.matrix_type,
            "dimensions": {"rows": m.rows, "columns": m.columns},
            "analysis_status": "AWAITING_ANALYSIS",
            "run": None,
        }

    patterns = (
        db.query(ChakraDetectedPattern)
        .filter(ChakraDetectedPattern.analysis_run_id == run.id)
        .order_by(ChakraDetectedPattern.confidence.desc())
        .all()
    )
    decisions = (
        db.query(ChakraAnalysisDecision)
        .filter(ChakraAnalysisDecision.matrix_id == matrix_id)
        .order_by(ChakraAnalysisDecision.created_at.desc())
        .limit(50)
        .all()
    )
    links = (
        db.query(ChakraCrossMatrixLink)
        .filter(
            (ChakraCrossMatrixLink.source_matrix_id == matrix_id)
            | (ChakraCrossMatrixLink.target_matrix_id == matrix_id)
        )
        .order_by(ChakraCrossMatrixLink.composite_score.desc())
        .limit(30)
        .all()
    )
    history_rows = (
        db.query(ChakraAnalysisRun)
        .filter(ChakraAnalysisRun.matrix_id == matrix_id)
        .order_by(ChakraAnalysisRun.created_at.desc())
        .limit(20)
        .all()
    )

    # Enrich cross-matrix links with peer label/page
    peer_ids = {
        (lk.target_matrix_id if lk.source_matrix_id == matrix_id else lk.source_matrix_id)
        for lk in links
    }
    peer_map: dict[str, dict[str, Any]] = {}
    if peer_ids:
        for pm in db.query(Matrix).filter(Matrix.id.in_(peer_ids)).all():
            pv = (
                db.query(MatrixVersion)
                .filter(MatrixVersion.matrix_id == pm.id, MatrixVersion.version_number == pm.active_version)
                .first()
            )
            ptj = dict(pv.transform_json or {}) if pv else {}
            peer_map[pm.id] = {
                "matrix_id": pm.id,
                "matrix_type": pm.matrix_type,
                "rows": pm.rows,
                "columns": pm.columns,
                "pdf_page_index": ptj.get("source_pdf_page_index"),
                "printed_page": ptj.get("printed_page"),
            }

    return {
        "matrix_id": matrix_id,
        "matrix_type": m.matrix_type,
        "matrix_status": m.status,
        "dimensions": {"rows": m.rows, "columns": m.columns},
        "active_version": m.active_version,
        "analysis_status": run.status,
        "run": {
            "analysis_run_id": run.id,
            "matrix_version_id": run.matrix_version_id,
            "status": run.status,
            "pdf_page_index": run.pdf_page_index,
            "printed_page_number": run.printed_page_number,
            "analysis_engine_version": run.analysis_engine_version,
            "mapping_version": run.mapping_version,
            "bandha_spec_version": run.bandha_spec_version,
            "graphrag_corpus_version": run.graphrag_corpus_version,
            "matrix_content_sha256": run.matrix_content_sha256,
            "stage_statuses": run.stage_statuses_json,
            "structural": run.structural_json,
            "cell_summary": run.cell_summary_json,
            "position_summary": run.position_summary_json,
            "pattern_summary": run.pattern_summary_json,
            "traversal": run.traversal_json,
            "mapping": run.mapping_json,
            "research": run.research_json,
            "hypotheses": run.hypotheses_json,
            "verification": run.verification_json,
            "confidence": run.confidence_json,
            "unresolved_questions": run.unresolved_questions_json,
            "report": run.report_json,
            "reproducibility_manifest": run.reproducibility_manifest_json,
            "review_status": run.review_status,
            "reviewer_id": run.reviewer_id,
            "reviewer_notes": run.reviewer_notes,
            "warnings": run.warnings_json,
            "elapsed_ms": run.elapsed_ms,
            "completed_at": run.completed_at.isoformat() if run.completed_at else None,
            "created_at": run.created_at.isoformat(),
        },
        "patterns": [
            {
                "id": p.id,
                "pattern_type": p.pattern_type,
                "title": p.title,
                "coordinates": p.coordinates_json,
                "detection_method": p.detection_method,
                "supporting_observations": p.supporting_observations_json,
                "confidence": p.confidence,
                "alternative_explanations": p.alternative_explanations_json,
                "review_status": p.review_status,
                "reviewer_id": p.reviewer_id,
                "reviewer_note": p.reviewer_note,
            }
            for p in patterns
        ],
        "cross_matrix_links": [
            {
                "id": lk.id,
                "peer": peer_map.get(
                    lk.target_matrix_id if lk.source_matrix_id == matrix_id else lk.source_matrix_id,
                    {"matrix_id": lk.target_matrix_id if lk.source_matrix_id == matrix_id else lk.source_matrix_id},
                ),
                "relationship_type": lk.relationship_type,
                "dimensions": lk.dimensions_json,
                "composite_score": lk.composite_score,
                "confidence": lk.confidence,
                "is_duplicate_candidate": lk.is_duplicate_candidate,
                "transform_label": lk.transform_label,
                "evidence": lk.evidence_json,
                "explanation": lk.explanation,
                "review_status": lk.review_status,
            }
            for lk in links
        ],
        "decisions": [
            {
                "decision_id": d.id,
                "target_type": d.target_type,
                "target_id": d.target_id,
                "decision": d.decision,
                "reviewer_id": d.reviewer_id,
                "rationale": d.rationale,
                "created_at": d.created_at.isoformat(),
            }
            for d in decisions
        ],
        "analysis_history": [
            {
                "analysis_run_id": h.id,
                "matrix_version_id": h.matrix_version_id,
                "status": h.status,
                "is_latest": h.is_latest,
                "analysis_engine_version": h.analysis_engine_version,
                "matrix_content_sha256": h.matrix_content_sha256,
                "elapsed_ms": h.elapsed_ms,
                "created_at": h.created_at.isoformat(),
            }
            for h in history_rows
        ],
    }


@router.get("/matrices/{matrix_id}/positions/{row}/{col}")
def api_get_matrix_cell_position(
    matrix_id: str,
    row: int,
    col: int,
    radius: int = Query(default=1, ge=1, le=3),
    db: Session = Depends(get_db),
):
    """Live Cell-Level & Position Intelligence for any (row, col) of any matrix in the collection."""
    m = db.query(Matrix).filter(Matrix.id == matrix_id).first()
    if m is None:
        raise HTTPException(status_code=404, detail="Matrix not found.")
    ver = (
        db.query(MatrixVersion)
        .filter(MatrixVersion.matrix_id == m.id, MatrixVersion.version_number == m.active_version)
        .first()
    )
    if ver is None:
        raise HTTPException(status_code=404, detail="Active matrix version not found.")
    try:
        return get_cell_position_intelligence(db, matrix=m, version=ver, row=row, col=col, radius=radius)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/matrices/{matrix_id}/image/{kind}")
def api_get_matrix_image(
    matrix_id: str,
    kind: str,
    db: Session = Depends(get_db),
):
    """Serve persisted original or rectified matrix PNG from MinIO for Matrix Analysis Workspace inspection."""
    if kind not in ("original", "rectified"):
        raise HTTPException(status_code=422, detail="kind must be 'original' or 'rectified'.")
    m = db.query(Matrix).filter(Matrix.id == matrix_id).first()
    if m is None:
        raise HTTPException(status_code=404, detail="Matrix not found.")
    ver = (
        db.query(MatrixVersion)
        .filter(MatrixVersion.matrix_id == m.id, MatrixVersion.version_number == m.active_version)
        .first()
    )
    tj = dict(ver.transform_json or {}) if ver else {}
    uri = tj.get("original_page_uri" if kind == "original" else "rectified_matrix_uri")
    if not uri or not str(uri).startswith("s3://"):
        raise HTTPException(status_code=404, detail=f"No stored {kind} image URI for this matrix.")
    try:
        data = get_storage().get_bytes(str(uri))
        return Response(content=data, media_type="image/png", headers={"Cache-Control": "public, max-age=3600"})
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=404, detail=f"Image object could not be retrieved: {exc}") from exc


@router.post("/relationships/recompute")
def api_recompute_collection_relationships(db: Session = Depends(get_db)):
    """Recompute all collection-level cross-matrix relationships & duplicate/transform matches and project to FalkorDB."""
    return run_collection_cross_matrix_analysis(db, project_to_falkordb=True)


@router.get("/relationships")
def api_list_collection_relationships(
    relationship_type: str | None = Query(default=None),
    duplicates_only: bool = Query(default=False),
    min_score: float = Query(default=0.0, ge=0.0, le=1.0),
    limit: int = Query(default=60, ge=1, le=200),
    db: Session = Depends(get_db),
):
    """Browse collection-level cross-matrix relationships across all Chakras."""
    q = db.query(ChakraCrossMatrixLink).filter(ChakraCrossMatrixLink.review_status != "REJECTED")
    if relationship_type:
        q = q.filter(ChakraCrossMatrixLink.relationship_type == relationship_type.upper())
    if duplicates_only:
        q = q.filter(ChakraCrossMatrixLink.is_duplicate_candidate.is_(True))
    if min_score > 0:
        q = q.filter(ChakraCrossMatrixLink.composite_score >= min_score)
    rows = q.order_by(ChakraCrossMatrixLink.composite_score.desc()).limit(limit).all()

    m_ids = {r.source_matrix_id for r in rows} | {r.target_matrix_id for r in rows}
    m_info: dict[str, dict[str, Any]] = {}
    if m_ids:
        for m in db.query(Matrix).filter(Matrix.id.in_(m_ids)).all():
            ver = (
                db.query(MatrixVersion)
                .filter(MatrixVersion.matrix_id == m.id, MatrixVersion.version_number == m.active_version)
                .first()
            )
            tj = dict(ver.transform_json or {}) if ver else {}
            m_info[m.id] = {
                "matrix_id": m.id,
                "matrix_type": m.matrix_type,
                "rows": m.rows,
                "columns": m.columns,
                "pdf_page_index": tj.get("source_pdf_page_index"),
                "printed_page": tj.get("printed_page"),
            }

    return {
        "total": len(rows),
        "items": [
            {
                "id": r.id,
                "source": m_info.get(r.source_matrix_id, {"matrix_id": r.source_matrix_id}),
                "target": m_info.get(r.target_matrix_id, {"matrix_id": r.target_matrix_id}),
                "relationship_type": r.relationship_type,
                "dimensions": r.dimensions_json,
                "composite_score": r.composite_score,
                "confidence": r.confidence,
                "is_duplicate_candidate": r.is_duplicate_candidate,
                "transform_label": r.transform_label,
                "evidence": r.evidence_json,
                "explanation": r.explanation,
                "review_status": r.review_status,
            }
            for r in rows
        ],
    }


@router.get("/compare")
def api_compare_matrices(
    matrix_ids: str = Query(..., description="Comma-separated matrix IDs (2..4)"),
    db: Session = Depends(get_db),
):
    """Compare two or more matrices side-by-side with cell diffs, shared sequences, and transform checks."""
    ids = [x.strip() for x in matrix_ids.split(",") if x.strip()]
    try:
        return compare_matrices_side_by_side(db, ids)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/decisions")
def api_record_researcher_decision(body: DecisionRequest, db: Session = Depends(get_db)):
    """Record researcher approval/rejection on a report, pattern, hypothesis, or cross-matrix link."""
    try:
        return get_chakra_analysis_engine().record_decision(
            db,
            matrix_id=body.matrix_id,
            target_type=body.target_type,
            target_id=body.target_id,
            decision=body.decision,
            reviewer_id=body.reviewer_id,
            rationale=body.rationale,
            analysis_run_id=body.analysis_run_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
