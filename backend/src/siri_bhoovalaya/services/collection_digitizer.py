"""Complete 69-Page Reference PDF Collection Digitizer.

Idempotently discovers, classifies, reconstructs, and digitizes ALL matrix occurrences
in the supplied 69-page Siri Bhoovalaya PDF (`sorted_by_page_number.pdf` /
`WhatsApp Image 2026-12-13 at 19.49.pdf`) into native PostgreSQL tables
(`pages`, `matrices`, `matrix_versions`, `matrix_cells`, `cell_observations`),
uploads original & rectified matrix images to MinIO (`sb-derived`), and links
existing `MatrixExemplar` records without duplicating entities.

Digitization pipeline architecture (v2):
- 4-sided yellow-framed matrices (Numerical Chakras, Character Chakras, Coloured Bandha Diagrams):
  Uses `dewarp_4sided_yellow_chakra` for automatic cardinal header-bar orientation repair,
  Coons-patch cubic curved-boundary dewarping, global morphological printed grid-line removal,
  chromatic/diagonal stroke suppression (for Bandha diagrams), ink-valley separator snapping,
  and 3-pass smooth-grayscale + recentered `libtesseract` C-API OCR.
- 2/3-sided yellow-framed Coordinate (`ಮ್ಯಾಟ್ರಿಕ್ಸ್`) and Reordered (`ಕ್ರಮಪಲ್ಲಟಣೆ`) tables:
  Uses `deskew_partial_yellow_table` (recovering tilted pages like p.57), hybrid glyph+line
  reconstruction preserving exact printed sub-row counts, global grid-line removal, and
  3-pass `libtesseract` OCR.

Strict scientific invariants:
- NEVER alters or overwrites the immutable Reference Chakra (Adhyaya 1 Puta 1 p.2 v2).
- NEVER forces non-grid diagrams (p.1 symbol table, p.66 dot/columnar diagram, p.67–69 poems)
  into a 27×27 matrix.
- Preserves actual detected dimensions (R×C) for every matrix.
- NEVER silently auto-approves raw OCR (`accepted_value=None`, `review_status='UNREVIEWED'`).
- Re-digitization increments `MatrixVersion` on the existing canonical `Matrix` row (preserving
  earlier versions for full audit trail without duplicating `Matrix` rows).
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
from siri_bhoovalaya.services.yellow_frame_dewarper import (
    classify_4sided_dewarped_chakra,
    deskew_partial_yellow_table,
    dewarp_4sided_yellow_chakra,
    remove_global_grid_lines_and_normalize,
)
from siri_bhoovalaya.storage.minio_adapter import get_storage

logger = get_logger(__name__)

_PRINTED_PAGE_RE = re.compile(r"[-–—\s]*(\d{2,3})[-–—\s]*")

NON_MATRIX_PAGE_CATEGORIES = frozenset(
    {
        "SYMBOL_TABLE_PAGE",
        "POEM_PAGE",
        "PROSE_EXPLANATION_PAGE",
        "EXPLANATORY_TEXT_PAGE",
        "UNCERTAIN_DEFERRED",
    }
)


def _extract_printed_page_number(rect_bgr: np.ndarray) -> str | None:
    """Attempt to read a printed page number (e.g. '-39-'..'-108-') from page margins (top, bottom, left, right)."""
    h, w = rect_bgr.shape[:2]
    bands: list[tuple[np.ndarray, int]] = [
        (rect_bgr[0 : int(h * 0.09), int(w * 0.25) : int(w * 0.75)], 0),
        (rect_bgr[int(h * 0.91) : h, int(w * 0.25) : int(w * 0.75)], 0),
        # Landscape book pages frequently print '-54-' vertically on the left or right margin!
        (rect_bgr[int(h * 0.30) : int(h * 0.70), 0 : int(w * 0.14)], 270),
        (rect_bgr[int(h * 0.30) : int(h * 0.70), int(w * 0.86) : w], 90),
    ]
    for band, rot in bands:
        if band.size == 0:
            continue
        try:
            work = band
            if rot == 90:
                work = cv2.rotate(band, cv2.ROTATE_90_CLOCKWISE)
            elif rot == 270:
                work = cv2.rotate(band, cv2.ROTATE_90_COUNTERCLOCKWISE)
            gray = cv2.cvtColor(work, cv2.COLOR_BGR2GRAY)
            up = cv2.resize(gray, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)
            txt = pytesseract.image_to_string(
                Image.fromarray(up),
                lang="eng",
                config="--psm 6 -c tessedit_char_whitelist=0123456789- ",
                timeout=3,
            ).strip()
            for m in _PRINTED_PAGE_RE.finditer(txt):
                val = int(m.group(1))
                if 20 <= val <= 500:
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
        orig_bytes = _encode_png(orig_bgr, max_dim=1500)
        orig_uri = None
        if orig_bytes:
            orig_uri = storage.put_bytes(
                derived_bucket, orig_key, orig_bytes, content_type="image/png"
            ).uri
        rect_uri = None
        if rect_matrix_bgr is not None and rect_matrix_bgr.size > 0:
            rect_key = f"collection/{pdf_sha[:12]}/p{pdf_page_idx:02d}_rectified.png"
            rect_bytes = _encode_png(rect_matrix_bgr, max_dim=1600)
            if rect_bytes:
                rect_uri = storage.put_bytes(
                    derived_bucket, rect_key, rect_bytes, content_type="image/png"
                ).uri
        return orig_uri, rect_uri
    except Exception as exc:  # noqa: BLE001
        logger.warning("collection_image_upload_failed", page=pdf_page_idx, error=str(exc))
        return None, None


def _ensure_project_and_artifact(
    db: Session, resolved_path: str, pdf_bytes: bytes, page_count: int
) -> tuple[Project, Artifact, str]:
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
) -> None:
    """Link existing Stage 4 MatrixExemplar & ReferenceDocumentPage to the canonical Matrix row."""
    ex = db.query(MatrixExemplar).filter(MatrixExemplar.pdf_page_index == pdf_page_idx).first()
    if ex is not None:
        ex.linked_matrix_id = matrix.id
        ex.detected_rows = matrix.rows
        ex.detected_cols = matrix.columns
        if printed_page:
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
        if printed_page:
            ref_page.printed_page_number = printed_page
            ref_page.printed_page_number_status = "OCR_EXTRACTED"
        if orig_uri:
            ref_page.original_image_uri = orig_uri
        if rect_uri:
            ref_page.processed_image_uri = rect_uri


def _slice_expanded_gray(clean_gray: np.ndarray, x0: int, y0: int, x1: int, y1: int, margin: int = 8) -> np.ndarray:
    h, w = clean_gray.shape[:2]
    return clean_gray[max(0, y0 - margin) : min(h, y1 + margin), max(0, x0 - margin) : min(w, x1 + margin)]


def digitize_all_reference_pdf_matrices(
    db: Session,
    *,
    pdf_path: str | None = None,
    page_indices: list[int] | None = None,
    dpi: int = 220,
    ocr_workers: int = 6,
    force_redigitize_unverified: bool = False,
) -> dict[str, Any]:
    """Idempotently digitize EVERY matrix occurrence across all 69 pages of the reference PDF.

    - Preserves immutable Reference Chakra (p.2 v2) untouched.
    - When `force_redigitize_unverified=True`, creates a new version (`active_version + 1`) on
      each existing unverified canonical `Matrix` row (preserving v1 for audit trail!) with
      curved Coons-patch dewarping, global printed grid-line removal, and 3-pass OCR.
    - Preserves non-grid pages (p.1 symbol table, p.66 columnar diagram, p.67–69 poems) strictly
      as non-matrix pages without forcing them into 27×27 matrices.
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

            # Reuse existing matrix if immutable VERIFIED (NEVER touch Reference Chakra 1 p.2 v2!)
            # or if force_redigitize_unverified is False.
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
                if not tj.get("rectified_matrix_uri") or not tj.get("original_page_uri"):
                    orig_bgr = _render_page_bgr(doc, pdf_page_idx, dpi=dpi)
                    prep = run_preprocessing_pipeline(
                        orig_bgr, parent_uri=f"offline-reference://{pdf_sha}/page-{pdf_page_idx}"
                    )
                    dew = dewarp_4sided_yellow_chakra(prep["geometrically_corrected_bgr"])
                    rect_crop = dew.dewarped_bgr if dew is not None else None
                    orig_uri, rect_uri = _upload_matrix_images_safe(pdf_sha, pdf_page_idx, orig_bgr, rect_crop)
                    if ver is not None:
                        tj["original_page_uri"] = orig_uri
                        tj["rectified_matrix_uri"] = rect_uri
                        tj.setdefault("source_pdf_page_index", pdf_page_idx)
                        tj.setdefault("source_pdf_sha256", pdf_sha)
                        ver.transform_json = tj
                    _link_exemplar_and_ref_page(
                        db,
                        pdf_page_idx=pdf_page_idx,
                        matrix=existing_matrix,
                        page_category=tj.get("page_category")
                        or (
                            "NUMERICAL_MATRIX_PAGE"
                            if "NUMERICAL" in existing_matrix.matrix_type.upper()
                            else "CHARACTER_MATRIX_PAGE"
                        ),
                        printed_page=str(tj.get("printed_page")) if tj.get("printed_page") else None,
                        orig_uri=orig_uri,
                        rect_uri=rect_uri,
                    )
                    db.commit()

                reused_items.append(
                    {
                        "pdf_page_index": pdf_page_idx,
                        "matrix_id": existing_matrix.id,
                        "matrix_type": existing_matrix.matrix_type,
                        "rows": existing_matrix.rows,
                        "columns": existing_matrix.columns,
                        "active_version": existing_matrix.active_version,
                        "status": existing_matrix.status,
                    }
                )
                continue

            # Render page at crisp DPI and run base preprocessing
            orig_bgr = _render_page_bgr(doc, pdf_page_idx, dpi=dpi)
            h_img, w_img = orig_bgr.shape[:2]
            prep = run_preprocessing_pipeline(
                orig_bgr, parent_uri=f"offline-reference://{pdf_sha}/page-{pdf_page_idx}"
            )
            rect_bgr = prep["geometrically_corrected_bgr"]

            # ------------------------------------------------------------------
            # PATH A: 4-Sided Yellow-Framed Matrix (27x27 Numerical / Character / Bandha)
            # ------------------------------------------------------------------
            dew = dewarp_4sided_yellow_chakra(rect_bgr, out_w=2160, out_h=1350)

            cell_payloads: list[dict[str, Any]] = []
            ocr_tasks: list[tuple[np.ndarray, np.ndarray | None]] = []
            transform_meta: dict[str, Any] = {}
            rows_n = 0
            cols_n = 0
            page_cat = ""
            ocr_mode = "mixed"
            printed_p: str | None = None
            source_quad_json: Any = None
            orig_for_upload = orig_bgr
            rect_matrix_for_upload: np.ndarray | None = None
            reversibility_ok = bool(prep.get("reversibility_ok", True))

            if dew is not None:
                ann = detect_visual_annotations(dew.oriented_bgr, run_external_label_ocr=False)
                page_cat, layout_cls, ocr_mode, cls_conf, cls_ev = classify_4sided_dewarped_chakra(
                    dew,
                    chromatic_count=int(ann.get("total_chromatic_regions", 0)),
                    diagonal_count=len(ann.get("diagonal_markings", []) or []),
                    ocr_session=fast_ocr,
                )
                rows_n = dew.rows
                cols_n = dew.columns
                printed_p = _extract_printed_page_number(dew.oriented_bgr)
                orig_for_upload = dew.oriented_bgr
                rect_matrix_for_upload = dew.dewarped_bgr
                source_quad_json = dew.source_quad_oriented

                # Bandha diagrams have coloured cell fills + 45° diagonal lines -> use chroma/diagonal-suppressed gray
                clean_src = (
                    dew.clean_gray_chroma_suppressed
                    if page_cat == "BANDHA_DIAGRAM_PAGE"
                    else dew.clean_gray
                )
                oh, ow = dew.oriented_bgr.shape[:2]
                dh, dw = clean_src.shape[:2]

                for r_idx in range(rows_n):
                    y0, y1 = int(dew.row_separators[r_idx]), int(dew.row_separators[r_idx + 1])
                    for c_idx in range(cols_n):
                        x0, x1 = int(dew.col_separators[c_idx]), int(dew.col_separators[c_idx + 1])
                        crop = clean_src[y0:y1, x0:x1]
                        exp_crop = _slice_expanded_gray(clean_src, x0, y0, x1, y1, margin=7)
                        ocr_tasks.append((crop, exp_crop))

                        # Exact curved-remap provenance back to oriented_bgr pixel coordinates
                        ry0, ry1 = min(dh - 1, max(0, y0)), min(dh - 1, max(0, y1 - 1))
                        rx0, rx1 = min(dw - 1, max(0, x0)), min(dw - 1, max(0, x1 - 1))
                        ox_pts = [
                            float(dew.map_x_to_oriented[ry0, rx0]),
                            float(dew.map_x_to_oriented[ry0, rx1]),
                            float(dew.map_x_to_oriented[ry1, rx1]),
                            float(dew.map_x_to_oriented[ry1, rx0]),
                        ]
                        oy_pts = [
                            float(dew.map_y_to_oriented[ry0, rx0]),
                            float(dew.map_y_to_oriented[ry0, rx1]),
                            float(dew.map_y_to_oriented[ry1, rx1]),
                            float(dew.map_y_to_oriented[ry1, rx0]),
                        ]
                        ox0, ox1 = max(0.0, min(ox_pts)), min(float(ow), max(ox_pts))
                        oy0, oy1 = max(0.0, min(oy_pts)), min(float(oh), max(oy_pts))

                        cell_payloads.append(
                            {
                                "row_number": r_idx + 1,
                                "column_number": c_idx + 1,
                                "bbox_rectified": {"x": x0, "y": y0, "w": max(1, x1 - x0), "h": max(1, y1 - y0)},
                                "bbox_original": {
                                    "x": round(ox0, 2),
                                    "y": round(oy0, 2),
                                    "w": round(max(1.0, ox1 - ox0), 2),
                                    "h": round(max(1.0, oy1 - oy0), 2),
                                },
                                "segmentation_confidence": 0.96,
                            }
                        )

                color_counts: dict[str, int] = {}
                for hc in ann.get("highlighted_cells", []) or []:
                    cname = str(hc.get("color_name") or hc.get("approximate_color") or "other")
                    color_counts[cname] = color_counts.get(cname, 0) + 1

                transform_meta = {
                    "source_pdf_sha256": pdf_sha,
                    "source_pdf_page_index": pdf_page_idx,
                    "printed_page": printed_p,
                    "puta_number_from_header": dew.puta_number_from_header,
                    "header_bar_text": dew.header_bar_text,
                    "page_category": page_cat,
                    "layout_classification": layout_cls,
                    "classification_confidence": round(float(cls_conf), 4),
                    "classification_evidence": cls_ev,
                    "classification_unresolved_questions": [],
                    "reconstruction_method": "coons_curved_yellow_frame_dewarper_v2",
                    "reversibility_ok": True,
                    "ocr_mode": ocr_mode,
                    "yellow_frame_detected": True,
                    "yellow_frame_4sided": True,
                    "yellow_pixel_ratio": round(float(ann.get("yellow_pixel_ratio", 0.0)), 4),
                    "chromatic_regions_count": int(ann.get("total_chromatic_regions", 0)),
                    "highlighted_cells_count": len(ann.get("highlighted_cells", []) or []),
                    "color_distribution": color_counts,
                    "diagonal_markings_count": len(ann.get("diagonal_markings", []) or []),
                    "external_labels_count": len(ann.get("numbered_traversal_indicators", []) or []),
                    "orientation_degrees": (
                        int(prep.get("cardinal_rotation_cw", 0) or 0) + int(dew.extra_rotation_cw)
                    )
                    % 360,
                    "curved_edge_max_dev_px": dew.curved_edge_max_dev_px,
                    "grid_line_coverage": dew.grid_line_coverage,
                    "close_kernel_used": dew.close_kernel_used,
                    "image_quality": prep.get("quality_metrics", {}),
                }

            # ------------------------------------------------------------------
            # PATH B: 2/3-Sided Coordinate/Reordered Tables (incl. tilted p.57) & Non-Matrix Pages
            # ------------------------------------------------------------------
            else:
                deskew_bgr, applied_angle, hdr_txt, puta_num = deskew_partial_yellow_table(rect_bgr)
                work_bgr = deskew_bgr
                if work_bgr is not rect_bgr or abs(applied_angle) >= 0.35:
                    work_gray = cv2.cvtColor(work_bgr, cv2.COLOR_BGR2GRAY)
                    work_thresh = cv2.adaptiveThreshold(
                        work_gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 25, 9
                    )
                else:
                    work_thresh = prep["thresholded"]

                ann = detect_visual_annotations(work_bgr, run_external_label_ocr=False)
                cands = detect_matrix_candidate_regions(work_bgr, work_bgr, work_thresh, annotations=ann)

                recon = None
                best_cand = cands[0] if cands else None
                is_yf = bool(best_cand.get("is_yellow_framed")) if best_cand else False
                rstats = None
                if best_cand is not None:
                    recon = reconstruct_matrix_from_region(
                        orig_bgr,
                        work_bgr,
                        work_thresh,
                        best_cand["bbox"],
                        prep["coordinate_mapper"],
                        region_quad=best_cand.get("quad"),
                        color_analysis_bgr=work_bgr,
                        is_yellow_framed=is_yf,
                        extract_crops=False,
                    )
                    # On high-DPI (>=190) renders of borderless coordinate/reordered tables,
                    # wide 'r,c' coordinate pairs can occasionally split across the comma into >30 cols.
                    # If a yellow-framed partial table produces an over-split (>30 cols or >40 rows) or
                    # under-split (<25 cols) grid, re-run geometry at 160-DPI equivalent scale and prefer
                    # whichever layout has cleaner column count (~27) & pitch regularity!
                    if (
                        is_yf
                        and dpi > 175
                        and (
                            recon is None
                            or recon.columns > 29
                            or recon.columns < 25
                            or recon.rows > 40
                        )
                    ):
                        orig_lo = _render_page_bgr(doc, pdf_page_idx, dpi=155)
                        prep_lo = run_preprocessing_pipeline(
                            orig_lo, parent_uri=f"offline-reference://{pdf_sha}/page-{pdf_page_idx}"
                        )
                        deskew_lo, ang_lo, hdr_lo, puta_lo = deskew_partial_yellow_table(
                            prep_lo["geometrically_corrected_bgr"]
                        )
                        work_lo = deskew_lo
                        if work_lo is not prep_lo["geometrically_corrected_bgr"] or abs(ang_lo) >= 0.35:
                            g_lo = cv2.cvtColor(work_lo, cv2.COLOR_BGR2GRAY)
                            th_lo = cv2.adaptiveThreshold(
                                g_lo, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 25, 9
                            )
                        else:
                            th_lo = prep_lo["thresholded"]
                        ann_lo = detect_visual_annotations(work_lo, run_external_label_ocr=False)
                        cands_lo = detect_matrix_candidate_regions(work_lo, work_lo, th_lo, annotations=ann_lo)
                        if cands_lo:
                            bc_lo = cands_lo[0]
                            recon_lo = reconstruct_matrix_from_region(
                                orig_lo,
                                work_lo,
                                th_lo,
                                bc_lo["bbox"],
                                prep_lo["coordinate_mapper"],
                                region_quad=bc_lo.get("quad"),
                                color_analysis_bgr=work_lo,
                                is_yellow_framed=bool(bc_lo.get("is_yellow_framed")),
                                extract_crops=False,
                            )
                            if recon_lo is not None:
                                def _grid_quality(r_obj) -> tuple[int, int, int]:
                                    in_band = 1 if (25 <= r_obj.columns <= 29 and r_obj.rows <= 40) else 0
                                    col_dist = -abs(r_obj.columns - 27)
                                    row_ok = 1 if (14 <= r_obj.rows <= 38) else 0
                                    return (in_band, row_ok, col_dist)

                                if recon is None or _grid_quality(recon_lo) > _grid_quality(recon):
                                    recon = recon_lo
                                    work_bgr = work_lo
                                    work_thresh = th_lo
                                    ann = ann_lo
                                    cands = cands_lo
                                    best_cand = bc_lo
                                    if hdr_lo and not hdr_txt:
                                        hdr_txt = hdr_lo
                                    if puta_lo and not puta_num:
                                        puta_num = puta_lo
                    if recon is not None:
                        rstats = getattr(recon, "spacing_stats", None) or getattr(recon, "reconstruction_stats", None)

                cls = classify_page_from_evidence(
                    work_bgr,
                    work_bgr,
                    work_thresh,
                    annotations=ann,
                    matrix_candidates=cands,
                    reconstructed_stats=rstats,
                    header_text=hdr_txt,
                    run_body_ocr=True,
                )
                page_cat = cls.page_category

                # Guard: a 2/3-sided partial yellow table with != 27 rows is NEVER a 27x27 Numerical Chakra!
                if (
                    page_cat == "NUMERICAL_MATRIX_PAGE"
                    and recon is not None
                    and recon.rows != 27
                ):
                    page_cat = "COORDINATE_MATRIX_PAGE"
                    cls.layout_classification = "COORDINATE_LETTER_GRID"
                    cls.ocr_mode_recommendation = "coord_and_kannada"

                if (
                    page_cat in NON_MATRIX_PAGE_CATEGORIES
                    or (page_cat == "COLUMNAR_ARRANGEMENT_PAGE" and not is_yf)
                    or recon is None
                ):
                    printed_p = _extract_printed_page_number(work_bgr)
                    non_matrix_pages.append(
                        {
                            "pdf_page_index": pdf_page_idx,
                            "printed_page_number": printed_p,
                            "page_category": page_cat,
                            "reason": (
                                "Non-matrix reference page (not forced into grid)"
                                if page_cat in NON_MATRIX_PAGE_CATEGORIES
                                or (page_cat == "COLUMNAR_ARRANGEMENT_PAGE" and not is_yf)
                                else "No reconstructible grid detected"
                            ),
                            "detected_dim": f"{recon.rows}x{recon.columns}" if recon else None,
                        }
                    )
                    continue

                rows_n = int(recon.rows)
                cols_n = int(recon.columns)
                ocr_mode = cls.ocr_mode_recommendation or "coord_and_kannada"
                printed_p = _extract_printed_page_number(work_bgr)
                orig_for_upload = work_bgr
                rect_matrix_for_upload = recon.rectified_bgr
                source_quad_json = best_cand.get("quad") if best_cand else None
                reversibility_ok = bool(recon.reversibility_ok)

                # Globally remove printed grid lines & normalize illumination BEFORE slicing every cell!
                clean_table_gray, h_pos, v_pos, line_cov = remove_global_grid_lines_and_normalize(
                    recon.rectified_bgr, suppress_chromatic_diagonals=False
                )
                th_t, tw_t = clean_table_gray.shape[:2]

                for cell_info in recon.cells:
                    cb = cell_info.bbox_rectified
                    x0 = max(0, min(tw_t - 1, int(cb["x"])))
                    y0 = max(0, min(th_t - 1, int(cb["y"])))
                    x1 = max(x0 + 1, min(tw_t, x0 + max(1, int(cb["w"]))))
                    y1 = max(y0 + 1, min(th_t, y0 + max(1, int(cb["h"]))))
                    crop = clean_table_gray[y0:y1, x0:x1]
                    exp_crop = _slice_expanded_gray(clean_table_gray, x0, y0, x1, y1, margin=5)
                    ocr_tasks.append((crop, exp_crop))
                    cell_payloads.append(
                        {
                            "row_number": int(cell_info.row_number),
                            "column_number": int(cell_info.column_number),
                            "bbox_rectified": cb,
                            "bbox_original": getattr(cell_info, "bbox_original", None),
                            "segmentation_confidence": float(
                                getattr(cell_info, "segmentation_confidence", 0.85) or 0.85
                            ),
                        }
                    )

                color_counts = {}
                for hc in ann.get("highlighted_cells", []) or []:
                    cname = str(hc.get("color_name") or hc.get("approximate_color") or "other")
                    color_counts[cname] = color_counts.get(cname, 0) + 1

                transform_meta = {
                    "source_pdf_sha256": pdf_sha,
                    "source_pdf_page_index": pdf_page_idx,
                    "printed_page": printed_p,
                    "puta_number_from_header": puta_num,
                    "header_bar_text": hdr_txt,
                    "page_category": page_cat,
                    "layout_classification": cls.layout_classification,
                    "classification_confidence": round(float(cls.confidence or 0.0), 4),
                    "classification_evidence": cls.evidence,
                    "classification_unresolved_questions": cls.unresolved_questions,
                    "reconstruction_method": f"{recon.reconstruction_method}+global_line_removal_v2",
                    "reversibility_ok": reversibility_ok,
                    "ocr_mode": ocr_mode,
                    "yellow_frame_detected": is_yf,
                    "yellow_frame_4sided": False,
                    "deskew_angle_applied": applied_angle,
                    "grid_line_coverage": line_cov,
                    "printed_h_lines_removed": len(h_pos),
                    "printed_v_lines_removed": len(v_pos),
                    "yellow_pixel_ratio": round(float(ann.get("yellow_pixel_ratio", 0.0)), 4),
                    "chromatic_regions_count": int(ann.get("total_chromatic_regions", 0)),
                    "highlighted_cells_count": len(ann.get("highlighted_cells", []) or []),
                    "color_distribution": color_counts,
                    "diagonal_markings_count": len(ann.get("diagonal_markings", []) or []),
                    "external_labels_count": len(ann.get("numbered_traversal_indicators", []) or []),
                    "orientation_degrees": int(prep.get("cardinal_rotation_cw", 0) or 0),
                    "image_quality": prep.get("quality_metrics", {}),
                }

            # Upload crisp original & rectified PNGs to MinIO
            orig_uri, rect_uri = _upload_matrix_images_safe(
                pdf_sha, pdf_page_idx, orig_for_upload, rect_matrix_for_upload
            )
            transform_meta["original_page_uri"] = orig_uri
            transform_meta["rectified_matrix_uri"] = rect_uri

            # Upsert Page row cleanly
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
                    category_confidence=round(float(transform_meta.get("classification_confidence", 0.85)), 4),
                    quality_json=prep.get("quality_metrics", {}),
                    status="DIGITIZED",
                )
                db.add(page_row)
                db.flush()
            else:
                page_row.page_category = page_cat
                page_row.processed_uri = rect_uri or page_row.processed_uri
                page_row.render_dpi = dpi
                page_row.category_confidence = round(
                    float(transform_meta.get("classification_confidence", 0.85)), 4
                )

            m_type = _matrix_type_code(page_cat, pdf_page_idx)

            # Reuse canonical Matrix row on re-digitization (incrementing version_number to preserve v1 audit trail!)
            if existing_matrix is not None:
                matrix = existing_matrix
                new_ver_num = int(matrix.active_version or 1) + 1
                # Preserve legacy CAKRA_CHARACTER_P3 canonical type name when category still matches
                if not (
                    matrix.matrix_type == "CAKRA_CHARACTER_P3"
                    and m_type == "CHAKRA_CHARACTER_P3"
                ):
                    matrix.matrix_type = m_type
                matrix.rows = rows_n
                matrix.columns = cols_n
                matrix.active_version = new_ver_num
                matrix.source_quad_json = source_quad_json
            else:
                new_ver_num = 1
                matrix = Matrix(
                    id=str(uuid.uuid4()),
                    page_id=page_row.id,
                    matrix_type=m_type,
                    rows=rows_n,
                    columns=cols_n,
                    active_version=1,
                    status="PENDING_REVIEW",
                    validation_status="PENDING_REVIEW",
                    source_quad_json=source_quad_json,
                )
                db.add(matrix)
                db.flush()

            mv = MatrixVersion(
                id=str(uuid.uuid4()),
                matrix_id=matrix.id,
                version_number=new_ver_num,
                transform_json=transform_meta,
                recognition_model_version="libtesseract-capi-5-v2-clean3pass",
                created_by="collection_digitizer_v2",
                created_at=datetime.now(timezone.utc),
            )
            db.add(mv)
            db.flush()

            # Parallel real 3-pass Tesseract 5 C-API cell recognition on globally line-removed clean gray
            def _ocr_clean_task(pair: tuple[np.ndarray, np.ndarray | None]) -> dict[str, Any]:
                crop_g, exp_g = pair
                return fast_ocr.recognize_clean_cell_gray(
                    crop_g, mode=ocr_mode, expanded_clean_gray=exp_g
                )

            with ThreadPoolExecutor(max_workers=max(1, min(8, ocr_workers))) as pool:
                ocr_results = list(pool.map(_ocr_clean_task, ocr_tasks))

            populated = 0
            unresolved = 0
            in_domain_1_64 = 0
            ood_numeric = 0
            cell_rows: list[MatrixCell] = []
            obs_rows: list[CellObservation] = []
            val_cells_payload: list[dict[str, Any]] = []

            for c_meta, o_res in zip(cell_payloads, ocr_results, strict=True):
                r1 = int(c_meta["row_number"])
                c1 = int(c_meta["column_number"])
                raw_txt = o_res.get("raw_text")
                conf = float(o_res.get("confidence") or 0.0)
                cands_json = o_res.get("candidates") or []
                if raw_txt:
                    populated += 1
                    if ocr_mode == "numeric":
                        s = str(raw_txt).strip()
                        if s.isdigit() and 1 <= int(s) <= 64:
                            in_domain_1_64 += 1
                        elif s.isdigit():
                            ood_numeric += 1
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
                        bbox_json=c_meta["bbox_rectified"],
                        original_coords_json=c_meta.get("bbox_original"),
                        rectified_coords_json=c_meta["bbox_rectified"],
                        raw_ocr=raw_txt,
                        accepted_value=None,  # Strictly NEVER auto-approve raw OCR!
                        confidence=round(conf, 4),
                        segmentation_confidence=round(float(c_meta.get("segmentation_confidence", 0.90)), 4),
                        review_status="UNREVIEWED",
                    )
                )
                val_cells_payload.append(
                    {
                        "row_number": r1,
                        "column_number": c1,
                        "bbox_json": c_meta["bbox_rectified"],
                    }
                )
                if raw_txt or cands_json:
                    obs_rows.append(
                        CellObservation(
                            id=str(uuid.uuid4()),
                            matrix_cell_id=cid,
                            model_name=str(o_res.get("engine") or "libtesseract-capi-5"),
                            model_version="tesseract-5.5-clean3pass",
                            preprocessing_recipe=f"collection_digitizer_v2:{ocr_mode}",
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
                reversibility_ok=reversibility_ok,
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
            )
            db.commit()

            digitized_items.append(
                {
                    "pdf_page_index": pdf_page_idx,
                    "printed_page_number": printed_p,
                    "puta_number": transform_meta.get("puta_number_from_header"),
                    "matrix_id": matrix.id,
                    "matrix_type": m_type,
                    "version_number": new_ver_num,
                    "page_category": page_cat,
                    "rows": rows_n,
                    "columns": cols_n,
                    "total_cells": len(cell_rows),
                    "populated_ocr_cells": populated,
                    "unresolved_cells": unresolved,
                    "in_domain_1_64": in_domain_1_64,
                    "ood_numeric": ood_numeric,
                    "ocr_mode": ocr_mode,
                    "reconstruction_method": transform_meta.get("reconstruction_method"),
                }
            )
            logger.info(
                "collection_page_digitized_v2",
                pdf_page=pdf_page_idx,
                matrix_type=m_type,
                ver=new_ver_num,
                dim=f"{rows_n}x{cols_n}",
                populated=populated,
                total=len(cell_rows),
                ood=ood_numeric,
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
