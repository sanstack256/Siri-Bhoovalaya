"""Celery background tasks for document digitization, cell reprocessing, and FalkorDB outbox reconciliation."""

from siri_bhoovalaya.db.models import Matrix, MatrixCell, Page, ProcessingJob
from siri_bhoovalaya.db.session import get_session_factory
from siri_bhoovalaya.knowledge.graph.projections.postgres_to_graph import reconcile_all_graph_outbox
from siri_bhoovalaya.logging_config import get_logger
from siri_bhoovalaya.services.digitization import (
    process_page_digitization,
    run_artifact_digitization_pipeline,
    transition_job_state,
)
from siri_bhoovalaya.services.ocr.tesseract_adapter import get_ocr_adapter
from siri_bhoovalaya.storage.minio_adapter import get_storage
from siri_bhoovalaya.workers.celery_app import celery_app

logger = get_logger(__name__)


@celery_app.task(
    bind=True,
    name="siri_bhoovalaya.digitize_artifact",
    queue="digitization",
    max_retries=3,
    default_retry_delay=10,
)
def digitize_artifact_task(self, artifact_id: str, job_id: str, dpi: int | None = None) -> dict:
    db = get_session_factory()()
    try:
        job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
        if job is not None:
            job.celery_task_id = self.request.id
            job.retry_count = int(self.request.retries or 0)
            db.commit()
        return run_artifact_digitization_pipeline(db, artifact_id=artifact_id, job_id=job_id, dpi=dpi)
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "digitize_artifact_task_retry",
            artifact_id=artifact_id,
            job_id=job_id,
            retries=self.request.retries,
            error=str(exc),
        )
        if self.request.retries < self.max_retries:
            raise self.retry(exc=exc, countdown=min(60, 10 * (2**self.request.retries)))
        raise
    finally:
        db.close()


@celery_app.task(
    bind=True,
    name="siri_bhoovalaya.digitize_page",
    queue="digitization",
    max_retries=2,
    default_retry_delay=10,
)
def digitize_page_task(self, page_id: str, job_id: str, force_reprocess: bool = True) -> dict:
    db = get_session_factory()()
    try:
        page = db.query(Page).filter(Page.id == page_id).first()
        job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
        if page is None or job is None:
            raise LookupError("Page or ProcessingJob not found.")
        job.celery_task_id = self.request.id
        job.retry_count = int(self.request.retries or 0)
        db.commit()

        result = process_page_digitization(db, page, job=job, force_reprocess=force_reprocess)
        final_state = "PENDING_REVIEW" if result["matrix_ids"] else "COMPLETED"
        transition_job_state(db, job, final_state, progress=1.0, metrics_update=result.get("metrics"))
        return result
    except Exception as exc:  # noqa: BLE001
        job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
        if job is not None:
            transition_job_state(db, job, "FAILED", error_details=str(exc))
        raise
    finally:
        db.close()


@celery_app.task(
    bind=True,
    name="siri_bhoovalaya.reprocess_matrix_cells",
    queue="digitization",
    max_retries=2,
)
def reprocess_matrix_cells_task(
    self, matrix_id: str, job_id: str, cell_ids: list[str] | None = None
) -> dict:
    from siri_bhoovalaya.db.models import CellObservation
    from siri_bhoovalaya.services.review import get_active_version
    import uuid

    db = get_session_factory()()
    try:
        matrix = db.query(Matrix).filter(Matrix.id == matrix_id).first()
        job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
        if matrix is None or job is None:
            raise LookupError("Matrix or ProcessingJob not found.")
        job.celery_task_id = self.request.id
        transition_job_state(db, job, "PREPROCESSING", progress=0.2)

        active_ver = get_active_version(db, matrix)
        q = db.query(MatrixCell).filter(MatrixCell.matrix_version_id == active_ver.id)
        if cell_ids:
            q = q.filter(MatrixCell.id.in_(cell_ids))
        cells = q.all()

        storage = get_storage()
        ocr = get_ocr_adapter()
        reprocessed = 0
        for cell in cells:
            uri = cell.enhanced_crop_uri or cell.crop_uri
            if not uri:
                continue
            crop_bytes = storage.get_bytes(uri)
            res = ocr.recognize_cell(crop_bytes, mode="numeric")
            cell.raw_ocr = res.raw_text
            cell.confidence = res.confidence
            db.add(
                CellObservation(
                    id=str(uuid.uuid4()),
                    matrix_cell_id=cell.id,
                    model_name=res.engine_name,
                    model_version=res.model_version,
                    preprocessing_recipe=res.preprocessing_recipe,
                    candidate_json=res.to_candidate_dicts(),
                    raw_text=res.raw_text,
                    confidence=res.confidence,
                    crop_uri=uri,
                    review_status=cell.review_status,
                )
            )
            reprocessed += 1

        transition_job_state(
            db, job, "COMPLETED", progress=1.0, metrics_update={"reprocessed_cells": reprocessed}
        )
        return {"matrix_id": matrix_id, "reprocessed_cells": reprocessed}
    except Exception as exc:  # noqa: BLE001
        job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
        if job is not None:
            transition_job_state(db, job, "FAILED", error_details=str(exc))
        raise
    finally:
        db.close()


@celery_app.task(name="siri_bhoovalaya.reconcile_graph_outbox", queue="graph_sync")
def reconcile_graph_outbox_task(batch_size: int = 200) -> dict:
    db = get_session_factory()()
    try:
        return reconcile_all_graph_outbox(db, batch_size=batch_size)
    finally:
        db.close()


@celery_app.task(bind=True, name="siri_bhoovalaya.run_research_workflow", queue="default", max_retries=1)
def run_research_workflow_task(self, workflow_id: str, start_step: str | None = None) -> dict:
    from siri_bhoovalaya.db.stage4_models import ResearchWorkflow
    from siri_bhoovalaya.stage4.agents.orchestrator import ResearchWorkflowOrchestrator

    db = get_session_factory()()
    try:
        wf = db.query(ResearchWorkflow).filter(ResearchWorkflow.id == workflow_id).first()
        if wf is None:
            raise LookupError(f"ResearchWorkflow {workflow_id} not found.")
        wf.celery_task_id = self.request.id
        db.flush()
        orch = ResearchWorkflowOrchestrator(db)
        wf = orch._execute_from_checkpoint(wf, start_step=start_step or (wf.checkpoint_json or {}).get("next_step") or "PLAN_CREATED")
        reconcile_all_graph_outbox(db, batch_size=200)
        return {"workflow_id": wf.id, "state": wf.state, "outcome": wf.outcome}
    finally:
        db.close()


@celery_app.task(bind=True, name="siri_bhoovalaya.ingest_historical_graphrag", queue="default", max_retries=2)
def ingest_historical_graphrag_corpus_task(self, force_update: bool = False) -> dict:
    from siri_bhoovalaya.graphrag.service import get_historical_graphrag_service

    db = get_session_factory()()
    try:
        svc = get_historical_graphrag_service()
        return svc.ingest_default_historical_corpus(db, force_update=force_update)
    finally:
        db.close()


@celery_app.task(bind=True, name="siri_bhoovalaya.precompute_intelligence_layer", queue="default", max_retries=2)
def precompute_intelligence_layer_task(self, force_rebuild: bool = False) -> dict:
    """Background Celery task precomputing Cross-Bandha, Cross-Shloka, Pattern Mining & FalkorDB Knowledge Graph."""
    from siri_bhoovalaya.intelligence.service import get_intelligence_service

    db = get_session_factory()()
    try:
        return get_intelligence_service().ensure_synced(db, force_rebuild=force_rebuild)
    finally:
        db.close()


@celery_app.task(bind=True, name="siri_bhoovalaya.digitize_pdf_collection", queue="default", max_retries=1)
def digitize_pdf_collection_task(
    self,
    page_indices: list[int] | None = None,
    dpi: int = 160,
    ocr_workers: int = 6,
    force_redigitize_unverified: bool = False,
) -> dict:
    """Background Celery task digitizing all matrix occurrences across the 69-page reference PDF."""
    from siri_bhoovalaya.services.collection_digitizer import digitize_all_reference_pdf_matrices

    db = get_session_factory()()
    try:
        return digitize_all_reference_pdf_matrices(
            db,
            page_indices=page_indices,
            dpi=dpi,
            ocr_workers=ocr_workers,
            force_redigitize_unverified=force_redigitize_unverified,
        )
    finally:
        db.close()


@celery_app.task(bind=True, name="siri_bhoovalaya.run_chakra_analysis_batch", queue="default", max_retries=2)
def run_chakra_analysis_batch_task(
    self,
    scope: str = "ALL_COLLECTION",
    matrix_ids: list[str] | None = None,
    concurrency: int = 3,
    force_reanalyze: bool = False,
    requested_by: str = "celery_worker",
    existing_job_id: str | None = None,
) -> dict:
    """Background Celery task orchestrating bounded-concurrency Chakra collection analysis."""
    from siri_bhoovalaya.analysis.engine import get_chakra_analysis_engine

    db = get_session_factory()()
    try:
        return get_chakra_analysis_engine().run_batch(
            db,
            scope=scope,
            matrix_ids=matrix_ids,
            concurrency=concurrency,
            force_reanalyze=force_reanalyze,
            requested_by=requested_by,
            existing_job_id=existing_job_id,
        )
    finally:
        db.close()
