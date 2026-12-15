"""Complete 69-Page Reference PDF Collection Digitizer.

Idempotently discovers, classifies, reconstructs, and digitizes ALL matrix occurrences
in the supplied 69-page Siri Bhoovalaya PDF (`sorted_by_page_number.pdf` /
`WhatsApp Image 2026-12-13 at 19.49.pdf`) into native PostgreSQL tables
(`pages`, `matrices`, `matrix_versions`, `matrix_cells`, `cell_observations`),
uploads original & rectified matrix images to MinIO (`sb-derived`), and links
existing `MatrixExemplar` records without duplicating entities.

Strict scientific invariants:
- NEVER alters or overwrites the immutable Reference Chakra (Adhyaya 1 Puta 1 p.2 v2).
- NEVER forces non-grid diagrams (e.g. p.1 symbol table, p.66 dot/columnar diagram,
  p.67–69 poem pages) into a 27×27 matrix.
- Preserves actual detected dimensions (R×C) for every matrix.
- NEVER silently auto-approves raw OCR (`accepted_value=None`, `review_status='UNREVIEWED'`).
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import os
import re
import time
import uuid
from typing import Any

import cv2
import fitz
import numpy as np
from PIL import Image
import pytesseract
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
from siri_bhoovalaya.db.stage4_models import MatrixExemplar, ReferenceDocumentPage
from siri_bhoovalaya.decode.kannada_composer import seed_reference_1_64_mappings
from siri_bhoovalaya.logging_config import get_logger
from siri_bhoovalaya.services.annotation_detector import detect_visual_annotations
from siri_bhoovalaya.services.cakra_digitizer import (
    _render_page_bgr,
    _resolve_pdf_path,
    ensure_verified_chakra1_numerical_version,
)
from siri_bhoovalaya.services.image_pipeline import run_preprocessing_pipeline
from siri_bhoovalaya.services.matrix_detector import (
    detect_matrix_candidate_regions,
    reconstruct_matrix_from_region,
)
from siri_bhoovalaya.services.matrix_validator import validate_matrix_structure
from siri_bhoovalaya.services.ocr.fast_libtesseract import get_fast_ocr_session
from siri_bhoovalaya.services.page_classifier import classify_page_from_evidence
from siri_bhoovalaya.storage.minio_adapter import get_storage

logger = get_logger(__name__)

_PRINTED_PAGE_RE = re.compile(r"[-–—\s]*(\d{2,3})[-–—\s]*")

NON_MATRIX_PAGE_CATEGORIES = frozenset(
    {
        "SYMBOL_TABLE_PAGE",
        "POEM_PAGE",
        "PROSE_EXPLANATION_PAGE",
        "UNCERTAIN_DEFERRED",
    }
)


def _extract_printed_page_number(rect_bgr: np.ndarray) -> str | None:
    """Attempt to read a printed page number (e.g. '-39-'..'-108-') from top/bottom page margins."""
    h, w = rect_bgr.shape[:2]
    bands = [
        rect_bgr[0 : int(h * 0.09), int(w * 0.25) : int(w * 0.75)],
        rect_bgr[int(h * 0.91) : h, int(w * 0.25) : int(w * 0.75)],
    ]
    for band in bands:
        if band.size == 0:
            continue
        try:
            gray = cv2.cvtColor(band, cv2.COLOR_BGR2GRAY)
            up = cv2.resize(gray, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)
            txt = pytesseract.image_to_string(
                Image.fromarray(up),
                lang="eng",
                config="--psm 7 -c tessedit_char_whitelist=0123456789- ",
                timeout=3,
            ).strip()
            for m in _PRINTED_PAGE_RE.finditer(txt):
                val = int(m.group(1))
                if 1 <= val <= 500:
                    return str(val)
        except Exception:  # noqa: BLE001
            continue
    return None


def _matrix_type_code(page_category: str, pdf_page_idx: int) -> str:
    prefix_map = {
        "NUMERICAL_MATRIX_PAGE": "CHAKRA_NUMERICAL",
        "CHARACTER_MATRIX_PAGE": "CHAKRA_CHARACTER",
        "BANDHA_DIAGRAM_PAGE": "BANDHA_DIAGRAM",
        "COORDINATE_MATRIX_PAGE": "COORDINATE_MATRIX",
        "REORDERED_MAPPING_PAGE": "REORDERED_MAPPING",
        "MIXED_CONTENT_PAGE": "MIXED_MATRIX",
    }
    prefix = prefix_map.get(page_category, "MATRIX_GRID")
    return f"{prefix}_P{pdf_page_idx}"


def _encode_png(bgr: np.ndarray, max_dim: int = 1600) -> bytes:
    h, w = bgr.shape[:2]
    if max(h, w) > max_dim:
        scale = max_dim / float(max(h, w))
        bgr = cv2.resize(
            bgr,
            (max(1, int(round(w * scale))), max(1, int(round(h * scale)))),
            interpolation=cv2.INTER_AREA,
        )
    ok, buf = cv2.imencode(".png", bgr)
    return buf.tobytes() if ok else b""


def _upload_matrix_images_safe(
    pdf_sha: str,
    pdf_page_idx: int,
    orig_bgr: np.ndarray,
    rect_matrix_bgr: np.ndarray | None,
) -> tuple[str | None, str | None]:
    """Upload original page image & rectified matrix crop into MinIO sb-derived (idempotent)."""
    try:
        storage = get_storage()
        derived_bucket = storage.settings.minio_bucket_derived
        orig_key = f"collection/{pdf_sha[:12]}/p{pdf_page_idx:02d}_original.png"
        orig_bytes = _encode_png(orig_bgr, max_dim=1400)
        orig_uri = None
        if orig_bytes:
            orig_uri = storage.put_bytes(
                derived_bucket, orig_key, orig_bytes, content_type="image/png"
            ).uri
        rect_uri = None
        if rect_matrix_bgr is not None and rect_matrix_bgr.size > 0:
            rect_key = f"collection/{pdf_sha[:12]}/p{pdf_page_idx:02d}_rectified.png"
            rect_bytes = _encode_png(rect_matrix_bgr, max_dim=1400)
            if rect_bytes:
                rect_uri = storage.put_bytes(
                    derived_bucket, rect_key, rect_bytes, content_type="image/png"
                ).uri
        return orig_uri, rect_uri
    except Exception as exc:  # noqa: BLE001
        logger.warning("collection_image_upload_failed", page=pdf_page_idx, error=str(exc))
        return None, None


def _ensure_project_and_artifact(db: Session, resolved_path: str, pdf_bytes: bytes, page_count: int) -> tuple[Project, Artifact, str]:
    pdf_sha = hashlib.sha256(pdf_bytes).hexdigest()
    project = db.query(Project).filter(Project.name == "Siri Bhoovalaya Digital Cakras").first()
    if project is None:
        project = Project(
            id=str(uuid.uuid4()),
            name="Siri Bhoovalaya Digital Cakras",
            description="Native digitized Chakra matrices extracted from the supplied 69-page reference source.",
        )
        db.add(project)
        db.flush()

    artifact = db.query(Artifact).filter(Artifact.sha256 == pdf_sha, Artifact.project_id == project.id).first()
    if artifact is None:
        artifact = Artifact(
            id=str(uuid.uuid4()),
            project_id=project.id,
            filename=os.path.basename(resolved_path),
            mime_type="application/pdf",
            file_size=len(pdf_bytes),
            sha256=pdf_sha,
            storage_uri=f"offline-reference://{pdf_sha}",
            page_count=page_count,
            status="DIGITIZED",
            source_notes="OFFLINE_REFERENCE_ONLY",
        )
        db.add(artifact)
        db.flush()
    return project, artifact, pdf_sha


def _link_exemplar_and_ref_page(
    db: Session,
    *,
    pdf_page_idx: int,
    matrix: Matrix,
    page_category: str,
    printed_page: str | None,
    orig_uri: str | None,
    rect_uri: str | None,
    ann: dict[str, Any],
) -> None:
    """Link existing Stage 4 MatrixExemplar & ReferenceDocumentPage to the canonical Matrix row."""
    ex = (
        db.query(MatrixExemplar)
        .filter(MatrixExemplar.pdf_page_index == pdf_page_idx)
        .first()
    )
    if ex is not None:
        ex.linked_matrix_id = matrix.id
        ex.detected_rows = matrix.rows
        ex.detected_cols = matrix.columns
        if printed_page and not ex.printed_page_number:
            ex.printed_page_number = printed_page
        if page_category:
            ex.layout_classification = page_category
        if orig_uri:
            ex.page_image_uri = orig_uri
        if rect_uri:
            ex.processed_crop_uri = rect_uri
        ex.updated_at = datetime.now(timezone.utc)

    ref_page = (
        db.query(ReferenceDocumentPage)
        .filter(ReferenceDocumentPage.pdf_page_index == pdf_page_idx)
        .first()
    )
    if ref_page is not None:
        ref_page.page_classification = page_category
        if printed_page and not ref_page.printed_page_number:
            ref_page.printed_page_number = printed_page
            ref_page.printed_page_number_status = "OCR_EXTRACTED"
        if orig_uri and not ref_page.original_image_uri:
            ref_page.original_image_uri = orig_uri
        if rect_uri and not ref_page.processed_image_uri:
            ref_page.processed_image_uri = rect_uri


def digitize_all_reference_pdf_matrices(
    db: Session,
    *,
    pdf_path: str | None = None,
    page_indices: list[int] | None = None,
    dpi: int = 160,
    ocr_workers: int = 6,
    force_redigitize_unverified: bool = False,
) -> dict[str, Any]:
    """Idempotently digitize EVERY matrix occurrence across all 69 pages of the reference PDF.

    - Preserves immutable Reference Chakra (p.2 v2) untouched.
    - Preserves non-grid pages (p.1 symbol table, p.66 non-grid columnar diagram, p.67–69 poems)
      strictly as non-matrix pages without forcing them into 27×27 matrices.
    - Returns a complete inventory of digitized, reused, skipped non-matrix, and failed pages.
    """
    t0 = time.perf_counter()
    seed_reference_1_64_mappings(db)
    resolved = _resolve_pdf_path(pdf_path)
    with open(resolved, "rb") as f:
        pdf_bytes = f.read()

    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    total_pages = len(doc)
    _, artifact, pdf_sha = _ensure_project_and_artifact(db, resolved, pdf_bytes, total_pages)
    fast_ocr = get_fast_ocr_session()

    target_pages = page_indices if page_indices is not None else list(range(1, total_pages + 1))

    digitized_items: list[dict[str, Any]] = []
    reused_items: list[dict[str, Any]] = []
    non_matrix_pages: list[dict[str, Any]] = []
    failed_pages: list[dict[str, Any]] = []

    for pdf_page_idx in target_pages:
        if not (1 <= pdf_page_idx <= total_pages):
            continue
        try:
            page_row = (
                db.query(Page)
                .filter(Page.artifact_id == artifact.id, Page.page_number == pdf_page_idx)
                .first()
            )
            existing_matrix = (
                db.query(Matrix)
                .filter(Matrix.page_id == page_row.id)
                .order_by(Matrix.created_at.asc())
                .first()
                if page_row is not None
                else None
            )

            # Reuse existing matrix if present (NEVER touch VERIFIED / immutable matrices!)
            if existing_matrix is not None and (
                existing_matrix.status == "VERIFIED" or not force_redigitize_unverified
            ):
                ver = (
                    db.query(MatrixVersion)
                    .filter(
                        MatrixVersion.matrix_id == existing_matrix.id,
                        MatrixVersion.version_number == existing_matrix.active_version,
                    )
                    .first()
                )
                tj = dict(ver.transform_json or {}) if ver else {}
                # Backfill original/rectified MinIO image URIs & exemplar linkage if missing
                if not tj.get("rectified_matrix_uri") or not tj.get("original_page_uri"):
                    orig_bgr = _render_page_bgr(doc, pdf_page_idx, dpi=dpi)
                    prep = run_preprocessing_pipeline(orig_bgr, parent_uri=f"offline-reference://{pdf_sha}/page-{pdf_page_idx}")
                    ann = detect_visual_annotations(prep["color_analysis_bgr"], run_external_label_ocr=False)
                    cands = detect_matrix_candidate_regions(
                        prep["geometrically_corrected_bgr"],
                        prep["color_analysis_bgr"],
                        prep["thresholded"],
                        annotations=ann,
                    )
                    rect_crop = None
                    if cands:
                        b = cands[0]["bbox"]
                        rect_img = prep["geometrically_corrected_bgr"]
                        rect_crop = rect_img[
                            max(0, b["y"]) : min(rect_img.shape[0], b["y"] + b["h"]),
                            max(0, b["x"]) : min(rect_img.shape[1], b["x"] + b["w"]),
                        ]
                    orig_uri, rect_uri = _upload_matrix_images_safe(pdf_sha, pdf_page_idx, orig_bgr, rect_crop)
                    if ver is not None:
                        tj["original_page_uri"] = orig_uri
                        tj["rectified_matrix_uri"] = rect_uri
                        tj.setdefault("source_pdf_page_index", pdf_page_idx)
                        tj.setdefault("source_pdf_sha256", pdf_sha)
                        tj.setdefault("yellow_frame_detected", bool(ann.get("yellow_frame_inner_bbox")))
                        tj.setdefault("chromatic_regions_count", int(ann.get("total_chromatic_regions", 0)))
                        tj.setdefault("diagonal_markings_count", len(ann.get("diagonal_markings", [])))
                        tj.setdefault("image_quality", prep.get("quality_metrics", {}))
                        tj.setdefault("orientation_degrees", int(prep.get("orientation_degrees", 0) or 0))
                        ver.transform_json = tj
                    _link_exemplar_and_ref_page(
                        db,
                        pdf_page_idx=pdf_page_idx,
                        matrix=existing_matrix,
                        page_category=tj.get("page_category") or (
                            "NUMERICAL_MATRIX_PAGE" if "NUMERICAL" in existing_matrix.matrix_type.upper() else "CHARACTER_MATRIX_PAGE"
                        ),
                        printed_page=str(tj.get("printed_page")) if tj.get("printed_page") else None,
                        orig_uri=orig_uri,
                        rect_uri=rect_uri,
                        ann=ann,
                    )
                    db.commit()

                reused_items.append(
                    {
                        "pdf_page_index": pdf_page_idx,
                        "matrix_id": existing_matrix.id,
                        "matrix_type": existing_matrix.matrix_type,
                        "rows": existing_matrix.rows,
                        "columns": existing_matrix.columns,
                        "status": existing_matrix.status,
                    }
                )
                continue

            # Render page and run authoritative CV pipeline
            orig_bgr = _render_page_bgr(doc, pdf_page_idx, dpi=dpi)
            h_img, w_img = orig_bgr.shape[:2]
            prep = run_preprocessing_pipeline(
                orig_bgr, parent_uri=f"offline-reference://{pdf_sha}/page-{pdf_page_idx}"
            )
            rect_bgr = prep["geometrically_corrected_bgr"]
            col_bgr = prep["color_analysis_bgr"]
            ann = detect_visual_annotations(col_bgr, run_external_label_ocr=False)
            cands = detect_matrix_candidate_regions(rect_bgr, col_bgr, prep["thresholded"], annotations=ann)

            recon = None
            best_cand = cands[0] if cands else None
            is_yf = bool(best_cand.get("is_yellow_framed")) if best_cand else False
            rstats = None
            if best_cand is not None:
                recon = reconstruct_matrix_from_region(
                    orig_bgr,
                    rect_bgr,
                    prep["thresholded"],
                    best_cand["bbox"],
                    prep["coordinate_mapper"],
                    region_quad=best_cand.get("quad"),
                    color_analysis_bgr=col_bgr,
                    is_yellow_framed=is_yf,
                    extract_crops=True,
                )
                if recon is not None:
                    rstats = getattr(recon, "reconstruction_stats", None) or getattr(recon, "diagnostics", None)

            cls = classify_page_from_evidence(
                rect_bgr,
                col_bgr,
                prep["thresholded"],
                annotations=ann,
                matrix_candidates=cands,
                reconstructed_stats=rstats,
                run_body_ocr=True,
            )
            page_cat = cls.page_category

            # Do NOT force non-matrix pages (symbol table, poem pages, or non-yellow-framed dot/columnar diagram p.66)
            # into Chakra matrix records!
            if (
                page_cat in NON_MATRIX_PAGE_CATEGORIES
                or (page_cat == "COLUMNAR_ARRANGEMENT_PAGE" and not is_yf)
                or recon is None
            ):
                printed_p = _extract_printed_page_number(rect_bgr)
                non_matrix_pages.append(
                    {
                        "pdf_page_index": pdf_page_idx,
                        "printed_page_number": printed_p,
                        "page_category": page_cat,
                        "reason": (
                            "Non-matrix reference page (not forced into grid)"
                            if page_cat in NON_MATRIX_PAGE_CATEGORIES or (page_cat == "COLUMNAR_ARRANGEMENT_PAGE" and not is_yf)
                            else "No reconstructible grid detected"
                        ),
                        "detected_dim": f"{recon.rows}x{recon.columns}" if recon else None,
                    }
                )
                continue

            printed_p = _extract_printed_page_number(rect_bgr)
            b = best_cand["bbox"]
            rect_matrix_crop = rect_bgr[
                max(0, b["y"]) : min(rect_bgr.shape[0], b["y"] + b["h"]),
                max(0, b["x"]) : min(rect_bgr.shape[1], b["x"] + b["w"]),
            ]
            orig_uri, rect_uri = _upload_matrix_images_safe(pdf_sha, pdf_page_idx, orig_bgr, rect_matrix_crop)

            if page_row is None:
                page_row = Page(
                    id=str(uuid.uuid4()),
                    artifact_id=artifact.id,
                    page_number=pdf_page_idx,
                    original_uri=orig_uri or f"offline-reference://{pdf_sha}/page-{pdf_page_idx}",
                    processed_uri=rect_uri,
                    width=w_img,
                    height=h_img,
                    render_dpi=dpi,
                    page_category=page_cat,
                    category_confidence=round(float(cls.confidence or 0.0), 4),
                    quality_json=prep.get("quality_metrics", {}),
                    status="DIGITIZED",
                )
                db.add(page_row)
                db.flush()

            rows_n = int(recon.rows)
            cols_n = int(recon.columns)
            ocr_mode = cls.ocr_mode_recommendation or "mixed"
            m_type = _matrix_type_code(page_cat, pdf_page_idx)

            matrix = Matrix(
                id=str(uuid.uuid4()),
                page_id=page_row.id,
                matrix_type=m_type,
                rows=rows_n,
                columns=cols_n,
                active_version=1,
                status="PENDING_REVIEW",
                validation_status="PENDING_REVIEW",
                source_quad_json=best_cand.get("quad"),
            )
            db.add(matrix)
            db.flush()

            # Summarize detected annotations cleanly (without bloating JSONB with huge pixel lists)
            color_counts: dict[str, int] = {}
            for hc in ann.get("highlighted_cells", []) or []:
                cname = str(hc.get("color_name") or hc.get("approximate_color") or "other")
                color_counts[cname] = color_counts.get(cname, 0) + 1

            mv = MatrixVersion(
                id=str(uuid.uuid4()),
                matrix_id=matrix.id,
                version_number=1,
                transform_json={
                    "source_pdf_sha256": pdf_sha,
                    "source_pdf_page_index": pdf_page_idx,
                    "printed_page": printed_p,
                    "page_category": page_cat,
                    "layout_classification": cls.layout_classification,
                    "classification_confidence": round(float(cls.confidence or 0.0), 4),
                    "classification_evidence": cls.evidence,
                    "classification_unresolved_questions": cls.unresolved_questions,
                    "reconstruction_method": recon.reconstruction_method,
                    "reversibility_ok": bool(recon.reversibility_ok),
                    "ocr_mode": ocr_mode,
                    "original_page_uri": orig_uri,
                    "rectified_matrix_uri": rect_uri,
                    "yellow_frame_detected": is_yf,
                    "yellow_pixel_ratio": round(float(ann.get("yellow_pixel_ratio", 0.0)), 4),
                    "chromatic_regions_count": int(ann.get("total_chromatic_regions", 0)),
                    "highlighted_cells_count": len(ann.get("highlighted_cells", []) or []),
                    "color_distribution": color_counts,
                    "diagonal_markings_count": len(ann.get("diagonal_markings", []) or []),
                    "external_labels_count": len(ann.get("numbered_traversal_indicators", []) or []),
                    "orientation_degrees": int(prep.get("orientation_degrees", 0) or 0),
                    "image_quality": prep.get("quality_metrics", {}),
                },
                recognition_model_version="libtesseract-capi-5",
                created_by="collection_digitizer_v1",
                created_at=datetime.now(timezone.utc),
            )
            db.add(mv)
            db.flush()

            # Parallel real Tesseract 5 cell-by-cell recognition
            def _ocr_cell(cell_info):
                raw_png = cell_info.enhanced_crop_png or cell_info.original_crop_png
                crop_bgr = None
                if raw_png:
                    crop_bgr = cv2.imdecode(np.frombuffer(raw_png, dtype=np.uint8), cv2.IMREAD_COLOR)
                if crop_bgr is None or crop_bgr.size == 0:
                    cb = cell_info.bbox_rectified
                    x, y, w, h = max(0, int(cb["x"])), max(0, int(cb["y"])), max(1, int(cb["w"])), max(1, int(cb["h"]))
                    crop_bgr = rect_bgr[y : y + h, x : x + w]
                return fast_ocr.recognize_cell_bgr(crop_bgr, mode=ocr_mode)

            with ThreadPoolExecutor(max_workers=max(1, min(8, ocr_workers))) as pool:
                ocr_results = list(pool.map(_ocr_cell, recon.cells))

            populated = 0
            unresolved = 0
            cell_rows: list[MatrixCell] = []
            obs_rows: list[CellObservation] = []
            val_cells_payload: list[dict[str, Any]] = []

            for cell_info, o_res in zip(recon.cells, ocr_results, strict=True):
                r1 = int(cell_info.row_number)
                c1 = int(cell_info.column_number)
                raw_txt = o_res.get("raw_text")
                conf = float(o_res.get("confidence") or 0.0)
                cands_json = o_res.get("candidates") or []
                if raw_txt:
                    populated += 1
                else:
                    unresolved += 1

                cid = str(uuid.uuid4())
                cell_rows.append(
                    MatrixCell(
                        id=cid,
                        matrix_version_id=mv.id,
                        row_number=r1,
                        column_number=c1,
                        row_index=r1 - 1,
                        column_index=c1 - 1,
                        bbox_json=cell_info.bbox_rectified,
                        original_coords_json=getattr(cell_info, "original_coords", None),
                        rectified_coords_json=getattr(cell_info, "rectified_coords", None),
                        raw_ocr=raw_txt,
                        accepted_value=None,  # Strictly NEVER auto-approve raw OCR!
                        confidence=round(conf, 4),
                        segmentation_confidence=round(float(getattr(cell_info, "segmentation_confidence", 0.85) or 0.85), 4),
                        review_status="UNREVIEWED",
                    )
                )
                val_cells_payload.append(
                    {
                        "row_number": r1,
                        "column_number": c1,
                        "bbox_json": cell_info.bbox_rectified,
                    }
                )
                if raw_txt or cands_json:
                    obs_rows.append(
                        CellObservation(
                            id=str(uuid.uuid4()),
                            matrix_cell_id=cid,
                            model_name=str(o_res.get("engine") or "libtesseract-capi-5"),
                            model_version="tesseract-5.5",
                            preprocessing_recipe=f"collection_digitizer:{ocr_mode}",
                            candidate_json=cands_json,
                            raw_text=raw_txt,
                            confidence=round(conf, 4),
                            review_status="UNREVIEWED",
                        )
                    )

            db.bulk_save_objects(cell_rows)
            if obs_rows:
                db.bulk_save_objects(obs_rows)

            val_rep = validate_matrix_structure(
                rows=rows_n,
                columns=cols_n,
                cells=val_cells_payload,
                reversibility_ok=bool(recon.reversibility_ok),
            )
            matrix.validation_json = val_rep.to_dict()
            matrix.validation_status = val_rep.status

            _link_exemplar_and_ref_page(
                db,
                pdf_page_idx=pdf_page_idx,
                matrix=matrix,
                page_category=page_cat,
                printed_page=printed_p,
                orig_uri=orig_uri,
                rect_uri=rect_uri,
                ann=ann,
            )
            db.commit()

            digitized_items.append(
                {
                    "pdf_page_index": pdf_page_idx,
                    "printed_page_number": printed_p,
                    "matrix_id": matrix.id,
                    "matrix_type": m_type,
                    "page_category": page_cat,
                    "rows": rows_n,
                    "columns": cols_n,
                    "total_cells": len(cell_rows),
                    "populated_ocr_cells": populated,
                    "unresolved_cells": unresolved,
                    "ocr_mode": ocr_mode,
                    "reconstruction_method": recon.reconstruction_method,
                }
            )
            logger.info(
                "collection_page_digitized",
                pdf_page=pdf_page_idx,
                matrix_type=m_type,
                dim=f"{rows_n}x{cols_n}",
                populated=populated,
                total=len(cell_rows),
            )
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            logger.exception("collection_page_digitization_failed", pdf_page=pdf_page_idx, error=str(exc))
            failed_pages.append({"pdf_page_index": pdf_page_idx, "error": str(exc)})

    ensure_verified_chakra1_numerical_version(db)
    return {
        "source_pdf_sha256": pdf_sha,
        "total_pdf_pages": total_pages,
        "digitized_new_count": len(digitized_items),
        "reused_existing_count": len(reused_items),
        "non_matrix_pages_count": len(non_matrix_pages),
        "failed_pages_count": len(failed_pages),
        "digitized_matrices": digitized_items,
        "reused_matrices": reused_items,
        "non_matrix_pages": non_matrix_pages,
        "failed_pages": failed_pages,
        "elapsed_seconds": round(time.perf_counter() - t0, 2),
    }
