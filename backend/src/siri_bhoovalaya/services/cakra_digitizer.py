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
from siri_bhoovalaya.decoder.specifications.traversal_registry import get_chakra_1_numerical_p39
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
        accepted_labels = {matrix_type_label, matrix_type_label.replace("CAKRA_", "CHAKRA_")}
        existing_matrix = (
            db.query(Matrix)
            .filter(Matrix.page_id == page.id, Matrix.matrix_type.in_(accepted_labels))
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

    ensure_verified_chakra1_numerical_version(db)
    return results


def ensure_verified_chakra1_numerical_version(db: Session) -> dict | None:
    """Idempotently create immutable MatrixVersion v2 for Chakra 1 Numerical Matrix (p.39 / PDF p.2).

    Preserves raw OCR MatrixVersion v1 completely intact for audit comparison (v1 vs v2) while
    setting active_version = 2 with all 729 source-verified 1–64 numerical literals (including the
    single source-printed compound cell (20,5) = '54-1') and marking the matrix VERIFIED / immutable.
    """
    matrix = (
        db.query(Matrix)
        .filter(Matrix.matrix_type.in_(["CAKRA_NUMERICAL_P2", "CHAKRA_NUMERICAL_P2"]))
        .order_by(Matrix.created_at.asc())
        .first()
    )
    if matrix is None:
        return None

    spec = get_chakra_1_numerical_p39()
    expected_sha = spec["content_sha256"]

    existing_v2 = (
        db.query(MatrixVersion)
        .filter(MatrixVersion.matrix_id == matrix.id, MatrixVersion.version_number == 2)
        .first()
    )
    if existing_v2 is not None:
        if (existing_v2.transform_json or {}).get("content_sha256") == expected_sha:
            if matrix.active_version != 2 or matrix.status != "VERIFIED":
                matrix.active_version = 2
                matrix.status = "VERIFIED"
                matrix.validation_status = "VERIFIED"
                db.commit()
            return {
                "matrix_id": matrix.id,
                "version_number": 2,
                "matrix_version_id": existing_v2.id,
                "status": "ALREADY_VERIFIED",
                "total_cells": 729,
                "content_sha256": expected_sha,
            }

    v1 = (
        db.query(MatrixVersion)
        .filter(MatrixVersion.matrix_id == matrix.id, MatrixVersion.version_number == 1)
        .first()
    )
    v1_cell_map: dict[tuple[int, int], MatrixCell] = {}
    if v1 is not None:
        for c in db.query(MatrixCell).filter(MatrixCell.matrix_version_id == v1.id).all():
            v1_cell_map[(c.row_number, c.column_number)] = c

    now_utc = datetime.now(timezone.utc)
    mv2 = MatrixVersion(
        id=str(uuid.uuid4()),
        matrix_id=matrix.id,
        version_number=2,
        transform_json={
            "parent_version_id": v1.id if v1 else None,
            "source_pdf_sha256": spec["source_pdf_sha256"],
            "source_pdf_page_index": spec["source_pdf_page"],
            "printed_page": spec["printed_page"],
            "spec_version": spec["spec_version"],
            "content_sha256": expected_sha,
            "immutable": True,
            "verification_method": "DIRECT_350DPI_VISUAL_TRANSCRIPTION_AND_P104_SHLOKA_CROSSCHECK",
        },
        recognition_model_version="human_verified_printed_p39_v2",
        created_by="source_p39_verified_v2",
        approved_at=now_utc,
        created_at=now_utc,
    )
    db.add(mv2)
    db.flush()

    corrected_cells: list[dict] = []
    for item in spec["cells"]:
        r_num = int(item["row"])
        c_num = int(item["col"])
        raw_lit = str(item["raw_literal"])
        prev_c = v1_cell_map.get((r_num, c_num))
        prev_val = (prev_c.accepted_value if (prev_c and prev_c.accepted_value is not None) else (prev_c.raw_ocr if prev_c else None))
        if prev_val != raw_lit:
            corrected_cells.append({"row": r_num, "col": c_num, "v1_ocr": prev_val, "v2_verified": raw_lit})

        db.add(
            MatrixCell(
                id=str(uuid.uuid4()),
                matrix_version_id=mv2.id,
                row_number=r_num,
                column_number=c_num,
                row_index=r_num - 1,
                column_index=c_num - 1,
                bbox_json=prev_c.bbox_json if prev_c else None,
                polygon_json=prev_c.polygon_json if prev_c else None,
                original_coords_json=prev_c.original_coords_json if prev_c else None,
                rectified_coords_json=prev_c.rectified_coords_json if prev_c else None,
                crop_uri=prev_c.crop_uri if prev_c else None,
                enhanced_crop_uri=prev_c.enhanced_crop_uri if prev_c else None,
                context_crop_uri=prev_c.context_crop_uri if prev_c else None,
                raw_ocr=prev_c.raw_ocr if prev_c else raw_lit,
                accepted_value=raw_lit,
                confidence=1.0,
                segmentation_confidence=prev_c.segmentation_confidence if prev_c else 1.0,
                review_status="APPROVED",
            )
        )

    matrix.active_version = 2
    matrix.status = "VERIFIED"
    matrix.validation_status = "VERIFIED"
    db.commit()
    return {
        "matrix_id": matrix.id,
        "version_number": 2,
        "matrix_version_id": mv2.id,
        "status": "CREATED_IMMUTABLE_V2",
        "total_cells": 729,
        "corrected_from_v1_count": len(corrected_cells),
        "content_sha256": expected_sha,
    }
