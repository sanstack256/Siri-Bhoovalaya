"""First-class 1–64 Symbol Reference Table digitization, crop extraction, multi-candidate OCR,
visual descriptor indexing, and immutable versioned human review workflow.

Uses the authoritative Stage 1 spatial perception pipeline (`image_pipeline`, `TesseractOCRAdapter`)
and CV `glyph_visual_comparison` on the actual supplied PDF page 1 (`64 ಸಂಖ್ಯೆಗಳಲ್ಲಿ ಅಕ್ಷರಗಳು`).

STRICT GOVERNANCE INVARIANTS:
- NEVER hardcodes or guesses Kannada characters for positions 1–64.
- Preserves unmodified original glyph crops, enhanced crops, and number+glyph pair crops in MinIO.
- Preserves exact reversible 3x3 coordinate mappings back to the original PDF page.
- OCR outputs are stored ONLY as multi-candidate proposals (`OCR_PROPOSED` / `UNRESOLVED`), NEVER `APPROVED`.
- Human edits/approvals create NEW immutable entry versions and mark prior versions `SUPERSEDED`.
"""

from datetime import datetime, timezone
import hashlib
import os
from typing import Any
import uuid

import cv2
import fitz  # PyMuPDF
import numpy as np
from sqlalchemy.orm import Session

from siri_bhoovalaya.config import get_settings
from siri_bhoovalaya.db.knowledge_models import (
    KnowledgeRecordVersion,
    Source,
    SymbolReferenceEntry,
    SymbolReferenceTable,
)
from siri_bhoovalaya.knowledge.graph.projections.postgres_to_graph import (
    enqueue_knowledge_projection,
    reconcile_all_graph_outbox,
)
from siri_bhoovalaya.knowledge.services.glyph_visual_comparison import (
    extract_glyph_visual_descriptor,
)
from siri_bhoovalaya.logging_config import get_logger
from siri_bhoovalaya.services.image_pipeline import (
    CoordinateMapper,
    encode_png,
    extract_printed_page_number_and_header,
    run_preprocessing_pipeline,
)
from siri_bhoovalaya.services.ocr.tesseract_adapter import get_ocr_adapter
from siri_bhoovalaya.storage.minio_adapter import get_storage

logger = get_logger(__name__)

VALID_MAPPING_STATUSES = {
    "UNRESOLVED",
    "OCR_PROPOSED",
    "HUMAN_REVIEWED",
    "APPROVED",
    "REJECTED",
    "SUPERSEDED",
}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _find_1d_runs(mask_1d: np.ndarray, min_len: int = 2) -> list[tuple[int, int]]:
    runs: list[tuple[int, int]] = []
    in_run = False
    start = 0
    for i, val in enumerate(mask_1d):
        if val and not in_run:
            start = i
            in_run = True
        elif not val and in_run:
            if i - start >= min_len:
                runs.append((start, i - 1))
            in_run = False
    if in_run and len(mask_1d) - start >= min_len:
        runs.append((start, len(mask_1d) - 1))
    return runs


def _cluster_y_bands_for_half(
    half_fg: np.ndarray,
    expected_rows: int = 32,
) -> list[tuple[int, int, float]]:
    """Cluster foreground ink inside one vertical half of the 1–64 table into ordered (y1, y2, cy) rows."""
    hh, hw = half_fg.shape[:2]
    h_prof = np.mean(half_fg > 0, axis=1)
    # Light 1D blur bridges tiny vertical gaps inside digits/diacritics without merging rows
    smooth = cv2.GaussianBlur(h_prof.reshape(1, -1), (0, 0), sigmaX=1.2).ravel()
    nz = smooth[smooth > 0]
    if len(nz) == 0:
        return []

    floor = min(0.012, max(0.002, float(np.percentile(nz, 10)) * 0.4))
    runs = _find_1d_runs(smooth > floor, min_len=4)
    if len(runs) < 4:
        return []

    # Estimate robust row pitch from consecutive run centers
    centers = [(a + b) / 2.0 for a, b in runs]
    diffs = np.diff(centers)
    valid_d = diffs[(diffs >= 10) & (diffs <= hh * 0.12)]
    est_pitch = float(np.median(valid_d)) if len(valid_d) >= 3 else float(hh) / max(expected_rows, 1)

    # Merge sub-runs belonging to the same line (closer than 0.55 * pitch)
    merged: list[list[int]] = [[runs[0][0], runs[0][1]]]
    for a, b in runs[1:]:
        prev = merged[-1]
        c_prev = (prev[0] + prev[1]) / 2.0
        c_curr = (a + b) / 2.0
        if (c_curr - c_prev) < est_pitch * 0.56 and (b - prev[0]) <= est_pitch * 1.15:
            merged[-1][1] = b
        else:
            merged.append([a, b])

    # Split any double-height merged row (> 1.48 * pitch) at its deepest internal valley
    split_rows: list[tuple[int, int]] = []
    for s, e in merged:
        q = [(s, e)]
        while q:
            a, b = q.pop(0)
            span = b - a + 1
            if span > est_pitch * 1.48 and span >= 20:
                margin = max(5, int(round(est_pitch * 0.30)))
                if b - margin > a + margin:
                    seg = smooth[a + margin : b - margin + 1]
                    cut = a + margin + int(np.argmin(seg))
                    q.insert(0, (cut + 1, b))
                    q.insert(0, (a, max(a, cut - 1)))
                    continue
            split_rows.append((a, b))

    # Filter stray tiny dust specks at very top/bottom far from the main sequence
    if len(split_rows) > expected_rows:
        # Keep the longest contiguous run of evenly spaced rows matching est_pitch
        best_seq = split_rows
        if len(split_rows) <= expected_rows + 6:
            # Trim weak outliers at top/bottom with very low ink mass
            masses = [float(np.sum(half_fg[a : b + 1, :] > 0)) for a, b in split_rows]
            med_m = float(np.median(masses))
            filtered = [r for r, m in zip(split_rows, masses) if m >= med_m * 0.14]
            if len(filtered) >= expected_rows - 2:
                best_seq = filtered
        split_rows = best_seq

    return [(a, b, round((a + b) / 2.0, 2)) for a, b in split_rows]


def detect_1_64_reference_layout(
    geometrically_corrected_bgr: np.ndarray,
    enhanced_bgr: np.ndarray,
    page_mapper: CoordinateMapper,
) -> dict[str, Any]:
    """Spatially locate all 1–64 numbered reference rows (number bbox + glyph bbox + pair bbox)
    purely from connected-component layout & per-row whitespace-gap analysis on the source page.

    Handles curved/slanted photographed pages cleanly because Number vs Glyph separation is
    computed PER ROW along each half-column rather than assuming a rigid vertical X-cut.
    NEVER hardcodes Kannada characters or pixel boxes!
    """
    h, w = geometrically_corrected_bgr.shape[:2]
    gray = cv2.cvtColor(enhanced_bgr, cv2.COLOR_BGR2GRAY)

    # 1. Exclude outer ornate decorative border ring cleanly
    mx_l, mx_r = int(w * 0.14), int(w * 0.80)
    my_t, my_b = int(h * 0.08), int(h * 0.87)
    roi_gray = gray[my_t:my_b, mx_l:mx_r]
    rh, rw = roi_gray.shape[:2]

    # High-contrast adaptive threshold (C=24) eliminates faint bleed-through from the reverse page
    # while preserving all printed numbers, Kannada aksharas, and fine dots (entries 61..64).
    inv = cv2.adaptiveThreshold(
        roi_gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 31, 24
    )
    # Remove 1px dust while keeping 2x2+ dots (like '::' in entry 64)
    n_cc, cc_labels, stats, _ = cv2.connectedComponentsWithStats(inv, connectivity=8)
    clean_fg = np.zeros_like(inv)
    for cid in range(1, n_cc):
        x = int(stats[cid, cv2.CC_STAT_LEFT])
        y = int(stats[cid, cv2.CC_STAT_TOP])
        bw = int(stats[cid, cv2.CC_STAT_WIDTH])
        bh = int(stats[cid, cv2.CC_STAT_HEIGHT])
        area = int(stats[cid, cv2.CC_STAT_AREA])
        if area < 5 or bw > rw * 0.18 or bh > rh * 0.12:
            continue
        if x <= 4 or y <= 4 or x + bw >= rw - 4 or y + bh >= rh - 4:
            if max(bw, bh) > 15:
                continue
        clean_fg[cc_labels == cid] = 255

    # 2. Detect and skip centered top title line (e.g., '64 ಸಂಖ್ಯೆಗಳಲ್ಲಿ ಅಕ್ಷರಗಳು')
    # A top title line sits near the top (< 18% of ROI height) above a wider empty vertical gap
    # OR spans centrally across the inter-column gutter.
    h_prof_all = np.mean(clean_fg > 0, axis=1)
    y_runs_all = _find_1d_runs(h_prof_all > 0.0015, min_len=6)
    body_top = 0
    if len(y_runs_all) >= 10:
        gaps = [y_runs_all[i + 1][0] - y_runs_all[i][1] for i in range(len(y_runs_all) - 1)]
        med_gap = float(np.median(gaps)) if gaps else 10.0
        for check_i in range(min(3, len(gaps))):
            r_y1, r_y2 = y_runs_all[check_i]
            if r_y2 < rh * 0.20 and (
                gaps[check_i] > max(22.0, med_gap * 1.45)
                or (r_y2 - r_y1 > 22 and np.mean(clean_fg[r_y1 : r_y2 + 1, int(rw * 0.35) : int(rw * 0.65)] > 0) > 0.025)
            ):
                body_top = max(0, y_runs_all[check_i + 1][0] - 4)
                break

    body_fg = clean_fg[body_top:, :]
    bh_body, bw_body = body_fg.shape[:2]

    # 3. Discover the 2 major column-pair groups (Left 1..32 and Right 33..64) separated by the central gutter!
    # Look for the deepest wide vertical whitespace valley in the middle [35%..68%] of body width!
    v_prof = np.mean(body_fg > 0, axis=0)
    # Smooth over 15px window to find true wide inter-column gutter
    v_wide = cv2.GaussianBlur(v_prof.reshape(1, -1), (0, 0), sigmaX=7.0).ravel()
    mid_lo, mid_hi = int(bw_body * 0.34), int(bw_body * 0.70)
    split_x = mid_lo + int(np.argmin(v_wide[mid_lo:mid_hi]))

    # Tighten each half horizontally around its active ink envelope
    selected_halves: list[tuple[int, int]] = []
    for raw_x1, raw_x2 in ((0, max(20, split_x - 4)), (min(bw_body - 20, split_x + 4), bw_body)):
        sub_v = np.mean(body_fg[:, raw_x1:raw_x2] > 0, axis=0)
        xs_act = np.where(sub_v > 0.0015)[0]
        if len(xs_act) >= 10:
            hx1 = max(raw_x1, raw_x1 + int(xs_act[0]) - 8)
            hx2 = min(raw_x2, raw_x1 + int(xs_act[-1]) + 10)
            selected_halves.append((hx1, hx2))
        else:
            selected_halves.append((raw_x1, raw_x2))

    # 4. Within EACH half independently:
    #    - Cluster ink rows along Y (handles curved book Y-offset between Left and Right halves!)
    #    - Split [Number | Glyph] PER ROW using THAT row's own horizontal gap (handles 5° slant effortlessly!)
    extracted_items: list[dict[str, Any]] = []
    overlay = geometrically_corrected_bgr.copy()

    def _to_orig_bbox(b: dict[str, int]) -> dict[str, float]:
        pts = [
            (float(b["x"]), float(b["y"])),
            (float(b["x"] + b["w"]), float(b["y"])),
            (float(b["x"] + b["w"]), float(b["y"] + b["h"])),
            (float(b["x"]), float(b["y"] + b["h"])),
        ]
        orig_pts = page_mapper.processed_to_original(pts)
        oxs = [p[0] for p in orig_pts]
        oys = [p[1] for p in orig_pts]
        return {
            "x": round(min(oxs), 2),
            "y": round(min(oys), 2),
            "w": round(max(oxs) - min(oxs), 2),
            "h": round(max(oys) - min(oys), 2),
        }

    for half_idx, (hx1, hx2) in enumerate(selected_halves):
        half_fg = body_fg[:, hx1:hx2]
        hw = half_fg.shape[1]
        row_bands = _cluster_y_bands_for_half(half_fg, expected_rows=32)

        if len(row_bands) >= 2:
            r_centers = [rb[2] for rb in row_bands]
            med_pitch = float(np.median(np.diff(r_centers)))
        else:
            med_pitch = float(bh_body) / 32.0

        # Track running expected offset of number->glyph split so even a single-dot row stays aligned!
        prev_split_local: int | None = None
        base_index = half_idx * 32

        for row_i, (ry1, ry2, rcy) in enumerate(row_bands[:32]):
            num_val = base_index + row_i + 1
            prev_cy = row_bands[row_i - 1][2] if row_i > 0 else (rcy - med_pitch)
            next_cy = row_bands[row_i + 1][2] if row_i + 1 < len(row_bands) else (rcy + med_pitch)
            win_y1 = max(0, int(round((prev_cy + rcy) / 2.0)))
            win_y2 = min(bh_body, int(round((rcy + next_cy) / 2.0)))

            row_slice = half_fg[win_y1:win_y2, :]
            # Extract connected components inside this single row strip
            n_rc, _, r_stats, _ = cv2.connectedComponentsWithStats(row_slice, connectivity=8)
            r_comps: list[tuple[int, int, int, int, int]] = []
            for cid in range(1, n_rc):
                cx = int(r_stats[cid, cv2.CC_STAT_LEFT])
                cy = int(r_stats[cid, cv2.CC_STAT_TOP])
                cw = int(r_stats[cid, cv2.CC_STAT_WIDTH])
                ch = int(r_stats[cid, cv2.CC_STAT_HEIGHT])
                ca = int(r_stats[cid, cv2.CC_STAT_AREA])
                if ca < 4:
                    continue
                r_comps.append((cx, cy, cx + cw, cy + ch, ca))

            # Filter isolated stray dust specks far outside the main row cluster (e.g. paper smudge > 75px away!)
            if len(r_comps) >= 3:
                # Keep components within 95px of the highest-area component in the row
                anchor = max(r_comps, key=lambda c: c[4])
                anchor_cx = (anchor[0] + anchor[2]) / 2.0
                r_comps = [
                    c for c in r_comps
                    if abs(((c[0] + c[2]) / 2.0) - anchor_cx) <= 135.0
                ]

            r_comps.sort(key=lambda c: c[0])
            # Group into horizontal clusters separated by a clear inter-column whitespace gap (>= 14 px)
            # (within a 2-digit number like '32', digit gap is <= 8px; between '32' and 'ಚ್', gap is 22..55px!)
            clusters: list[list[tuple[int, int, int, int, int]]] = []
            for comp in r_comps:
                if not clusters:
                    clusters.append([comp])
                else:
                    prev_max_x = max(c[2] for c in clusters[-1])
                    gap_x = comp[0] - prev_max_x
                    # Require larger gap (>= 15px) to separate Number from Glyph,
                    # and once we already have 2 clusters, attach any trailing Kannada diacritic/dot to cluster 2!
                    if len(clusters) == 1 and gap_x >= 14:
                        clusters.append([comp])
                    else:
                        clusters[-1].append(comp)

            # Handle edge case where 2-digit number digits had tiny 1px gap or glyph was tiny dots (like 64 '::')
            if len(clusters) == 1 and len(r_comps) >= 2:
                # Find largest horizontal gap among components in this row
                gaps_row = []
                max_right = r_comps[0][2]
                for ci in range(1, len(r_comps)):
                    g = r_comps[ci][0] - max_right
                    gaps_row.append((g, ci))
                    max_right = max(max_right, r_comps[ci][2])
                best_g, best_ci = max(gaps_row, key=lambda t: t[0])
                if best_g >= 8:
                    clusters = [r_comps[:best_ci], r_comps[best_ci:]]

            if len(clusters) >= 2:
                num_cl = clusters[0]
                gly_cl = [c for cl in clusters[1:] for c in cl]
                prev_split_local = (max(c[2] for c in num_cl) + min(c[0] for c in gly_cl)) // 2
            elif len(clusters) == 1:
                sp = prev_split_local if prev_split_local is not None else int(hw * 0.45)
                num_cl = [c for c in clusters[0] if (c[0] + c[2]) / 2.0 < sp]
                gly_cl = [c for c in clusters[0] if (c[0] + c[2]) / 2.0 >= sp]
            else:
                num_cl, gly_cl = [], []

            def _cluster_to_page_bbox(
                cl: list[tuple[int, int, int, int, int]], fallback_x1: int, fallback_x2: int
            ) -> dict[str, int]:
                if cl:
                    pad_x, pad_y = 6, 5
                    x1 = max(0, min(c[0] for c in cl) - pad_x)
                    y1 = max(0, min(c[1] for c in cl) - pad_y)
                    x2 = min(hw, max(c[2] for c in cl) + pad_x)
                    y2 = min(win_y2 - win_y1, max(c[3] for c in cl) + pad_y)
                    return {
                        "x": int(mx_l + hx1 + x1),
                        "y": int(my_t + body_top + win_y1 + y1),
                        "w": max(8, int(x2 - x1)),
                        "h": max(8, int(y2 - y1)),
                    }
                return {
                    "x": int(mx_l + hx1 + fallback_x1),
                    "y": int(my_t + body_top + win_y1),
                    "w": max(10, int(fallback_x2 - fallback_x1)),
                    "h": max(10, int(win_y2 - win_y1)),
                }

            sp_fb = prev_split_local if prev_split_local is not None else int(hw * 0.45)
            num_bbox = _cluster_to_page_bbox(num_cl, 0, sp_fb)
            gly_bbox = _cluster_to_page_bbox(gly_cl, sp_fb, hw)

            px_l = min(num_bbox["x"], gly_bbox["x"])
            py_t = min(num_bbox["y"], gly_bbox["y"])
            px_r = max(num_bbox["x"] + num_bbox["w"], gly_bbox["x"] + gly_bbox["w"])
            py_b = max(num_bbox["y"] + num_bbox["h"], gly_bbox["y"] + gly_bbox["h"])
            pair_bbox = {"x": px_l, "y": py_t, "w": max(10, px_r - px_l), "h": max(10, py_b - py_t)}

            orig_coords = {
                "number_bbox": _to_orig_bbox(num_bbox),
                "glyph_bbox": _to_orig_bbox(gly_bbox),
                "pair_bbox": _to_orig_bbox(pair_bbox),
            }

            cv2.rectangle(
                overlay,
                (num_bbox["x"], num_bbox["y"]),
                (num_bbox["x"] + num_bbox["w"], num_bbox["y"] + num_bbox["h"]),
                (53, 104, 185),
                1,
            )
            cv2.rectangle(
                overlay,
                (gly_bbox["x"], gly_bbox["y"]),
                (gly_bbox["x"] + gly_bbox["w"], gly_bbox["y"] + gly_bbox["h"]),
                (128, 74, 69),
                2,
            )

            extracted_items.append(
                {
                    "numeric_value": num_val,
                    "half_column": half_idx + 1,
                    "row_in_half": row_i + 1,
                    "number_bbox": num_bbox,
                    "glyph_bbox": gly_bbox,
                    "pair_bbox": pair_bbox,
                    "original_coords": orig_coords,
                }
            )

    return {
        "entries": extracted_items,
        "extracted_count": len(extracted_items),
        "expected_count": 64,
        "overlay_bgr": overlay,
    }


def digitize_1_64_reference_from_pdf(
    db: Session,
    pdf_path: str,
    *,
    pdf_page_index: int = 1,
    render_dpi: int = 220,
    reference_document_id: str | None = None,
    artifact_id: str | None = None,
    page_id: str | None = None,
    force_reprocess: bool = False,
) -> SymbolReferenceTable:
    """Digitize the 1–64 numbered Kannada symbol reference table from the supplied PDF
    using our Stage 1 spatial pipeline, persisting all 64 crops, visual descriptors,
    and multi-candidate OCR proposals (NEVER auto-approving or inventing characters!).
    """
    if not os.path.exists(pdf_path):
        raise FileNotFoundError(f"Supplied PDF not found at {pdf_path}")

    with open(pdf_path, "rb") as f:
        pdf_bytes = f.read()
    sha256 = hashlib.sha256(pdf_bytes).hexdigest()

    existing = (
        db.query(SymbolReferenceTable)
        .filter(
            SymbolReferenceTable.source_sha256 == sha256,
            SymbolReferenceTable.pdf_page_index == pdf_page_index,
        )
        .first()
    )
    if existing is not None and not force_reprocess:
        cnt = (
            db.query(SymbolReferenceEntry)
            .filter(
                SymbolReferenceEntry.table_id == existing.id,
                SymbolReferenceEntry.is_current.is_(True),
            )
            .count()
        )
        if cnt > 0:
            return existing

    if existing is not None and force_reprocess:
        db.delete(existing)
        db.commit()

    # Ensure a Primary Evidence Source record exists for the supplied PDF
    src = (
        db.query(Source)
        .filter(Source.archive_identifier == f"sha256:{sha256}")
        .first()
    )
    if src is None:
        src = Source(
            id=str(uuid.uuid4()),
            source_type="PRIMARY_REFERENCE_PDF",
            title=f"Supplied Siri Bhoovalaya Reference PDF ({os.path.basename(pdf_path)})",
            archive_identifier=f"sha256:{sha256}",
            page_range=f"PDF page {pdf_page_index}",
            source_quality="TIER_B",
            source_category="PRIMARY_EVIDENCE",
            language="Kannada",
            licence="USER_SUPPLIED_RESEARCH_ARTIFACT",
            copyright_status="UNVERIFIED",
            verification_status="PENDING_REVIEW",
            extraction_provenance_json={
                "pdf_sha256": sha256,
                "pdf_page_index": pdf_page_index,
                "pipeline": "stage1_spatial_1_64",
            },
        )
        db.add(src)
        db.flush()

    pdf_doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    if pdf_page_index < 1 or pdf_page_index > len(pdf_doc):
        raise ValueError(f"PDF page index {pdf_page_index} out of range (1..{len(pdf_doc)}).")

    page_obj = pdf_doc[pdf_page_index - 1]
    zoom = render_dpi / 72.0
    pix = page_obj.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
    rgb = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
    orig_bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)

    settings = get_settings()
    storage = get_storage()
    storage.ensure_buckets()
    ocr = get_ocr_adapter()

    table_id = str(uuid.uuid4())
    base_prefix = f"knowledge/reference_1_64/{table_id}"
    orig_page_obj = storage.put_bytes(
        settings.minio_bucket_derived,
        f"{base_prefix}/page_{pdf_page_index:03d}_original.png",
        encode_png(orig_bgr),
        content_type="image/png",
    )

    # Run Stage 1 reversible preprocessing pipeline!
    prep = run_preprocessing_pipeline(orig_bgr, parent_uri=orig_page_obj.uri)
    upright = prep["geometrically_corrected_bgr"]
    enhanced = prep["enhanced_bgr"]
    mapper: CoordinateMapper = prep["coordinate_mapper"]
    printed_no, _, header_text = extract_printed_page_number_and_header(
        orig_bgr, upright, prep["cardinal_rotation_cw"]
    )

    layout = detect_1_64_reference_layout(upright, enhanced, mapper)
    overlay_obj = storage.put_bytes(
        settings.minio_bucket_derived,
        f"{base_prefix}/page_{pdf_page_index:03d}_overlay.png",
        encode_png(layout["overlay_bgr"]),
        content_type="image/png",
    )

    table = SymbolReferenceTable(
        id=table_id,
        reference_document_id=reference_document_id,
        artifact_id=artifact_id,
        page_id=page_id,
        source_id=src.id,
        pdf_page_index=pdf_page_index,
        printed_page_number=printed_no,
        source_sha256=sha256,
        title=(header_text.splitlines()[0][:200] if header_text else "1–64 Numbered Symbol Reference Table"),
        expected_entries=64,
        extracted_entries=layout["extracted_count"],
        extraction_method="stage1_spatial_1_64_v1",
        transform_matrix_3x3_json=mapper.to_list(),
        page_image_uri=orig_page_obj.uri,
        overlay_image_uri=overlay_obj.uri,
        status="EXTRACTED_PENDING_REVIEW",
    )
    db.add(table)
    db.flush()

    uh, uw = upright.shape[:2]
    detected_by_num = {item["numeric_value"]: item for item in layout["entries"]}

    # Create addressable records for ALL 64 positions (1..64)!
    # If any position was NOT detected visually, create an explicit UNRESOLVED missing-entry record
    # rather than fabricating crops or skipping the slot!
    for num in range(1, 65):
        item = detected_by_num.get(num)
        entry_id = str(uuid.uuid4())
        if item is None:
            db.add(
                SymbolReferenceEntry(
                    id=entry_id,
                    table_id=table_id,
                    numeric_value=num,
                    source_document_id=reference_document_id or artifact_id,
                    pdf_page_index=pdf_page_index,
                    printed_page_number=printed_no,
                    ocr_candidates_json=[],
                    raw_ocr=None,
                    uncertainty_explanation=(
                        f"Position {num} was not cleanly segmented by automated layout detection; "
                        "manual bounding-box review and transcription required."
                    ),
                    mapping_status="UNRESOLVED",
                    source_evidence_json={
                        "source_id": src.id,
                        "pdf_page_index": pdf_page_index,
                        "printed_page_number": printed_no,
                        "extraction_status": "NOT_AUTOMATICALLY_DETECTED",
                    },
                    version=1,
                    is_current=True,
                )
            )
            continue

        gb = item["glyph_bbox"]
        nb = item["number_bbox"]
        pb = item["pair_bbox"]

        gly_orig = upright[
            max(0, gb["y"]) : min(uh, gb["y"] + gb["h"]),
            max(0, gb["x"]) : min(uw, gb["x"] + gb["w"]),
        ]
        gly_enh = enhanced[
            max(0, gb["y"]) : min(uh, gb["y"] + gb["h"]),
            max(0, gb["x"]) : min(uw, gb["x"] + gb["w"]),
        ]
        pair_orig = upright[
            max(0, pb["y"]) : min(uh, pb["y"] + pb["h"]),
            max(0, pb["x"]) : min(uw, pb["x"] + pb["w"]),
        ]
        num_orig = upright[
            max(0, nb["y"]) : min(uh, nb["y"] + nb["h"]),
            max(0, nb["x"]) : min(uw, nb["x"] + nb["w"]),
        ]

        gly_bytes = encode_png(gly_orig) if gly_orig.size > 0 else b""
        enh_bytes = encode_png(gly_enh) if gly_enh.size > 0 else b""
        pair_bytes = encode_png(pair_orig) if pair_orig.size > 0 else b""
        num_bytes = encode_png(num_orig) if num_orig.size > 0 else b""

        gly_uri = (
            storage.put_bytes(
                settings.minio_bucket_derived,
                f"{base_prefix}/entries/pos_{num:02d}_glyph.png",
                gly_bytes,
                content_type="image/png",
            ).uri
            if gly_bytes
            else None
        )
        enh_uri = (
            storage.put_bytes(
                settings.minio_bucket_derived,
                f"{base_prefix}/entries/pos_{num:02d}_enhanced.png",
                enh_bytes,
                content_type="image/png",
            ).uri
            if enh_bytes
            else None
        )
        pair_uri = (
            storage.put_bytes(
                settings.minio_bucket_derived,
                f"{base_prefix}/entries/pos_{num:02d}_pair.png",
                pair_bytes,
                content_type="image/png",
            ).uri
            if pair_bytes
            else None
        )

        # Cross-verify printed index numeral via OCR
        num_ocr = ocr.recognize_cell(num_bytes, mode="numeric") if num_bytes else None
        # Multi-candidate Kannada glyph recognition (NEVER auto-approved!)
        gly_ocr = ocr.recognize_cell(gly_bytes, mode="kannada") if gly_bytes else None
        vis_desc = extract_glyph_visual_descriptor(gly_bytes) if gly_bytes else None

        uncertainty_notes: list[str] = []
        if gly_ocr and gly_ocr.uncertainty_explanation:
            uncertainty_notes.append(gly_ocr.uncertainty_explanation)
        if num_ocr and num_ocr.raw_text and num_ocr.raw_text.strip() != str(num):
            uncertainty_notes.append(
                f"Printed numeral OCR read '{num_ocr.raw_text}' at row slot {num}; confirm index visually."
            )
        if not gly_ocr or not gly_ocr.raw_text:
            uncertainty_notes.append(
                "Automated Kannada OCR produced no confident reading for this glyph crop; inspect original image manually."
            )
        else:
            uncertainty_notes.append(
                "OCR output is a candidate proposal ONLY; human verification against original glyph crop is mandatory."
            )

        status_val = "OCR_PROPOSED" if (gly_ocr and gly_ocr.raw_text) else "UNRESOLVED"

        db.add(
            SymbolReferenceEntry(
                id=entry_id,
                table_id=table_id,
                numeric_value=num,
                source_document_id=reference_document_id or artifact_id,
                pdf_page_index=pdf_page_index,
                printed_page_number=printed_no,
                number_bbox_json=nb,
                glyph_bbox_json=gb,
                pair_bbox_json=pb,
                original_coords_json=item["original_coords"],
                glyph_crop_uri=gly_uri,
                enhanced_crop_uri=enh_uri,
                pair_crop_uri=pair_uri,
                ocr_candidates_json=gly_ocr.to_candidate_dicts() if gly_ocr else [],
                raw_ocr=gly_ocr.raw_text if gly_ocr else None,
                ocr_number_reading=num_ocr.raw_text if num_ocr else None,
                ocr_confidence=gly_ocr.confidence if gly_ocr else None,
                ocr_engine=gly_ocr.engine_name if gly_ocr else None,
                ocr_model_version=gly_ocr.model_version if gly_ocr else None,
                uncertainty_explanation=" ".join(uncertainty_notes),
                human_transcription=None,  # NEVER populated from OCR!
                phonetic_interpretation=None,
                alternative_interpretations_json=[],
                mapping_status=status_val,
                source_evidence_json={
                    "source_id": src.id,
                    "pdf_page_index": pdf_page_index,
                    "printed_page_number": printed_no,
                    "source_sha256": sha256,
                    "half_column": item["half_column"],
                    "row_in_half": item["row_in_half"],
                },
                visual_descriptor_json=vis_desc,
                version=1,
                is_current=True,
            )
        )

    db.commit()
    db.refresh(table)
    return table


def review_reference_entry_create_version(
    db: Session,
    entry_id: str,
    *,
    mapping_status: str,
    reviewer_id: str = "researcher",
    human_transcription: str | None = None,
    phonetic_interpretation: str | None = None,
    alternative_interpretations: list[dict[str, Any]] | None = None,
    script_id: str | None = None,
    grapheme_id: str | None = None,
    script_character_id: str | None = None,
    phonetic_unit_id: str | None = None,
    mula_varna_id: str | None = None,
    source_evidence: dict[str, Any] | None = None,
    review_notes: str | None = None,
) -> SymbolReferenceEntry:
    """Create a NEW immutable version of a 1–64 reference entry, marking the prior entry
    SUPERSEDED (preserving ALL previous interpretations and visual evidence!).

    Enforces governance: APPROVED requires human_transcription OR phonetic_interpretation AND source evidence.
    """
    if mapping_status not in VALID_MAPPING_STATUSES or mapping_status == "SUPERSEDED":
        raise ValueError(f"Invalid target mapping_status: {mapping_status}")

    prev = db.query(SymbolReferenceEntry).filter(SymbolReferenceEntry.id == entry_id).first()
    if prev is None:
        raise LookupError(f"SymbolReferenceEntry {entry_id} not found.")

    effective_transcription = (
        human_transcription if human_transcription is not None else prev.human_transcription
    )
    effective_phonetic = (
        phonetic_interpretation if phonetic_interpretation is not None else prev.phonetic_interpretation
    )
    effective_evidence = dict(prev.source_evidence_json or {})
    if source_evidence:
        effective_evidence.update(source_evidence)

    if mapping_status == "APPROVED":
        if not (effective_transcription or effective_phonetic):
            raise ValueError(
                "Cannot mark a 1–64 reference entry APPROVED without a human_transcription or phonetic_interpretation."
            )
        if not effective_evidence:
            raise ValueError(
                "Cannot mark a 1–64 reference entry APPROVED without traceable source evidence."
            )

    new_id = str(uuid.uuid4())
    new_ver_num = prev.version + 1
    new_entry = SymbolReferenceEntry(
        id=new_id,
        table_id=prev.table_id,
        numeric_value=prev.numeric_value,
        source_document_id=prev.source_document_id,
        pdf_page_index=prev.pdf_page_index,
        printed_page_number=prev.printed_page_number,
        number_bbox_json=prev.number_bbox_json,
        glyph_bbox_json=prev.glyph_bbox_json,
        pair_bbox_json=prev.pair_bbox_json,
        original_coords_json=prev.original_coords_json,
        glyph_crop_uri=prev.glyph_crop_uri,
        enhanced_crop_uri=prev.enhanced_crop_uri,
        pair_crop_uri=prev.pair_crop_uri,
        ocr_candidates_json=prev.ocr_candidates_json,
        raw_ocr=prev.raw_ocr,
        ocr_number_reading=prev.ocr_number_reading,
        ocr_confidence=prev.ocr_confidence,
        ocr_engine=prev.ocr_engine,
        ocr_model_version=prev.ocr_model_version,
        uncertainty_explanation=prev.uncertainty_explanation,
        human_transcription=effective_transcription,
        phonetic_interpretation=effective_phonetic,
        alternative_interpretations_json=(
            alternative_interpretations
            if alternative_interpretations is not None
            else list(prev.alternative_interpretations_json or [])
        ),
        script_id=script_id if script_id is not None else prev.script_id,
        grapheme_id=grapheme_id if grapheme_id is not None else prev.grapheme_id,
        script_character_id=(
            script_character_id if script_character_id is not None else prev.script_character_id
        ),
        phonetic_unit_id=(
            phonetic_unit_id if phonetic_unit_id is not None else prev.phonetic_unit_id
        ),
        mula_varna_id=mula_varna_id if mula_varna_id is not None else prev.mula_varna_id,
        mapping_status=mapping_status,
        source_evidence_json=effective_evidence,
        visual_descriptor_json=prev.visual_descriptor_json,
        reviewer_id=reviewer_id,
        review_notes=review_notes,
        version=new_ver_num,
        superseded_by_id=None,
        is_current=True,
    )
    db.add(new_entry)
    db.flush()

    prev.mapping_status = "SUPERSEDED"
    prev.is_current = False
    prev.superseded_by_id = new_id

    db.add(
        KnowledgeRecordVersion(
            id=str(uuid.uuid4()),
            entity_type="SymbolReferenceEntry",
            entity_id=new_id,
            version_number=new_ver_num,
            previous_snapshot_json={
                "id": prev.id,
                "numeric_value": prev.numeric_value,
                "human_transcription": prev.human_transcription,
                "phonetic_interpretation": prev.phonetic_interpretation,
                "mapping_status": "SUPERSEDED",
                "version": prev.version,
            },
            new_snapshot_json={
                "id": new_id,
                "numeric_value": new_entry.numeric_value,
                "human_transcription": new_entry.human_transcription,
                "phonetic_interpretation": new_entry.phonetic_interpretation,
                "mapping_status": new_entry.mapping_status,
                "version": new_ver_num,
            },
            change_reason=review_notes or f"Updated 1–64 position {prev.numeric_value} to {mapping_status}",
            editor_id=reviewer_id,
            review_status=mapping_status,
        )
    )

    if mapping_status == "APPROVED":
        enqueue_knowledge_projection(
            db=db,
            entity_type="SymbolReferenceEntry",
            entity_id=new_id,
            operation="K_UPSERT_REFERENCE_ENTRY",
            payload={
                "id": new_id,
                "table_id": new_entry.table_id,
                "numeric_value": new_entry.numeric_value,
                "human_transcription": new_entry.human_transcription,
                "phonetic_interpretation": new_entry.phonetic_interpretation,
                "glyph_crop_uri": new_entry.glyph_crop_uri,
                "script_id": new_entry.script_id,
                "grapheme_id": new_entry.grapheme_id,
                "script_character_id": new_entry.script_character_id,
                "phonetic_unit_id": new_entry.phonetic_unit_id,
                "mula_varna_id": new_entry.mula_varna_id,
                "source_id": (new_entry.source_evidence_json or {}).get("source_id"),
                "version": new_entry.version,
                "reviewer_id": reviewer_id,
                "mapping_status": new_entry.mapping_status,
            },
            reviewer_status="APPROVED",
        )

    db.commit()
    db.refresh(new_entry)
    if mapping_status == "APPROVED":
        reconcile_all_graph_outbox(db, batch_size=50)
    return new_entry
