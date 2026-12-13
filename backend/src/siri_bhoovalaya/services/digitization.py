"""End-to-end digitization pipeline with persistent state machine, idempotency, and graph projection sync."""

from datetime import datetime, timezone
import time
import uuid
from sqlalchemy.orm import Session

from siri_bhoovalaya.config import get_settings
from siri_bhoovalaya.db.models import (
    Artifact,
    CellObservation,
    Matrix,
    MatrixCell,
    MatrixVersion,
    Page,
    ProcessingJob,
    Region,
)
from siri_bhoovalaya.graph.repository import enqueue_graph_projection, reconcile_graph_outbox
from siri_bhoovalaya.logging_config import get_logger
from siri_bhoovalaya.services.annotation_detector import detect_visual_annotations
from siri_bhoovalaya.services.image_pipeline import (
    decode_image,
    encode_png,
    extract_printed_page_number_and_header,
    run_preprocessing_pipeline,
)
from siri_bhoovalaya.services.matrix_detector import (
    detect_matrix_candidate_regions,
    reconstruct_matrix_from_region,
)
from siri_bhoovalaya.services.matrix_validator import validate_matrix_structure
from siri_bhoovalaya.services.ocr.tesseract_adapter import get_ocr_adapter
from siri_bhoovalaya.services.page_classifier import classify_page_from_evidence
from siri_bhoovalaya.services.pdf_renderer import render_image_as_pages, render_pdf_pages
from siri_bhoovalaya.storage.minio_adapter import get_storage

logger = get_logger(__name__)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _now_iso() -> str:
    return _utcnow().isoformat()


def transition_job_state(
    db: Session,
    job: ProcessingJob,
    new_state: str,
    progress: float | None = None,
    error_details: str | None = None,
    metrics_update: dict | None = None,
) -> None:
    history = list(job.state_history_json or [])
    history.append({"state": new_state, "timestamp": _now_iso()})
    job.status = new_state
    job.state_history_json = history
    if progress is not None:
        job.progress = round(float(progress), 4)
    if new_state == "VALIDATING" and job.started_at is None:
        job.started_at = _utcnow()
    if new_state in ("COMPLETED", "FAILED", "CANCELLED", "PARTIALLY_COMPLETED", "PENDING_REVIEW"):
        job.completed_at = _utcnow()
    if error_details is not None:
        job.error_details = error_details
    if metrics_update:
        merged = dict(job.metrics_json or {})
        merged.update(metrics_update)
        job.metrics_json = merged
    db.commit()


def _is_cancelled(db: Session, job_id: str) -> bool:
    db.expire_all()
    job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
    return job is not None and job.status == "CANCELLED"


def process_page_digitization(
    db: Session,
    page: Page,
    job: ProcessingJob | None = None,
    force_reprocess: bool = False,
) -> dict:
    """Run preprocessing, classification, region detection, matrix reconstruction, segmentation, OCR, and validation on one page."""
    settings = get_settings()
    storage = get_storage()
    ocr = get_ocr_adapter()
    metrics: dict[str, float] = {}

    if force_reprocess:
        # Clear prior derived regions and matrices for this page before fresh run (original page is untouched)
        db.query(Matrix).filter(Matrix.page_id == page.id).delete()
        db.query(Region).filter(Region.page_id == page.id).delete()
        db.commit()

    # 1. PREPROCESSING (preserving all 7 distinct representations!)
    if job:
        transition_job_state(db, job, "PREPROCESSING", progress=max(job.progress, 0.35))
    t0 = time.perf_counter()
    orig_bytes = storage.get_bytes(page.original_uri)
    orig_bgr = decode_image(orig_bytes)
    prep = run_preprocessing_pipeline(orig_bgr, parent_uri=page.original_uri)
    metrics["preprocessing_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)

    # 1b. VISUAL COLOR & ANNOTATION DETECTION (strictly separated from semantic interpretation!)
    annotations = detect_visual_annotations(
        prep["color_analysis_bgr"], run_external_label_ocr=True
    )

    base_prefix = f"artifacts/{page.artifact_id}/pages/{page.page_number}"
    orient_obj = storage.put_bytes(
        settings.minio_bucket_derived,
        f"{base_prefix}/orientation_corrected.png",
        encode_png(prep["geometrically_corrected_bgr"]),
        content_type="image/png",
    )
    enh_obj = storage.put_bytes(
        settings.minio_bucket_derived,
        f"{base_prefix}/enhanced.png",
        encode_png(prep["enhanced_bgr"]),
        content_type="image/png",
    )
    gray_obj = storage.put_bytes(
        settings.minio_bucket_derived,
        f"{base_prefix}/grayscale.png",
        encode_png(prep["grayscale"]),
        content_type="image/png",
    )
    color_obj = storage.put_bytes(
        settings.minio_bucket_derived,
        f"{base_prefix}/color_analysis.png",
        encode_png(prep["color_analysis_bgr"]),
        content_type="image/png",
    )
    overlay_obj = storage.put_bytes(
        settings.minio_bucket_derived,
        f"{base_prefix}/annotation_overlay.png",
        encode_png(annotations["overlay_bgr"]),
        content_type="image/png",
    )
    thresh_obj = storage.put_bytes(
        settings.minio_bucket_derived,
        f"{base_prefix}/thresholded.png",
        encode_png(prep["thresholded"]),
        content_type="image/png",
    )

    page.processed_uri = orient_obj.uri
    page.derived_uris_json = {
        "original": page.original_uri,
        "orientation_corrected": orient_obj.uri,
        "geometrically_corrected": orient_obj.uri,
        "enhanced": enh_obj.uri,
        "grayscale": gray_obj.uri,
        "color_analysis": color_obj.uri,
        "overlay": overlay_obj.uri,
        "thresholded": thresh_obj.uri,
    }
    quality_with_meta = dict(prep["quality"])
    quality_with_meta["cardinal_rotation_cw"] = prep["cardinal_rotation_cw"]
    quality_with_meta["reversibility_ok"] = prep["reversibility_ok"]
    quality_with_meta["reversibility_max_error_px"] = prep["reversibility_max_error_px"]
    quality_with_meta["annotations_summary"] = {
        "yellow_bands": len(annotations["yellow_bands"]),
        "highlighted_cells": len(annotations["highlighted_cells"]),
        "chromatic_regions": annotations["total_chromatic_regions"],
        "diagonal_lines": len(annotations["diagonal_markings"]),
        "connecting_paths": len(annotations["connecting_paths"]),
        "external_labels": len(annotations["external_labels"]),
        "traversal_indicators": len(annotations["numbered_traversal_indicators"]),
    }
    page.quality_json = quality_with_meta
    page.transforms_json = prep["transforms"]
    page.status = "PREPROCESSED"
    db.commit()

    # 2. CLASSIFYING & DETECTING ARTIFACTS (purely evidence-based, zero page-index hardcoding!)
    if job:
        transition_job_state(db, job, "CLASSIFYING", progress=max(job.progress, 0.48))
    t1 = time.perf_counter()
    _, _, header_text = extract_printed_page_number_and_header(
        orig_bgr, prep["geometrically_corrected_bgr"], prep["cardinal_rotation_cw"]
    )
    matrix_candidates = detect_matrix_candidate_regions(
        prep["geometrically_corrected_bgr"],
        prep["color_analysis_bgr"],
        prep["thresholded"],
        annotations=annotations,
    )
    classification = classify_page_from_evidence(
        prep["geometrically_corrected_bgr"],
        prep["color_analysis_bgr"],
        prep["thresholded"],
        annotations=annotations,
        matrix_candidates=matrix_candidates,
        header_text=header_text,
        run_body_ocr=True,
    )
    metrics["classification_ms"] = round((time.perf_counter() - t1) * 1000.0, 2)

    page.page_category = classification.page_category
    page.category_confidence = classification.confidence

    if job:
        transition_job_state(db, job, "DETECTING_ARTIFACTS", progress=max(job.progress, 0.56))

    # Idempotency check: if regions already exist and not force_reprocess, avoid duplicating
    existing_regions = db.query(Region).filter(Region.page_id == page.id).all()
    if not existing_regions:
        persisted_regions: list[tuple[Region, dict]] = []
        for idx, reg in enumerate(classification.regions):
            bx = reg.bbox
            crop_bgr = prep["enhanced_bgr"][
                bx["y"] : bx["y"] + bx["h"], bx["x"] : bx["x"] + bx["w"]
            ]
            crop_uri = None
            if crop_bgr.size > 0:
                crop_obj = storage.put_bytes(
                    settings.minio_bucket_derived,
                    f"{base_prefix}/regions/region_{idx + 1}.png",
                    encode_png(crop_bgr),
                    content_type="image/png",
                )
                crop_uri = crop_obj.uri

            meta = dict(reg.metadata)
            # Run prose/marginal OCR if region is non-matrix and crop exists
            if reg.region_type in ("KANNADA_PROSE", "MARGINAL_METADATA") and crop_bgr.size > 0:
                ocr_res = ocr.recognize_region(encode_png(crop_bgr))
                meta["ocr_raw_text"] = ocr_res.raw_text
                meta["ocr_engine"] = ocr_res.engine_name

            region_row = Region(
                id=str(uuid.uuid4()),
                page_id=page.id,
                region_type=reg.region_type,
                polygon_json=reg.polygon,
                bbox_json=reg.bbox,
                confidence=reg.confidence,
                crop_uri=crop_uri,
                metadata_json=meta,
            )
            db.add(region_row)
            persisted_regions.append((region_row, reg.bbox))
            enqueue_graph_projection(
                db,
                "Region",
                region_row.id,
                "UPSERT_REGION",
                {
                    "region_id": region_row.id,
                    "page_id": page.id,
                    "region_type": region_row.region_type,
                    "confidence": region_row.confidence,
                },
            )
        db.commit()
    else:
        persisted_regions = [
            (r, r.bbox_json) for r in existing_regions if r.bbox_json is not None
        ]

    # 3. RECONSTRUCTING MATRIX & SEGMENTING CELLS (Hybrid glyph + line engine!)
    grid_regions = [
        (r, bx)
        for r, bx in persisted_regions
        if r.region_type in ("CAKRA_MATRIX", "NUMERICAL_SYMBOL_TABLE", "COLUMNAR_ARRANGEMENT")
    ]
    existing_matrices = db.query(Matrix).filter(Matrix.page_id == page.id).all()
    created_matrix_ids: list[str] = [m.id for m in existing_matrices]

    if grid_regions and not existing_matrices:
        if job:
            transition_job_state(db, job, "RECONSTRUCTING_MATRIX", progress=max(job.progress, 0.66))

        t2 = time.perf_counter()
        ocr_mode = classification.ocr_mode_recommendation
        for m_idx, (region_row, bbox) in enumerate(grid_regions):
            rmeta = region_row.metadata_json or {}
            reconstructed = reconstruct_matrix_from_region(
                original_page_bgr=orig_bgr,
                preprocessed_bgr=prep["geometrically_corrected_bgr"],
                thresholded_inv=prep["thresholded"],
                region_bbox=bbox,
                page_mapper=prep["coordinate_mapper"],
                region_quad=rmeta.get("quad"),
                color_analysis_bgr=prep["color_analysis_bgr"],
                is_yellow_framed=bool(rmeta.get("is_yellow_framed")),
                matrix_type_hint=classification.layout_classification or rmeta.get("layout_hint"),
                extract_crops=True,
            )
            if reconstructed is None:
                continue

            if job:
                transition_job_state(db, job, "SEGMENTING_CELLS", progress=max(job.progress, 0.78))

            matrix_id = str(uuid.uuid4())
            rect_obj = storage.put_bytes(
                settings.minio_bucket_derived,
                f"{base_prefix}/matrices/{matrix_id}/rectified.png",
                reconstructed.rectified_png,
                content_type="image/png",
            )
            mat_overlay_obj = storage.put_bytes(
                settings.minio_bucket_derived,
                f"{base_prefix}/matrices/{matrix_id}/overlay.png",
                reconstructed.overlay_png,
                content_type="image/png",
            )

            matrix_row = Matrix(
                id=matrix_id,
                page_id=page.id,
                region_id=region_row.id,
                matrix_type=reconstructed.matrix_type,
                rows=reconstructed.rows,
                columns=reconstructed.columns,
                active_version=1,
                status="PENDING_REVIEW",
                validation_status="PENDING_REVIEW",
                rectified_uri=rect_obj.uri,
                source_quad_json=reconstructed.source_quad_original,
            )
            db.add(matrix_row)

            version_row = MatrixVersion(
                id=str(uuid.uuid4()),
                matrix_id=matrix_id,
                version_number=1,
                transform_json={
                    "transform_matrix_3x3": reconstructed.transform_matrix_3x3,
                    "source_quad_processed": reconstructed.source_quad_processed,
                    "source_quad_original": reconstructed.source_quad_original,
                    "row_separators": reconstructed.row_separators,
                    "col_separators": reconstructed.col_separators,
                    "row_centers": reconstructed.row_centers,
                    "col_centers": reconstructed.col_centers,
                    "reconstruction_method": reconstructed.reconstruction_method,
                    "spacing_stats": reconstructed.spacing_stats,
                    "glyph_clipping_rate": reconstructed.glyph_clipping_rate,
                    "reversibility_max_error_px": reconstructed.reversibility_max_error_px,
                    "matrix_overlay_uri": mat_overlay_obj.uri,
                    "ocr_mode": ocr_mode,
                    "visual_annotations": annotations["annotations"][:120],
                },
                recognition_model_version=f"tesseract+cv:{ocr._get_version()}",
                created_by="system",
                approved_at=None,  # Never auto-approve unverified results
            )
            db.add(version_row)
            db.flush()

            cell_dicts_for_validation: list[dict] = []
            for cell in reconstructed.cells:
                cell_prefix = f"{base_prefix}/matrices/{matrix_id}/v1/r{cell.row_number:02d}_c{cell.column_number:02d}"
                orig_crop_obj = storage.put_bytes(
                    settings.minio_bucket_derived,
                    f"{cell_prefix}_orig.png",
                    cell.original_crop_png,
                    content_type="image/png",
                )
                enh_crop_obj = storage.put_bytes(
                    settings.minio_bucket_derived,
                    f"{cell_prefix}_enh.png",
                    cell.enhanced_crop_png,
                    content_type="image/png",
                )
                ctx_crop_obj = storage.put_bytes(
                    settings.minio_bucket_derived,
                    f"{cell_prefix}_ctx.png",
                    cell.context_crop_png,
                    content_type="image/png",
                )

                # Use color-preserving original crop for multi-candidate OCR (LAB lightness handles coloured cells!)
                ocr_res = ocr.recognize_cell(
                    cell.original_crop_png or cell.enhanced_crop_png,
                    mode=ocr_mode,
                )
                cell_id = str(uuid.uuid4())
                cell_row = MatrixCell(
                    id=cell_id,
                    matrix_version_id=version_row.id,
                    row_number=cell.row_number,
                    column_number=cell.column_number,
                    row_index=cell.row_index,
                    column_index=cell.column_index,
                    bbox_json=cell.bbox_rectified,
                    polygon_json=cell.polygon_rectified,
                    original_coords_json={
                        "bbox": cell.bbox_original,
                        "polygon": cell.polygon_original,
                    },
                    rectified_coords_json={
                        "bbox": cell.bbox_rectified,
                        "polygon": cell.polygon_rectified,
                        "dominant_bg_hex": cell.dominant_bg_hex,
                        "glyph_count": cell.glyph_count,
                        "is_empty_cell": cell.is_empty_cell,
                    },
                    raw_ocr=ocr_res.raw_text,
                    accepted_value=None,  # Must remain unapproved until human review
                    confidence=ocr_res.confidence,
                    segmentation_confidence=cell.segmentation_confidence,
                    crop_uri=orig_crop_obj.uri,
                    enhanced_crop_uri=enh_crop_obj.uri,
                    context_crop_uri=ctx_crop_obj.uri,
                    review_status="UNREVIEWED",
                )
                db.add(cell_row)

                cand_payload = ocr_res.to_candidate_dicts()
                if ocr_res.uncertainty_explanation:
                    # Attach uncertainty metadata cleanly on observation recipe/candidates without altering schema
                    recipe_str = f"{ocr_res.preprocessing_recipe} | uncertainty: {ocr_res.uncertainty_explanation}"[:250]
                else:
                    recipe_str = ocr_res.preprocessing_recipe[:250]

                obs_row = CellObservation(
                    id=str(uuid.uuid4()),
                    matrix_cell_id=cell_id,
                    model_name=ocr_res.engine_name,
                    model_version=ocr_res.model_version,
                    preprocessing_recipe=recipe_str,
                    candidate_json=cand_payload,
                    raw_text=ocr_res.raw_text,
                    confidence=ocr_res.confidence,
                    crop_uri=orig_crop_obj.uri,
                    review_status="UNREVIEWED",
                )
                db.add(obs_row)

                cell_dicts_for_validation.append(
                    {
                        "row_number": cell.row_number,
                        "column_number": cell.column_number,
                        "bbox_json": cell.bbox_rectified,
                        "crop_uri": orig_crop_obj.uri,
                    }
                )

                enqueue_graph_projection(
                    db,
                    "Cell",
                    cell_id,
                    "UPSERT_CELL",
                    {
                        "cell_id": cell_id,
                        "matrix_id": matrix_id,
                        "version_number": 1,
                        "row_number": cell.row_number,
                        "column_number": cell.column_number,
                        "raw_ocr": ocr_res.raw_text,
                        "accepted_value": None,
                        "review_status": "UNREVIEWED",
                    },
                )

            # 4. VALIDATING MATRIX
            if job:
                transition_job_state(db, job, "VALIDATING_MATRIX", progress=max(job.progress, 0.90))

            report = validate_matrix_structure(
                rows=reconstructed.rows,
                columns=reconstructed.columns,
                cells=cell_dicts_for_validation,
                reversibility_ok=reconstructed.reversibility_ok,
                irregular_spacing_warnings=reconstructed.irregular_spacing_warnings,
            )
            val_dict = report.to_dict()
            val_dict["reconstruction_method"] = reconstructed.reconstruction_method
            val_dict["glyph_clipping_rate"] = reconstructed.glyph_clipping_rate
            val_dict["reversibility_max_error_px"] = reconstructed.reversibility_max_error_px
            matrix_row.validation_status = report.status
            matrix_row.validation_json = val_dict

            enqueue_graph_projection(
                db,
                "Matrix",
                matrix_id,
                "UPSERT_MATRIX",
                {
                    "matrix_id": matrix_id,
                    "page_id": page.id,
                    "rows": matrix_row.rows,
                    "columns": matrix_row.columns,
                    "active_version": 1,
                    "matrix_type": matrix_row.matrix_type,
                    "validation_status": matrix_row.validation_status,
                },
            )
            created_matrix_ids.append(matrix_id)

        metrics["matrix_and_segmentation_ms"] = round((time.perf_counter() - t2) * 1000.0, 2)
        db.commit()

    page.status = "PENDING_REVIEW" if created_matrix_ids else "COMPLETED"
    enqueue_graph_projection(
        db,
        "Page",
        page.id,
        "UPSERT_PAGE",
        {
            "page_id": page.id,
            "artifact_id": page.artifact_id,
            "page_number": page.page_number,
            "width": page.width,
            "height": page.height,
            "page_category": page.page_category,
            "status": page.status,
        },
    )
    db.commit()

    # Best-effort immediate reconciliation to FalkorDB (failures stay in outbox for retry)
    t_sync = time.perf_counter()
    sync_result = reconcile_graph_outbox(db, batch_size=1000)
    metrics["graph_projection_ms"] = round((time.perf_counter() - t_sync) * 1000.0, 2)

    return {
        "page_id": page.id,
        "page_category": page.page_category,
        "region_count": len(persisted_regions),
        "matrix_ids": created_matrix_ids,
        "graph_sync": sync_result,
        "metrics": metrics,
    }


def run_artifact_digitization_pipeline(
    db: Session,
    artifact_id: str,
    job_id: str,
    dpi: int | None = None,
) -> dict:
    """Execute the full Stage 1 workflow for an uploaded artifact."""
    settings = get_settings()
    storage = get_storage()

    artifact = db.query(Artifact).filter(Artifact.id == artifact_id).first()
    job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
    if artifact is None or job is None:
        raise LookupError("Artifact or ProcessingJob not found.")

    try:
        if _is_cancelled(db, job_id):
            return {"status": "CANCELLED"}

        # VALIDATING
        transition_job_state(db, job, "VALIDATING", progress=0.10)
        artifact.status = "VALIDATING"
        db.commit()

        raw_bytes = storage.get_bytes(artifact.storage_uri)

        # RENDERING (idempotent: skip rendering pages that already exist)
        transition_job_state(db, job, "RENDERING", progress=0.20)
        artifact.status = "RENDERING"
        db.commit()

        t_render = time.perf_counter()
        existing_pages = (
            db.query(Page)
            .filter(Page.artifact_id == artifact.id)
            .order_by(Page.page_number.asc())
            .all()
        )
        if not existing_pages:
            if artifact.mime_type == "application/pdf":
                rendered_pages = render_pdf_pages(raw_bytes, dpi=dpi)
            else:
                rendered_pages = render_image_as_pages(raw_bytes)

            artifact.page_count = len(rendered_pages)
            for rp in rendered_pages:
                base_prefix = f"artifacts/{artifact.id}/pages/{rp.page_number}"
                orig_obj = storage.put_bytes(
                    settings.minio_bucket_derived,
                    f"{base_prefix}/original.png",
                    rp.png_bytes,
                    content_type="image/png",
                )
                thumb_obj = storage.put_bytes(
                    settings.minio_bucket_derived,
                    f"{base_prefix}/thumbnail.jpg",
                    rp.thumbnail_bytes,
                    content_type="image/jpeg",
                )
                page_row = Page(
                    id=str(uuid.uuid4()),
                    artifact_id=artifact.id,
                    page_number=rp.page_number,
                    original_uri=orig_obj.uri,
                    thumbnail_uri=thumb_obj.uri,
                    width=rp.width,
                    height=rp.height,
                    render_dpi=rp.render_dpi,
                    status="RENDERED",
                )
                db.add(page_row)
                enqueue_graph_projection(
                    db,
                    "Page",
                    page_row.id,
                    "UPSERT_PAGE",
                    {
                        "page_id": page_row.id,
                        "artifact_id": artifact.id,
                        "page_number": page_row.page_number,
                        "width": page_row.width,
                        "height": page_row.height,
                        "page_category": page_row.page_category,
                        "status": page_row.status,
                    },
                )
            db.commit()
            existing_pages = (
                db.query(Page)
                .filter(Page.artifact_id == artifact.id)
                .order_by(Page.page_number.asc())
                .all()
            )
        render_ms = round((time.perf_counter() - t_render) * 1000.0, 2)

        # Process each page
        page_results = []
        failed_pages = 0
        any_matrix = False
        for idx, page in enumerate(existing_pages):
            if _is_cancelled(db, job_id):
                artifact.status = "CANCELLED"
                db.commit()
                return {"status": "CANCELLED"}
            try:
                res = process_page_digitization(db, page, job=job)
                page_results.append(res)
                if res["matrix_ids"]:
                    any_matrix = True
            except Exception as page_exc:  # noqa: BLE001
                failed_pages += 1
                page.status = "FAILED"
                db.commit()
                logger.error(
                    "page_digitization_failed",
                    artifact_id=artifact.id,
                    page_id=page.id,
                    error=str(page_exc),
                )

        if failed_pages == len(existing_pages) and existing_pages:
            final_status = "FAILED"
        elif failed_pages > 0:
            final_status = "PARTIALLY_COMPLETED"
        elif any_matrix:
            final_status = "PENDING_REVIEW"
        else:
            final_status = "COMPLETED"

        artifact.status = final_status
        enqueue_graph_projection(
            db,
            "Artifact",
            artifact.id,
            "UPSERT_ARTIFACT",
            {
                "artifact_id": artifact.id,
                "project_id": artifact.project_id,
                "filename": artifact.filename,
                "sha256": artifact.sha256,
                "mime_type": artifact.mime_type,
                "status": final_status,
            },
        )
        transition_job_state(
            db,
            job,
            final_status,
            progress=1.0,
            metrics_update={"rendering_ms": render_ms, "pages_processed": len(page_results)},
        )
        reconcile_graph_outbox(db, batch_size=500)
        return {
            "status": final_status,
            "artifact_id": artifact.id,
            "page_count": len(existing_pages),
            "pages": page_results,
        }
    except Exception as exc:  # noqa: BLE001
        logger.exception("artifact_digitization_failed", artifact_id=artifact_id, job_id=job_id)
        artifact.status = "FAILED"
        transition_job_state(db, job, "FAILED", error_details=str(exc))
        raise
