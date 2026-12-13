"""Offline reference-PDF Cakra digitizer.

Extracts actual 27x27 (or detected-dimension) Siri Bhoovalaya Cakra matrices from the supplied
reference PDF into native PostgreSQL tables (matrices, matrix_versions, matrix_cells,
cell_observations) so the runtime application operates purely on structured digital matrix data
without ever rendering or depending on the PDF.

Never fabricates missing cell values: uncertain or blank cells are explicitly marked UNREVIEWED
or ILLEGIBLE with their exact OCR confidence preserved.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import os
import uuid
import cv2
import fitz
import numpy as np
from sqlalchemy.orm import Session

from siri_bhoovalaya.db.models import (
    Artifact,
    CellObservation,
    Matrix,
    MatrixCell,
    MatrixVersion,
    Page,
    Project,
)
from siri_bhoovalaya.decode.kannada_composer import seed_reference_1_64_mappings
from siri_bhoovalaya.services.annotation_detector import detect_visual_annotations
from siri_bhoovalaya.services.image_pipeline import run_preprocessing_pipeline
from siri_bhoovalaya.services.matrix_detector import (
    detect_matrix_candidate_regions,
    reconstruct_matrix_from_region,
)
from siri_bhoovalaya.services.matrix_validator import validate_matrix_structure
from siri_bhoovalaya.services.ocr.tesseract_adapter import get_ocr_adapter


DEFAULT_PDF_PATHS = (
    "/app/data/reference/WhatsApp Image 2026-12-13 at 19.49.pdf",
    "data/reference/WhatsApp Image 2026-12-13 at 19.49.pdf",
    "../data/reference/WhatsApp Image 2026-12-13 at 19.49.pdf",
)

# Default Cakra pages in the supplied reference PDF (1-based PDF page index, label, ocr_mode)
DEFAULT_CAKRA_PAGES: list[tuple[int, str, str]] = [
    (2, "CAKRA_NUMERICAL_P2", "numeric"),
    (3, "CAKRA_CHARACTER_P3", "kannada"),
]


def _resolve_pdf_path(pdf_path: str | None = None) -> str:
    if pdf_path and os.path.exists(pdf_path):
        return pdf_path
    for p in DEFAULT_PDF_PATHS:
        if os.path.exists(p):
            return p
    raise FileNotFoundError("Supplied reference PDF not found on disk.")


def _render_page_bgr(doc: fitz.Document, page_idx_1based: int, dpi: int = 160) -> np.ndarray:
    page = doc[page_idx_1based - 1]
    zoom = dpi / 72.0
    pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
    rgb = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)


def digitize_reference_cakras_to_db(
    db: Session,
    *,
    pdf_path: str | None = None,
    pages_spec: list[tuple[int, str, str]] | None = None,
    dpi: int = 160,
) -> list[dict]:
    """Idempotently extract real Cakra grids from the offline PDF into native PostgreSQL tables."""
    seed_reference_1_64_mappings(db)
    resolved = _resolve_pdf_path(pdf_path)
    with open(resolved, "rb") as f:
        pdf_bytes = f.read()
    pdf_sha = hashlib.sha256(pdf_bytes).hexdigest()
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")

    project = db.query(Project).filter(Project.name == "Siri Bhoovalaya Digital Cakras").first()
    if project is None:
        project = Project(
            id=str(uuid.uuid4()),
            name="Siri Bhoovalaya Digital Cakras",
            description="Native digitized Cakra matrices extracted offline from supplied reference source.",
        )
        db.add(project)
        db.flush()

    artifact = db.query(Artifact).filter(Artifact.sha256 == pdf_sha, Artifact.project_id == project.id).first()
    if artifact is None:
        artifact = Artifact(
            id=str(uuid.uuid4()),
            project_id=project.id,
            filename=os.path.basename(resolved),
            mime_type="application/pdf",
            file_size=len(pdf_bytes),
            sha256=pdf_sha,
            storage_uri=f"offline-reference://{pdf_sha}",
            page_count=len(doc),
            status="DIGITIZED",
            source_notes="OFFLINE_REFERENCE_ONLY",
        )
        db.add(artifact)
        db.flush()

    ocr = get_ocr_adapter()
    specs = pages_spec or DEFAULT_CAKRA_PAGES
    results: list[dict] = []

    for pdf_page_idx, matrix_type_label, ocr_mode in specs:
        page = (
            db.query(Page)
            .filter(Page.artifact_id == artifact.id, Page.page_number == pdf_page_idx)
            .first()
        )
        existing_matrix = (
            db.query(Matrix)
            .filter(Matrix.page_id == page.id, Matrix.matrix_type == matrix_type_label)
            .first()
            if page is not None
            else None
        )
        if existing_matrix is not None:
            ver = (
                db.query(MatrixVersion)
                .filter(
                    MatrixVersion.matrix_id == existing_matrix.id,
                    MatrixVersion.version_number == existing_matrix.active_version,
                )
                .first()
            )
            results.append(
                {
                    "matrix_id": existing_matrix.id,
                    "matrix_version_id": ver.id if ver else None,
                    "matrix_type": existing_matrix.matrix_type,
                    "rows": existing_matrix.rows,
                    "columns": existing_matrix.columns,
                    "reused": True,
                }
            )
            continue

        orig_bgr = _render_page_bgr(doc, pdf_page_idx, dpi=dpi)
        h_img, w_img = orig_bgr.shape[:2]

        if page is None:
            page = Page(
                id=str(uuid.uuid4()),
                artifact_id=artifact.id,
                page_number=pdf_page_idx,
                original_uri=f"offline-reference://{pdf_sha}/page-{pdf_page_idx}",
                width=w_img,
                height=h_img,
                render_dpi=dpi,
                page_category="CAKRA_MATRIX",
                category_confidence=0.95,
                status="DIGITIZED",
            )
            db.add(page)
            db.flush()

        prep = run_preprocessing_pipeline(orig_bgr, parent_uri=page.original_uri)
        rect_bgr = prep["geometrically_corrected_bgr"]
        ann = detect_visual_annotations(prep["color_analysis_bgr"], run_external_label_ocr=False)
        candidates = detect_matrix_candidate_regions(
            rect_bgr,
            prep["color_analysis_bgr"],
            prep["thresholded"],
            annotations=ann,
        )
        if not candidates:
            raise RuntimeError(f"No matrix region detected on reference PDF page {pdf_page_idx}.")
        best_cand = candidates[0]
        recon = reconstruct_matrix_from_region(
            orig_bgr,
            rect_bgr,
            prep["thresholded"],
            best_cand["bbox"],
            prep["coordinate_mapper"],
            region_quad=best_cand.get("quad"),
            color_analysis_bgr=prep["color_analysis_bgr"],
            is_yellow_framed=bool(best_cand.get("is_yellow_framed")),
            extract_crops=True,
        )
        if recon is None:
            raise RuntimeError(f"Matrix reconstruction returned None on reference PDF page {pdf_page_idx}.")

        rows_n = int(recon.rows)
        cols_n = int(recon.columns)
        matrix = Matrix(
            id=str(uuid.uuid4()),
            page_id=page.id,
            matrix_type=matrix_type_label,
            rows=rows_n,
            columns=cols_n,
            active_version=1,
            status="PENDING_REVIEW",
            validation_status="PENDING_REVIEW",
            source_quad_json=best_cand.get("quad"),
        )
        db.add(matrix)
        db.flush()

        mv = MatrixVersion(
            id=str(uuid.uuid4()),
            matrix_id=matrix.id,
            version_number=1,
            transform_json={
                "source_pdf_sha256": pdf_sha,
                "source_pdf_page_index": pdf_page_idx,
                "reconstruction_method": recon.reconstruction_method,
                "ocr_mode": ocr_mode,
            },
            recognition_model_version=getattr(ocr, "model_version", "tesseract-5"),
            created_by="offline_cakra_digitizer",
            created_at=datetime.now(timezone.utc),
        )
        db.add(mv)
        db.flush()

        def _ocr_single_cell(cell_info):
            bbox = cell_info.bbox_rectified
            crop_png = cell_info.enhanced_crop_png or cell_info.original_crop_png
            if crop_png:
                ocr_res = ocr.recognize_cell(crop_png, mode=ocr_mode)
                return (
                    (ocr_res.raw_text or "").strip() or None,
                    float(ocr_res.confidence or 0.0),
                    ocr_res.to_candidate_dicts(),
                    ocr_res,
                )
            x, y, w, h = int(bbox["x"]), int(bbox["y"]), int(bbox["w"]), int(bbox["h"])
            crop = prep["enhanced_bgr"][max(0, y) : max(1, y + h), max(0, x) : max(1, x + w)]
            ok_enc, buf = cv2.imencode(".png", crop)
            if ok_enc and crop.size > 0:
                ocr_res = ocr.recognize_cell(buf.tobytes(), mode=ocr_mode)
                return (
                    (ocr_res.raw_text or "").strip() or None,
                    float(ocr_res.confidence or 0.0),
                    ocr_res.to_candidate_dicts(),
                    ocr_res,
                )
            return None, 0.0, [], None

        with ThreadPoolExecutor(max_workers=4) as pool:
            ocr_outputs = list(pool.map(_ocr_single_cell, recon.cells))

        populated = 0
        unresolved = 0
        cells_list: list[MatrixCell] = []
        for cell_info, (raw_text, conf, cand_json, ocr_res) in zip(recon.cells, ocr_outputs, strict=True):
            r1 = int(cell_info.row_number)
            c1 = int(cell_info.column_number)
            bbox = cell_info.bbox_rectified

            if raw_text:
                populated += 1
            else:
                unresolved += 1

            cell = MatrixCell(
                id=str(uuid.uuid4()),
                matrix_version_id=mv.id,
                row_number=r1,
                column_number=c1,
                row_index=r1 - 1,
                column_index=c1 - 1,
                bbox_json=bbox,
                raw_ocr=raw_text,
                accepted_value=None,  # Never auto-approve unverified OCR!
                confidence=round(conf, 4),
                review_status="UNREVIEWED",
            )
            db.add(cell)
            db.flush()
            cells_list.append(cell)

            if ocr_res is not None and (raw_text or cand_json):
                db.add(
                    CellObservation(
                        id=str(uuid.uuid4()),
                        matrix_cell_id=cell.id,
                        model_name=ocr_res.engine_name,
                        model_version=ocr_res.model_version,
                        preprocessing_recipe=f"offline_digitizer:{ocr_mode}",
                        candidate_json=cand_json,
                        raw_text=raw_text,
                        confidence=round(conf, 4),
                        review_status="UNREVIEWED",
                    )
                )

        val_rep = validate_matrix_structure(
            rows=rows_n,
            columns=cols_n,
            cells=[
                {
                    "row_number": c.row_number,
                    "column_number": c.column_number,
                    "bbox_json": c.bbox_json,
                }
                for c in cells_list
            ],
            reversibility_ok=bool(recon.reversibility_ok),
        )
        matrix.validation_json = val_rep.to_dict()
        matrix.validation_status = val_rep.status
        db.commit()
        results.append(
            {
                "matrix_id": matrix.id,
                "matrix_version_id": mv.id,
                "matrix_type": matrix.matrix_type,
                "rows": rows_n,
                "columns": cols_n,
                "total_cells": len(cells_list),
                "populated_ocr_cells": populated,
                "unresolved_cells": unresolved,
                "reused": False,
            }
        )

    return results
