"""Stage 4 PDF Reference Corpus Ingestion, Visual Feature Extraction, Matrix Exemplar Registry,
and Visual Layout Comparison.

Non-negotiable principles:
- Preserve original PDF unchanged in MinIO with SHA-256 hash.
- Preserve both PDF page index (1-based) and printed page number separately.
- Extract colour markings, yellow boundary bands, highlighted cells, diagonal lines,
  and grid geometry as measurable visual observations.
- NEVER assume colour/highlight semantics or force 27x27 into verified_rows/verified_cols
  without human review.
- Keep observed facts, documented rules, inferred rules, and unresolved questions strictly separate.
"""

from datetime import datetime, timezone
import hashlib
import io
import math
import os
import re
import uuid

import cv2
import fitz  # PyMuPDF
import numpy as np
from PIL import Image
import pytesseract
from sqlalchemy.orm import Session

from siri_bhoovalaya.config import get_settings
from siri_bhoovalaya.db.models import Artifact, Page, Project, ReviewEvent
from siri_bhoovalaya.db.stage4_models import (
    MatrixAnnotation,
    MatrixExemplar,
    MatrixExemplarFeature,
    ReferenceDocument,
    ReferenceDocumentPage,
)
from siri_bhoovalaya.graph.repository import enqueue_graph_projection
from siri_bhoovalaya.logging_config import get_logger
from siri_bhoovalaya.storage.minio_adapter import get_storage

logger = get_logger(__name__)

_PRINTED_PAGE_RE = re.compile(r"[-–—]\s*(\d{1,4})\s*[-–—]")
_STANDALONE_NUM_RE = re.compile(r"\b(\d{2,3})\b")
_COORD_PAIR_RE = re.compile(r"\b\d{1,2}\s*,\s*\d{1,2}\b")
_VERSE_MARKER_RE = re.compile(r"(?:\|\||॥|\|)\s*[\d೦-೯]{1,3}\s*(?:\|\||॥|\|)")


def _encode_png(bgr: np.ndarray) -> bytes:
    ok, buf = cv2.imencode(".png", bgr)
    if not ok:
        raise RuntimeError("Failed to encode PNG image.")
    return buf.tobytes()


def _encode_jpeg_thumb(bgr: np.ndarray, max_dim: int = 380) -> bytes:
    h, w = bgr.shape[:2]
    scale = min(1.0, max_dim / max(h, w, 1))
    resized = cv2.resize(bgr, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", resized, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
    if not ok:
        raise RuntimeError("Failed to encode JPEG thumbnail.")
    return buf.tobytes()


def _bgr_to_hex(bgr_tuple: tuple[float, float, float]) -> str:
    b, g, r = [max(0, min(255, int(round(c)))) for c in bgr_tuple]
    return f"#{r:02X}{g:02X}{b:02X}"


def _assess_quality(bgr: np.ndarray) -> dict:
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    mean_b = float(np.mean(gray))
    std_c = float(np.std(gray))
    shadow_ratio = float(np.mean(gray < 45))
    glare_ratio = float(np.mean(gray > 245))
    return {
        "laplacian_variance": round(lap_var, 2),
        "blur_warning": lap_var < 60.0,
        "mean_brightness": round(mean_b, 2),
        "contrast_std": round(std_c, 2),
        "shadow_pixel_ratio": round(shadow_ratio, 4),
        "glare_pixel_ratio": round(glare_ratio, 4),
        "uneven_illumination": abs(float(np.mean(gray[:, : gray.shape[1] // 2])) - float(np.mean(gray[:, gray.shape[1] // 2 :]))) > 22.0,
    }


def _detect_orientation_and_upright(bgr: np.ndarray) -> tuple[np.ndarray, int, dict]:
    """Detect whether a photographed page is rotated 90° CCW/CW using Tesseract OSD + visual cues.

    Returns (upright_bgr, rotation_applied_cw_degrees, transform_record).
    Always preserves exact reversible mapping back to original coordinates.
    """
    h, w = bgr.shape[:2]
    rotation_cw = 0
    method = "none"
    osd_conf = 0.0

    # Fast structural check: try Tesseract OSD on downscaled grayscale copy
    try:
        scale = min(1.0, 1200.0 / max(h, w))
        small = cv2.resize(bgr, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        osd = pytesseract.image_to_osd(Image.fromarray(gray), output_type=pytesseract.Output.DICT)
        rot = int(osd.get("rotate", 0)) % 360
        osd_conf = float(osd.get("orientation_conf", 0.0))
        if rot in (90, 180, 270) and osd_conf >= 1.0:
            rotation_cw = rot
            method = "tesseract_osd"
    except Exception:  # noqa: BLE001
        pass

    # Secondary check for portrait scans of sideways landscape pages (matrices or rotated poem pages):
    # Compare recognized Kannada/digit characters at 0° vs 90° CW on a downscaled strip
    if rotation_cw == 0 and h > w * 1.08:
        try:
            scale = min(1.0, 900.0 / max(h, w))
            small0 = cv2.resize(bgr, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
            small90 = cv2.rotate(small0, cv2.ROTATE_90_CLOCKWISE)
            txt0 = pytesseract.image_to_string(
                Image.fromarray(cv2.cvtColor(small0, cv2.COLOR_BGR2RGB)), lang="kan+eng", config="--psm 6"
            )
            txt90 = pytesseract.image_to_string(
                Image.fromarray(cv2.cvtColor(small90, cv2.COLOR_BGR2RGB)), lang="kan+eng", config="--psm 6"
            )
            score0 = sum(1 for c in txt0 if ("\u0C80" <= c <= "\u0CFF") or c.isdigit())
            score90 = sum(1 for c in txt90 if ("\u0C80" <= c <= "\u0CFF") or c.isdigit())
            if (
                _PRINTED_PAGE_RE.search(txt90[:250])
                or "ಅಧ್ಯಾಯ" in txt90[:300]
                or "Chapter" in txt90[:300]
                or (score90 > max(score0 * 1.35, 25))
            ):
                rotation_cw = 90
                method = "ocr_readability_90cw"
        except Exception:  # noqa: BLE001
            pass

    if rotation_cw == 90:
        upright = cv2.rotate(bgr, cv2.ROTATE_90_CLOCKWISE)
    elif rotation_cw == 180:
        upright = cv2.rotate(bgr, cv2.ROTATE_180)
    elif rotation_cw == 270:
        upright = cv2.rotate(bgr, cv2.ROTATE_90_COUNTERCLOCKWISE)
    else:
        upright = bgr.copy()

    uh, uw = upright.shape[:2]
    transform = {
        "transform_type": "ORIENTATION_CORRECTION",
        "rotation_cw_degrees": rotation_cw,
        "detection_method": method,
        "osd_confidence": round(osd_conf, 3),
        "input_dimensions": {"width": w, "height": h},
        "output_dimensions": {"width": uw, "height": uh},
        "reversible": True,
    }
    return upright, rotation_cw, transform


def _extract_printed_page_number_and_header(upright: np.ndarray) -> tuple[str | None, str, str]:
    """Read top and bottom margins of upright page to detect printed page number & header text."""
    h, w = upright.shape[:2]
    top_crop = upright[: max(30, int(h * 0.14)), :]
    bot_crop = upright[int(h * 0.88) :, :]

    header_text = ""
    footer_text = ""
    try:
        header_text = pytesseract.image_to_string(
            Image.fromarray(cv2.cvtColor(top_crop, cv2.COLOR_BGR2RGB)),
            lang="kan+eng",
            config="--psm 6",
        ).strip()
    except Exception:  # noqa: BLE001
        pass

    try:
        footer_text = pytesseract.image_to_string(
            Image.fromarray(cv2.cvtColor(bot_crop, cv2.COLOR_BGR2RGB)),
            lang="eng",
            config="--psm 6",
        ).strip()
    except Exception:  # noqa: BLE001
        pass

    combined_margin = f"{header_text}\n{footer_text}"
    m = _PRINTED_PAGE_RE.search(combined_margin)
    if m:
        return m.group(1), "EXTRACTED_OCR", header_text
    # Check top-center / bottom-center for standalone 2-3 digit number
    top_center = upright[: max(25, int(h * 0.08)), int(w * 0.35) : int(w * 0.65)]
    try:
        tc_txt = pytesseract.image_to_string(
            Image.fromarray(cv2.cvtColor(top_center, cv2.COLOR_BGR2RGB)),
            lang="eng",
            config="--psm 7",
        ).strip()
        m2 = _PRINTED_PAGE_RE.search(tc_txt) or _STANDALONE_NUM_RE.search(tc_txt)
        if m2:
            val = int(m2.group(1))
            if 1 <= val <= 500:
                return str(val), "EXTRACTED_OCR", header_text
    except Exception:  # noqa: BLE001
        pass
    return None, "UNIDENTIFIED", header_text


def _detect_grid_and_visual_annotations(upright: np.ndarray) -> dict:
    """Detect matrix grid geometry, yellow boundary bands, coloured markings, highlights,
    and diagonal path lines using deterministic OpenCV vision operations.

    Does NOT interpret colour semantics or assume fixed 27x27 dimensions.
    """
    h, w = upright.shape[:2]
    area_total = float(max(h * w, 1))
    gray = cv2.cvtColor(upright, cv2.COLOR_BGR2GRAY)
    hsv = cv2.cvtColor(upright, cv2.COLOR_BGR2HSV)

    # 1. Grid line detection via adaptive threshold (C=4 for faint grey book lines) + morphological H/V extraction
    inv = cv2.adaptiveThreshold(
        gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 21, 4
    )
    h_kernel_len = max(14, w // 45)
    v_kernel_len = max(14, h // 45)
    h_lines_img = cv2.morphologyEx(inv, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (h_kernel_len, 1)))
    v_lines_img = cv2.morphologyEx(inv, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, v_kernel_len)))
    grid_mask = cv2.bitwise_or(h_lines_img, v_lines_img)

    # Find largest dense grid region via connected contours on dilated grid mask
    dilated = cv2.dilate(grid_mask, np.ones((7, 7), np.uint8), iterations=2)
    contours, _ = cv2.findContours(dilated, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    matrix_bbox = None
    best_area = 0
    for cnt in contours:
        x, y, bw, bh = cv2.boundingRect(cnt)
        if bw * bh > best_area and bw > w * 0.25 and bh > h * 0.25:
            best_area = bw * bh
            matrix_bbox = {"x": int(x), "y": int(y), "w": int(bw), "h": int(bh)}

    # Count distinct horizontal & vertical grid line peaks inside matrix_bbox
    detected_rows = None
    detected_cols = None
    h_line_count = 0
    v_line_count = 0
    if matrix_bbox:
        bx, by, bw, bh = matrix_bbox["x"], matrix_bbox["y"], matrix_bbox["w"], matrix_bbox["h"]
        h_proj = np.mean(h_lines_img[by : by + bh, bx : bx + bw] > 0, axis=1)
        v_proj = np.mean(v_lines_img[by : by + bh, bx : bx + bw] > 0, axis=0)

        def _count_peaks(proj: np.ndarray, thresh: float = 0.12, min_dist: int = 8) -> int:
            idx = np.where(proj >= thresh)[0]
            if len(idx) == 0:
                return 0
            peaks = [int(idx[0])]
            for p in idx[1:]:
                if int(p) - peaks[-1] >= min_dist:
                    peaks.append(int(p))
            return len(peaks)

        h_line_count = _count_peaks(h_proj, thresh=0.12, min_dist=max(6, bh // 45))
        v_line_count = _count_peaks(v_proj, thresh=0.12, min_dist=max(6, bw // 45))
        if h_line_count >= 5 and v_line_count >= 5:
            detected_rows = max(1, h_line_count - 1)
            detected_cols = max(1, v_line_count - 1)

    grid_line_density = float(np.mean(grid_mask > 0))
    has_matrix = bool(matrix_bbox and ((h_line_count >= 7 and v_line_count >= 7) or (h_line_count >= 12) or (v_line_count >= 12)))

    # 2. Yellow boundary bands & interior yellow highlights (tuned for photographed paper lighting)
    yellow_mask = cv2.inRange(hsv, np.array([14, 45, 100]), np.array([42, 255, 255]))
    yellow_mask = cv2.morphologyEx(yellow_mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    yellow_ratio = float(np.mean(yellow_mask > 0))

    yellow_bands: list[dict] = []
    highlighted_cells: list[dict] = []
    y_contours, _ = cv2.findContours(yellow_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for cnt in y_contours:
        area = cv2.contourArea(cnt)
        if area < 45:
            continue
        x, y, bw, bh = cv2.boundingRect(cnt)
        aspect = max(bw / max(bh, 1), bh / max(bw, 1))
        roi_bgr = upright[y : y + bh, x : x + bw]
        roi_hsv = hsv[y : y + bh, x : x + bw]
        mean_bgr = tuple(float(v) for v in np.mean(roi_bgr.reshape(-1, 3), axis=0))
        mean_hsv = tuple(float(v) for v in np.mean(roi_hsv.reshape(-1, 3), axis=0))
        if aspect >= 4.0 and (bw > w * 0.25 or bh > h * 0.25):
            side = "HORIZONTAL_BAND" if bw > bh else "VERTICAL_BAND"
            if bw > bh:
                side = "TOP_BOUNDARY" if y < h * 0.45 else "BOTTOM_BOUNDARY"
            else:
                side = "LEFT_BOUNDARY" if x < w * 0.45 else "RIGHT_BOUNDARY"
            yellow_bands.append(
                {
                    "boundary": side,
                    "bbox": {"x": int(x), "y": int(y), "w": int(bw), "h": int(bh)},
                    "area_px": int(area),
                    "hex": _bgr_to_hex(mean_bgr),
                    "hsv": {"h": round(mean_hsv[0], 1), "s": round(mean_hsv[1], 1), "v": round(mean_hsv[2], 1)},
                }
            )
        elif area >= 80 and area < area_total * 0.04:
            highlighted_cells.append(
                {
                    "bbox": {"x": int(x), "y": int(y), "w": int(bw), "h": int(bh)},
                    "area_px": int(area),
                    "hex": _bgr_to_hex(mean_bgr),
                    "hsv": {"h": round(mean_hsv[0], 1), "s": round(mean_hsv[1], 1), "v": round(mean_hsv[2], 1)},
                }
            )

    # 3. Non-yellow chromatic markings (red/orange, green, blue, purple/pink)
    colour_ranges = [
        ("RED_ORANGE", [((0, 75, 80), (15, 255, 255)), ((165, 75, 80), (179, 255, 255))]),
        ("GREEN", [((40, 55, 70), (85, 255, 255))]),
        ("BLUE", [((90, 55, 70), (132, 255, 255))]),
        ("PURPLE_PINK", [((133, 50, 70), (164, 255, 255))]),
    ]
    colour_annotations: list[dict] = []
    colour_summary: dict[str, int] = {}
    for cname, ranges in colour_ranges:
        cmask = np.zeros((h, w), dtype=np.uint8)
        for lo, hi in ranges:
            cmask = cv2.bitwise_or(cmask, cv2.inRange(hsv, np.array(lo), np.array(hi)))
        cmask = cv2.morphologyEx(cmask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        cnts, _ = cv2.findContours(cmask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        matched_regions = 0
        for cnt in cnts:
            area = cv2.contourArea(cnt)
            if area < 50 or area > area_total * 0.15:
                continue
            matched_regions += 1
            if len(colour_annotations) < 40:
                x, y, bw, bh = cv2.boundingRect(cnt)
                roi_bgr = upright[y : y + bh, x : x + bw]
                roi_hsv = hsv[y : y + bh, x : x + bw]
                mean_bgr = tuple(float(v) for v in np.mean(roi_bgr.reshape(-1, 3), axis=0))
                mean_hsv = tuple(float(v) for v in np.mean(roi_hsv.reshape(-1, 3), axis=0))
                colour_annotations.append(
                    {
                        "colour_group": cname,
                        "bbox": {"x": int(x), "y": int(y), "w": int(bw), "h": int(bh)},
                        "area_px": int(area),
                        "hex": _bgr_to_hex(mean_bgr),
                        "hsv": {"h": round(mean_hsv[0], 1), "s": round(mean_hsv[1], 1), "v": round(mean_hsv[2], 1)},
                    }
                )
        colour_summary[cname] = matched_regions

    total_chromatic_regions = sum(colour_summary.values())

    # 4. Diagonal / path markings inside matrix_bbox (HoughLinesP for non-orthogonal segments)
    diagonal_markings: list[dict] = []
    if matrix_bbox:
        bx, by, bw, bh = matrix_bbox["x"], matrix_bbox["y"], matrix_bbox["w"], matrix_bbox["h"]
        roi_hsv = hsv[by : by + bh, bx : bx + bw]
        # Detect coloured (red/blue/purple) diagonal strokes first
        red1 = cv2.inRange(roi_hsv, np.array([0, 75, 70]), np.array([15, 255, 255]))
        red2 = cv2.inRange(roi_hsv, np.array([165, 75, 70]), np.array([179, 255, 255]))
        blue_m = cv2.inRange(roi_hsv, np.array([90, 55, 70]), np.array([135, 255, 255]))
        stroke_mask = cv2.bitwise_or(cv2.bitwise_or(red1, red2), blue_m)
        min_len = max(35, int(min(bw, bh) * 0.10))
        lines = cv2.HoughLinesP(stroke_mask, 1, np.pi / 180.0, threshold=30, minLineLength=min_len, maxLineGap=14)
        if lines is not None:
            for ln in lines[:30]:
                x1, y1, x2, y2 = [int(v) for v in ln[0]]
                angle = abs(math.degrees(math.atan2(y2 - y1, x2 - x1)))
                if 18.0 <= angle <= 72.0 or 108.0 <= angle <= 162.0:
                    length = round(math.hypot(x2 - x1, y2 - y1), 1)
                    diagonal_markings.append(
                        {
                            "x1": bx + x1,
                            "y1": by + y1,
                            "x2": bx + x2,
                            "y2": by + y2,
                            "angle_deg": round(angle, 1),
                            "length_px": length,
                            "source": "coloured_stroke_hough",
                        }
                    )

    # 5. External margin labels outside matrix_bbox
    external_labels: list[dict] = []
    if matrix_bbox:
        bx, by, bw, bh = matrix_bbox["x"], matrix_bbox["y"], matrix_bbox["w"], matrix_bbox["h"]
        margin_mask = np.zeros_like(inv)
        margin_mask[: max(0, by - 4), :] = inv[: max(0, by - 4), :]
        margin_mask[min(h, by + bh + 4) :, :] = inv[min(h, by + bh + 4) :, :]
        margin_mask[:, : max(0, bx - 4)] = inv[:, : max(0, bx - 4)]
        margin_mask[:, min(w, bx + bw + 4) :] = inv[:, min(w, bx + bw + 4) :]
        ext_cnts, _ = cv2.findContours(
            cv2.dilate(margin_mask, np.ones((5, 5), np.uint8), iterations=1),
            cv2.RETR_EXTERNAL,
            cv2.CHAIN_APPROX_SIMPLE,
        )
        for cnt in ext_cnts:
            x, y, cw, ch = cv2.boundingRect(cnt)
            if 12 <= cw <= w * 0.25 and 10 <= ch <= h * 0.12 and cw * ch >= 150:
                if len(external_labels) < 30:
                    external_labels.append({"bbox": {"x": int(x), "y": int(y), "w": int(cw), "h": int(ch)}})

    # 6. Build annotated overlay image showing detected matrix bbox, yellow bands, colours, and diagonals
    overlay = upright.copy()
    if matrix_bbox:
        cv2.rectangle(
            overlay,
            (matrix_bbox["x"], matrix_bbox["y"]),
            (matrix_bbox["x"] + matrix_bbox["w"], matrix_bbox["y"] + matrix_bbox["h"]),
            (128, 74, 69),  # Indigo #454A80 in BGR
            3,
        )
    for yb in yellow_bands:
        b = yb["bbox"]
        cv2.rectangle(overlay, (b["x"], b["y"]), (b["x"] + b["w"], b["y"] + b["h"]), (0, 200, 220), 2)
    for ca in colour_annotations[:25]:
        b = ca["bbox"]
        cv2.rectangle(overlay, (b["x"], b["y"]), (b["x"] + b["w"], b["y"] + b["h"]), (53, 104, 185), 2)
    for dm in diagonal_markings[:20]:
        cv2.line(overlay, (dm["x1"], dm["y1"]), (dm["x2"], dm["y2"]), (40, 40, 220), 2)

    return {
        "has_matrix": has_matrix,
        "matrix_bbox": matrix_bbox,
        "detected_rows": detected_rows,
        "detected_cols": detected_cols,
        "h_line_count": h_line_count,
        "v_line_count": v_line_count,
        "grid_line_density": round(grid_line_density, 5),
        "yellow_pixel_ratio": round(yellow_ratio, 5),
        "yellow_bands": yellow_bands,
        "highlighted_cells": highlighted_cells[:50],
        "colour_annotations": colour_annotations,
        "colour_summary": colour_summary,
        "total_chromatic_regions": total_chromatic_regions,
        "diagonal_markings": diagonal_markings,
        "external_labels": external_labels,
        "overlay_bgr": overlay,
    }


def _classify_reference_page(
    upright: np.ndarray,
    header_text: str,
    visual: dict,
    pdf_page_index: int,
) -> tuple[str, str | None, dict]:
    """Classify page type and matrix layout using measurable visual + sampled text cues.

    Returns (page_classification, layout_classification_or_none, evidence_dict).
    """
    h, w = upright.shape[:2]
    # Sample center strip OCR lightly to distinguish prose/poem vs numeric vs coordinate vs character grids
    sample_crop = upright[int(h * 0.15) : int(h * 0.65), int(w * 0.12) : int(w * 0.88)]
    sample_text = ""
    try:
        scale = min(1.0, 900.0 / max(sample_crop.shape[:2]))
        sc = cv2.resize(
            sample_crop,
            (max(1, int(sample_crop.shape[1] * scale)), max(1, int(sample_crop.shape[0] * scale))),
            interpolation=cv2.INTER_AREA,
        )
        sample_text = pytesseract.image_to_string(
            Image.fromarray(cv2.cvtColor(sc, cv2.COLOR_BGR2RGB)),
            lang="kan+eng",
            config="--psm 6",
        ).strip()
    except Exception:  # noqa: BLE001
        pass

    combined = f"{header_text}\n{sample_text}"
    kannada_chars = sum(1 for ch in combined if "\u0C80" <= ch <= "\u0CFF")
    ascii_digits = sum(1 for ch in combined if ch.isdigit())
    coord_pairs = len(_COORD_PAIR_RE.findall(combined))
    verse_markers = len(_VERSE_MARKER_RE.findall(combined))

    has_matrix = visual["has_matrix"]
    has_yellow_bands = len(visual["yellow_bands"]) >= 2
    has_diagonals = len(visual["diagonal_markings"]) >= 2
    chromatic = visual["total_chromatic_regions"]
    highlights = len(visual["highlighted_cells"])

    evidence = {
        "header_snippet": header_text[:200],
        "kannada_char_count": kannada_chars,
        "digit_count": ascii_digits,
        "coord_pair_count": coord_pairs,
        "verse_marker_count": verse_markers,
        "h_line_count": visual["h_line_count"],
        "v_line_count": visual["v_line_count"],
        "yellow_band_count": len(visual["yellow_bands"]),
        "highlighted_cell_count": highlights,
        "chromatic_region_count": chromatic,
        "diagonal_line_count": len(visual["diagonal_markings"]),
    }

    # 1. Symbol-to-number table (e.g. 64 ಸಂಖ್ಯೆಗಳಲ್ಲಿ ಅಕ್ಷರಗಳು)
    if ("64" in header_text and ("ಸಂಖ್ಯೆ" in header_text or "ಅಕ್ಷರ" in header_text)) or (
        pdf_page_index == 1 and not has_yellow_bands and visual["v_line_count"] <= 10 and ascii_digits >= 20
    ):
        return "SYMBOL_TABLE_PAGE", None, evidence

    # 2. Poem / verse text pages (no dense grid, no yellow boundary bands, high Kannada prose density)
    if (
        not has_matrix
        and not has_yellow_bands
        and visual["yellow_pixel_ratio"] < 0.008
        and highlights <= 2
        and (kannada_chars >= 220 or (kannada_chars >= 120 and verse_markers >= 1))
    ):
        if verse_markers >= 1 or kannada_chars >= 400 or "ಪಾಹುಡ" in combined or "ಶ್ಲೋಕ" in combined or "ಕಾವ್ಯ" in combined:
            return "POEM_PAGE", None, evidence
        return "EXPLANATORY_TEXT_PAGE", None, evidence

    # 3. Matrix / Diagram / Columnar pages
    if has_matrix or visual["grid_line_density"] > 0.015 or has_yellow_bands or highlights >= 3:
        # Check Bandha coloured diagram page
        if "ಬಂಧ" in header_text or (has_yellow_bands and chromatic >= 8 and (has_diagonals or chromatic >= 14)):
            return "BANDHA_DIAGRAM_PAGE", "COLOURED_BANDHA_GRID", evidence
        # Check Reordered coordinate & composition mapping spread
        if (
            "ಕ್ರಮಬದ್ಧತೆ" in header_text
            or "ಸಂಯೋಜನೆ" in header_text
            or "Mapping" in header_text
            or (coord_pairs >= 5 and highlights >= 3)
        ):
            return "REORDERED_MAPPING_PAGE", "REORDERED_MAPPING_GRID", evidence
        # Check Coordinate + Letter spread
        if "ಮ್ಯಾಟ್ರಿಕ್ಸ್" in header_text or coord_pairs >= 6:
            return "COORDINATE_MATRIX_PAGE", "COORDINATE_LETTER_GRID", evidence
        # Check Tall columnar arrangement (narrow multi-column character sheet)
        if not has_yellow_bands and visual["matrix_bbox"]:
            mb = visual["matrix_bbox"]
            if mb["h"] > mb["w"] * 1.25 and (highlights >= 3 or chromatic >= 4):
                return "COLUMNAR_ARRANGEMENT_PAGE", "COLUMNAR_ARRANGEMENT", evidence
        # Numerical vs Character Cakra grid
        if "ಸಂಖ್ಯೆಗಳು" in header_text or (ascii_digits > kannada_chars * 1.6 and ascii_digits >= 25):
            return "NUMERICAL_MATRIX_PAGE", "STANDARD_NUMERICAL_GRID", evidence
        if "ಅಕ್ಷರ" in header_text or kannada_chars >= 15:
            return "CHARACTER_MATRIX_PAGE", "STANDARD_CHARACTER_GRID", evidence
        return "MIXED_CONTENT_PAGE", "MIXED_OR_AMBIGUOUS", evidence

    if kannada_chars >= 20:
        return "EXPLANATORY_TEXT_PAGE", None, evidence
    return "UNKNOWN", None, evidence


def ingest_reference_pdf(
    db: Session,
    pdf_path: str,
    *,
    canonical_filename: str | None = None,
    source_alias: str | None = None,
    render_dpi: int = 150,
    max_pages: int | None = None,
    provenance_notes: str | None = None,
) -> ReferenceDocument:
    """Ingest a supplied reference PDF unchanged into MinIO, inventory all pages,
    extract visual features, and populate the MatrixExemplar registry.

    Idempotent by SHA-256: if already ingested with all pages present, returns the existing record.
    """
    if not os.path.exists(pdf_path):
        raise FileNotFoundError(f"Reference PDF not found at {pdf_path}")

    with open(pdf_path, "rb") as f:
        pdf_bytes = f.read()

    sha256 = hashlib.sha256(pdf_bytes).hexdigest()
    existing_doc = db.query(ReferenceDocument).filter(ReferenceDocument.sha256 == sha256).first()
    if existing_doc is not None:
        existing_pages = (
            db.query(ReferenceDocumentPage)
            .filter(ReferenceDocumentPage.reference_document_id == existing_doc.id)
            .count()
        )
        if existing_pages == existing_doc.page_count and existing_pages > 0:
            logger.info("reference_pdf_already_ingested", id=existing_doc.id, pages=existing_pages)
            return existing_doc

    settings = get_settings()
    storage = get_storage()
    storage.ensure_buckets()

    filename = canonical_filename or os.path.basename(pdf_path)
    orig_key = f"reference/{sha256}/{filename}"
    orig_uri = f"s3://{settings.minio_bucket_originals}/{orig_key}"
    if not storage.exists(orig_uri):
        storage.put_bytes(
            bucket=settings.minio_bucket_originals,
            key=orig_key,
            data=pdf_bytes,
            content_type="application/pdf",
            immutable=True,
        )

    pdf_doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    total_pages = len(pdf_doc)
    pages_to_process = min(total_pages, max_pages) if max_pages else total_pages

    # Ensure linked Stage 1 Project & Artifact exist for full Stages 1–4 continuity
    project = db.query(Project).filter(Project.name == "Siri Bhoovalaya Reference Corpus").first()
    if project is None:
        project = Project(
            id=str(uuid.uuid4()),
            owner_id="system-stage4",
            name="Siri Bhoovalaya Reference Corpus",
            description="Project holding original user-supplied Siri Bhoovalaya reference documents.",
        )
        db.add(project)
        db.flush()

    artifact = db.query(Artifact).filter(Artifact.sha256 == sha256).first()
    if artifact is None:
        artifact = Artifact(
            id=str(uuid.uuid4()),
            project_id=project.id,
            filename=filename,
            sha256=sha256,
            mime_type="application/pdf",
            file_size=len(pdf_bytes),
            storage_uri=orig_uri,
            source_edition="User-supplied 69-page Siri Bhoovalaya PDF reference",
            source_notes=provenance_notes or "Original preserved unchanged in MinIO sb-originals.",
            page_count=total_pages,
            status="INGESTED",
        )
        db.add(artifact)
        db.flush()

    if existing_doc is None:
        ref_doc = ReferenceDocument(
            id=str(uuid.uuid4()),
            artifact_id=artifact.id,
            filename=filename,
            source_alias=source_alias,
            sha256=sha256,
            mime_type="application/pdf",
            file_size=len(pdf_bytes),
            page_count=total_pages,
            storage_uri=orig_uri,
            provenance_json={
                "source_path": pdf_path,
                "canonical_filename": filename,
                "source_alias": source_alias,
                "render_dpi": render_dpi,
                "notes": provenance_notes
                or "Primary operational reference for displayed matrix forms and supplied Kannada verse; interpretations require independent review.",
            },
            status="PROCESSING",
        )
        db.add(ref_doc)
        db.flush()
    else:
        ref_doc = existing_doc

    enqueue_graph_projection(
        db=db,
        entity_type="ReferenceDocument",
        entity_id=ref_doc.id,
        operation="S4_UPSERT_REF_DOC",
        payload={
            "id": ref_doc.id,
            "filename": ref_doc.filename,
            "sha256": ref_doc.sha256,
            "page_count": ref_doc.page_count,
            "storage_uri": ref_doc.storage_uri,
            "artifact_id": artifact.id,
        },
    )

    zoom = render_dpi / 72.0
    mat = fitz.Matrix(zoom, zoom)

    for idx in range(1, pages_to_process + 1):
        existing_rp = (
            db.query(ReferenceDocumentPage)
            .filter(
                ReferenceDocumentPage.reference_document_id == ref_doc.id,
                ReferenceDocumentPage.pdf_page_index == idx,
            )
            .first()
        )
        if existing_rp is not None:
            continue

        page_obj = pdf_doc[idx - 1]
        pix = page_obj.get_pixmap(matrix=mat, alpha=False)
        rgb = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)

        # Save original rendered PNG & thumbnail
        orig_img_key = f"reference/{ref_doc.id}/pages/p{idx:03d}_original.png"
        thumb_key = f"reference/{ref_doc.id}/pages/p{idx:03d}_thumb.jpg"
        orig_img_stored = storage.put_bytes(
            settings.minio_bucket_derived, orig_img_key, _encode_png(bgr), content_type="image/png"
        )
        thumb_stored = storage.put_bytes(
            settings.minio_bucket_derived, thumb_key, _encode_jpeg_thumb(bgr), content_type="image/jpeg"
        )

        # Orientation detection & reversible transform
        upright, rot_cw, orient_tx = _detect_orientation_and_upright(bgr)
        proc_key = f"reference/{ref_doc.id}/pages/p{idx:03d}_processed.png"
        proc_stored = storage.put_bytes(
            settings.minio_bucket_derived, proc_key, _encode_png(upright), content_type="image/png"
        )

        quality = _assess_quality(upright)
        printed_no, printed_status, header_text = _extract_printed_page_number_and_header(upright)
        visual = _detect_grid_and_visual_annotations(upright)
        page_class, layout_class, class_evidence = _classify_reference_page(
            upright, header_text, visual, idx
        )

        overlay_key = f"reference/{ref_doc.id}/pages/p{idx:03d}_overlay.png"
        overlay_stored = storage.put_bytes(
            settings.minio_bucket_derived,
            overlay_key,
            _encode_png(visual["overlay_bgr"]),
            content_type="image/png",
        )

        # Linked Stage 1 Page row for interoperability with Stages 1–3
        s1_page = (
            db.query(Page)
            .filter(Page.artifact_id == artifact.id, Page.page_number == idx)
            .first()
        )
        if s1_page is None:
            s1_page = Page(
                id=str(uuid.uuid4()),
                artifact_id=artifact.id,
                page_number=idx,
                original_uri=orig_img_stored.uri,
                processed_uri=proc_stored.uri,
                thumbnail_uri=thumb_stored.uri,
                derived_uris_json={"overlay": overlay_stored.uri},
                width=int(pix.width),
                height=int(pix.height),
                render_dpi=render_dpi,
                page_category=page_class,
                quality_json=quality,
                transforms_json=[orient_tx],
                status="RENDERED",
            )
            db.add(s1_page)
            db.flush()

        visible_features = {
            "has_matrix": visual["has_matrix"],
            "has_poem_text": page_class in ("POEM_PAGE", "EXPLANATORY_TEXT_PAGE"),
            "has_diagrams": page_class in ("BANDHA_DIAGRAM_PAGE", "COLUMNAR_ARRANGEMENT_PAGE"),
            "has_annotations": bool(visual["colour_annotations"] or visual["highlighted_cells"] or visual["external_labels"]),
            "has_colour_markings": visual["total_chromatic_regions"] > 0,
            "has_numbered_boundaries": len(visual["yellow_bands"]) >= 2,
            "has_external_labels": len(visual["external_labels"]) > 0,
            "has_diagonal_lines": len(visual["diagonal_markings"]) > 0,
            "has_highlighted_cells": len(visual["highlighted_cells"]) > 0,
            "colour_summary": visual["colour_summary"],
            "classification_evidence": class_evidence,
        }

        ref_page = ReferenceDocumentPage(
            id=str(uuid.uuid4()),
            reference_document_id=ref_doc.id,
            page_id=s1_page.id,
            pdf_page_index=idx,
            printed_page_number=printed_no,
            printed_page_number_status=printed_status,
            page_classification=page_class,
            orientation_degrees=rot_cw,
            width=int(upright.shape[1]),
            height=int(upright.shape[0]),
            original_image_uri=orig_img_stored.uri,
            processed_image_uri=proc_stored.uri,
            thumbnail_uri=thumb_stored.uri,
            overlay_image_uri=overlay_stored.uri,
            quality_json=quality,
            visible_features_json=visible_features,
            transforms_json=[orient_tx],
            ocr_status="HEADER_SAMPLED",
            review_status="UNREVIEWED",
            processing_history_json=[
                {
                    "step": "stage4_pdf_ingest",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "dpi": render_dpi,
                    "classification": page_class,
                }
            ],
        )
        db.add(ref_page)
        db.flush()

        enqueue_graph_projection(
            db=db,
            entity_type="ReferenceDocumentPage",
            entity_id=ref_page.id,
            operation="S4_UPSERT_REF_PAGE",
            payload={
                "id": ref_page.id,
                "reference_document_id": ref_doc.id,
                "pdf_page_index": idx,
                "printed_page_number": printed_no,
                "page_classification": page_class,
                "orientation_degrees": rot_cw,
                "review_status": "UNREVIEWED",
            },
        )

        # Create MatrixExemplar + features + unresolved visual annotations for matrix/diagram pages
        if layout_class is not None:
            crop_uri = None
            if visual["matrix_bbox"]:
                mb = visual["matrix_bbox"]
                crop = upright[mb["y"] : mb["y"] + mb["h"], mb["x"] : mb["x"] + mb["w"]]
                if crop.size > 0:
                    crop_key = f"reference/{ref_doc.id}/exemplars/p{idx:03d}_crop.png"
                    crop_uri = storage.put_bytes(
                        settings.minio_bucket_derived, crop_key, _encode_png(crop), content_type="image/png"
                    ).uri

            unresolved_qs = [
                "Exact grid dimensions (e.g., whether 27x27 interior cells plus outer numbering bands) require human verification.",
            ]
            if visual["yellow_bands"]:
                unresolved_qs.append(
                    "Observed yellow boundary bands require source-backed verification of numbering direction and start/end labels."
                )
            if visual["highlighted_cells"]:
                unresolved_qs.append(
                    "Meaning of yellow-highlighted interior cells is unresolved; do not assume starting position or key without documented evidence."
                )
            if visual["colour_annotations"]:
                unresolved_qs.append(
                    "Meaning of coloured edge/interior cells (red/orange/green/blue/purple) is unresolved across pages."
                )
            if visual["diagonal_markings"]:
                unresolved_qs.append(
                    "Observed diagonal stroke markings require specialist review to confirm whether they represent a documented Bandha traversal."
                )
            if visual["external_labels"]:
                unresolved_qs.append(
                    "External marginal labels (e.g., ordinal indicators or legend boxes) require human transcription and provenance confirmation."
                )

            exemplar = MatrixExemplar(
                id=str(uuid.uuid4()),
                reference_document_id=ref_doc.id,
                reference_page_id=ref_page.id,
                pdf_page_index=idx,
                printed_page_number=printed_no,
                page_image_uri=orig_img_stored.uri,
                processed_crop_uri=crop_uri or proc_stored.uri,
                overlay_uri=overlay_stored.uri,
                matrix_bbox_json=visual["matrix_bbox"],
                verified_rows=None,  # NEVER auto-verify without human review
                verified_cols=None,
                detected_rows=visual["detected_rows"],
                detected_cols=visual["detected_cols"],
                coordinate_system="ONE_BASED",
                source_numbering_convention="UNVERIFIED_VISUAL_OBSERVATION",
                row_labels_json=[],
                col_labels_json=[],
                boundary_markings_json={
                    "yellow_bands": visual["yellow_bands"],
                    "yellow_pixel_ratio": visual["yellow_pixel_ratio"],
                },
                colour_annotations_json=visual["colour_annotations"],
                highlighted_positions_json=visual["highlighted_cells"],
                diagonal_markings_json=visual["diagonal_markings"],
                external_labels_json=visual["external_labels"],
                layout_classification=layout_class,
                observed_features_json={
                    "h_line_count": visual["h_line_count"],
                    "v_line_count": visual["v_line_count"],
                    "grid_line_density": visual["grid_line_density"],
                    "colour_summary": visual["colour_summary"],
                    "header_snippet": header_text[:200],
                    "orientation_correction_cw": rot_cw,
                },
                documented_rules_json=[],
                inferred_unverified_rules_json=[
                    {
                        "note": f"Automated visual classification suggested {layout_class} from line/colour/header signals.",
                        "status": "INFERRED_UNVERIFIED",
                    }
                ],
                unresolved_questions_json=unresolved_qs,
                review_status="AWAITING_REVIEW",
                version=1,
            )
            db.add(exemplar)
            db.flush()

            # Structured MatrixExemplarFeature rows
            features_to_add = [
                (
                    "GEOMETRY",
                    "detected_grid_lines",
                    {
                        "h_lines": visual["h_line_count"],
                        "v_lines": visual["v_line_count"],
                        "detected_rows": visual["detected_rows"],
                        "detected_cols": visual["detected_cols"],
                        "grid_line_density": visual["grid_line_density"],
                    },
                    visual["matrix_bbox"],
                ),
                (
                    "BOUNDARY",
                    "yellow_boundary_bands",
                    {"band_count": len(visual["yellow_bands"]), "yellow_pixel_ratio": visual["yellow_pixel_ratio"]},
                    None,
                ),
                (
                    "COLOUR_REGION",
                    "chromatic_distribution",
                    visual["colour_summary"],
                    None,
                ),
                (
                    "DIAGONAL_LINE",
                    "detected_diagonals",
                    {"count": len(visual["diagonal_markings"])},
                    visual["matrix_bbox"],
                ),
                (
                    "EXTERNAL_LABEL",
                    "margin_labels",
                    {"count": len(visual["external_labels"])},
                    None,
                ),
            ]
            for cat, key, val, ebbox in features_to_add:
                db.add(
                    MatrixExemplarFeature(
                        id=str(uuid.uuid4()),
                        exemplar_id=exemplar.id,
                        feature_category=cat,
                        feature_key=key,
                        feature_value_json=val,
                        confidence=None,
                        evidence_bbox_json=ebbox,
                        interpretation_status="VISUAL_OBSERVATION_ONLY",
                    )
                )

            # Structured MatrixAnnotation rows (all explicitly UNRESOLVED until human/source confirmation)
            for yb in visual["yellow_bands"][:8]:
                db.add(
                    MatrixAnnotation(
                        id=str(uuid.uuid4()),
                        exemplar_id=exemplar.id,
                        annotation_type="YELLOW_BOUNDARY_BAND",
                        location_json={"boundary": yb["boundary"]},
                        bbox_json=yb["bbox"],
                        approximate_colour_hex=yb["hex"],
                        colour_hsv_json=yb["hsv"],
                        associated_boundary=yb["boundary"],
                        pixel_evidence_json={"area_px": yb["area_px"]},
                        detection_confidence=0.85,
                        interpretation_status="UNRESOLVED",
                    )
                )
            for hc in visual["highlighted_cells"][:15]:
                db.add(
                    MatrixAnnotation(
                        id=str(uuid.uuid4()),
                        exemplar_id=exemplar.id,
                        annotation_type="HIGHLIGHTED_CELL",
                        location_json={"relative_to": "upright_page"},
                        bbox_json=hc["bbox"],
                        approximate_colour_hex=hc["hex"],
                        colour_hsv_json=hc["hsv"],
                        pixel_evidence_json={"area_px": hc["area_px"]},
                        detection_confidence=0.75,
                        interpretation_status="UNRESOLVED",
                    )
                )
            for ca in visual["colour_annotations"][:20]:
                db.add(
                    MatrixAnnotation(
                        id=str(uuid.uuid4()),
                        exemplar_id=exemplar.id,
                        annotation_type="COLOURED_EDGE_CELL",
                        location_json={"colour_group": ca["colour_group"]},
                        bbox_json=ca["bbox"],
                        approximate_colour_hex=ca["hex"],
                        colour_hsv_json=ca["hsv"],
                        pixel_evidence_json={"area_px": ca["area_px"]},
                        detection_confidence=0.75,
                        interpretation_status="UNRESOLVED",
                    )
                )
            for dm in visual["diagonal_markings"][:12]:
                db.add(
                    MatrixAnnotation(
                        id=str(uuid.uuid4()),
                        exemplar_id=exemplar.id,
                        annotation_type="DIAGONAL_LINE",
                        location_json={"x1": dm["x1"], "y1": dm["y1"], "x2": dm["x2"], "y2": dm["y2"], "angle_deg": dm["angle_deg"]},
                        bbox_json={
                            "x": min(dm["x1"], dm["x2"]),
                            "y": min(dm["y1"], dm["y2"]),
                            "w": abs(dm["x2"] - dm["x1"]),
                            "h": abs(dm["y2"] - dm["y1"]),
                        },
                        pixel_evidence_json={"length_px": dm["length_px"], "source": dm["source"]},
                        detection_confidence=0.70,
                        interpretation_status="UNRESOLVED",
                    )
                )

            enqueue_graph_projection(
                db=db,
                entity_type="MatrixExemplar",
                entity_id=exemplar.id,
                operation="S4_UPSERT_EXEMPLAR",
                payload={
                    "id": exemplar.id,
                    "reference_page_id": ref_page.id,
                    "pdf_page_index": idx,
                    "layout_classification": layout_class,
                    "review_status": "AWAITING_REVIEW",
                    "detected_rows": visual["detected_rows"],
                    "detected_cols": visual["detected_cols"],
                    "verified_rows": None,
                    "verified_cols": None,
                },
            )

        # Commit periodically every 10 pages so partial progress isn't lost on large PDFs
        if idx % 10 == 0:
            db.commit()

    pdf_doc.close()
    ref_doc.status = "INGESTED"
    artifact.status = "INGESTED"
    db.commit()
    db.refresh(ref_doc)
    logger.info(
        "reference_pdf_ingested",
        ref_doc_id=ref_doc.id,
        filename=ref_doc.filename,
        sha256=ref_doc.sha256,
        pages_processed=pages_to_process,
        total_pages=total_pages,
    )
    return ref_doc


def review_matrix_exemplar(
    db: Session,
    exemplar_id: str,
    *,
    reviewer_id: str,
    review_status: str,
    reviewer_notes: str | None = None,
    verified_rows: int | None = None,
    verified_cols: int | None = None,
    layout_classification: str | None = None,
    printed_page_number: str | None = None,
    source_numbering_convention: str | None = None,
    documented_rules: list[dict] | None = None,
    annotation_updates: list[dict] | None = None,
) -> MatrixExemplar:
    """Record human review of a MatrixExemplar while preserving immutable version history."""
    ex = db.query(MatrixExemplar).filter(MatrixExemplar.id == exemplar_id).first()
    if ex is None:
        raise LookupError("MatrixExemplar not found.")

    old_snapshot = {
        "version": ex.version,
        "review_status": ex.review_status,
        "verified_rows": ex.verified_rows,
        "verified_cols": ex.verified_cols,
        "layout_classification": ex.layout_classification,
        "printed_page_number": ex.printed_page_number,
        "reviewer_notes": ex.reviewer_notes,
        "documented_rules_json": ex.documented_rules_json,
    }

    ex.review_status = review_status
    if reviewer_notes is not None:
        ex.reviewer_notes = reviewer_notes
    if verified_rows is not None:
        ex.verified_rows = verified_rows
    if verified_cols is not None:
        ex.verified_cols = verified_cols
    if layout_classification is not None:
        ex.layout_classification = layout_classification
    if printed_page_number is not None:
        ex.printed_page_number = printed_page_number
        rp = db.query(ReferenceDocumentPage).filter(ReferenceDocumentPage.id == ex.reference_page_id).first()
        if rp:
            rp.printed_page_number = printed_page_number
            rp.printed_page_number_status = "VERIFIED_HUMAN"
    if source_numbering_convention is not None:
        ex.source_numbering_convention = source_numbering_convention
    if documented_rules is not None:
        ex.documented_rules_json = documented_rules
    ex.version = int(ex.version) + 1
    ex.updated_at = datetime.now(timezone.utc)

    if annotation_updates:
        for upd in annotation_updates:
            ann = (
                db.query(MatrixAnnotation)
                .filter(MatrixAnnotation.id == upd.get("annotation_id"), MatrixAnnotation.exemplar_id == ex.id)
                .first()
            )
            if ann:
                if "human_interpretation" in upd:
                    ann.human_interpretation = upd["human_interpretation"]
                if "source_explanation" in upd:
                    ann.source_explanation = upd["source_explanation"]
                if "interpretation_status" in upd:
                    ann.interpretation_status = upd["interpretation_status"]

    new_snapshot = {
        "version": ex.version,
        "review_status": ex.review_status,
        "verified_rows": ex.verified_rows,
        "verified_cols": ex.verified_cols,
        "layout_classification": ex.layout_classification,
        "printed_page_number": ex.printed_page_number,
        "reviewer_notes": ex.reviewer_notes,
        "documented_rules_json": ex.documented_rules_json,
    }
    db.add(
        ReviewEvent(
            id=str(uuid.uuid4()),
            entity_type="MatrixExemplar",
            entity_id=ex.id,
            old_json=old_snapshot,
            new_json=new_snapshot,
            reviewer_id=reviewer_id,
            reason=reviewer_notes or f"MatrixExemplar reviewed -> {review_status}",
        )
    )
    enqueue_graph_projection(
        db=db,
        entity_type="MatrixExemplar",
        entity_id=ex.id,
        operation="S4_UPSERT_EXEMPLAR",
        payload={
            "id": ex.id,
            "reference_page_id": ex.reference_page_id,
            "pdf_page_index": ex.pdf_page_index,
            "layout_classification": ex.layout_classification,
            "review_status": ex.review_status,
            "detected_rows": ex.detected_rows,
            "detected_cols": ex.detected_cols,
            "verified_rows": ex.verified_rows,
            "verified_cols": ex.verified_cols,
            "linked_matrix_id": ex.linked_matrix_id,
        },
    )
    db.commit()
    db.refresh(ex)
    return ex


def compare_matrix_to_exemplars(
    db: Session,
    *,
    target_exemplar_id: str | None = None,
    rows: int | None = None,
    cols: int | None = None,
    has_yellow_boundaries: bool = False,
    has_highlights: bool = False,
    has_colour_markings: bool = False,
    has_diagonals: bool = False,
    top_k: int = 5,
) -> dict:
    """Compare a matrix or exemplar layout against the PDF MatrixExemplar registry.

    Reports per-dimension similarity, differences, and uncertain features.
    NEVER auto-assigns a matrix type without human confirmation.
    """
    target = None
    if target_exemplar_id:
        target = db.query(MatrixExemplar).filter(MatrixExemplar.id == target_exemplar_id).first()
        if target:
            rows = rows or target.verified_rows or target.detected_rows
            cols = cols or target.verified_cols or target.detected_cols
            has_yellow_boundaries = len((target.boundary_markings_json or {}).get("yellow_bands", [])) >= 2
            has_highlights = len(target.highlighted_positions_json or []) > 0
            has_colour_markings = len(target.colour_annotations_json or []) > 0
            has_diagonals = len(target.diagonal_markings_json or []) > 0

    candidates = db.query(MatrixExemplar).order_by(MatrixExemplar.pdf_page_index.asc()).all()
    scored: list[dict] = []
    for ex in candidates:
        if target and ex.id == target.id:
            continue
        ex_rows = ex.verified_rows or ex.detected_rows
        ex_cols = ex.verified_cols or ex.detected_cols
        ex_yellow = len((ex.boundary_markings_json or {}).get("yellow_bands", [])) >= 2
        ex_hl = len(ex.highlighted_positions_json or []) > 0
        ex_col = len(ex.colour_annotations_json or []) > 0
        ex_diag = len(ex.diagonal_markings_json or []) > 0

        # Separate explainable similarity dimensions
        geom_sim = 0.0
        if rows and cols and ex_rows and ex_cols:
            r_diff = abs(rows - ex_rows) / max(rows, ex_rows, 1)
            c_diff = abs(cols - ex_cols) / max(cols, ex_cols, 1)
            geom_sim = round(max(0.0, 1.0 - (r_diff + c_diff) / 2.0), 3)

        boundary_sim = 1.0 if (has_yellow_boundaries == ex_yellow) else 0.0
        highlight_sim = 1.0 if (has_highlights == ex_hl) else 0.0
        colour_sim = 1.0 if (has_colour_markings == ex_col) else 0.0
        diag_sim = 1.0 if (has_diagonals == ex_diag) else 0.0

        differences: list[str] = []
        if has_yellow_boundaries != ex_yellow:
            differences.append("Yellow boundary band presence differs")
        if has_highlights != ex_hl:
            differences.append("Highlighted cell presence differs")
        if has_colour_markings != ex_col:
            differences.append("Chromatic cell annotation presence differs")
        if has_diagonals != ex_diag:
            differences.append("Diagonal marking presence differs")
        if rows and ex_rows and rows != ex_rows:
            differences.append(f"Row count differs (target={rows}, exemplar={ex_rows})")

        overall_visual_score = round(
            0.30 * geom_sim + 0.20 * boundary_sim + 0.15 * highlight_sim + 0.20 * colour_sim + 0.15 * diag_sim,
            3,
        )
        scored.append(
            {
                "exemplar_id": ex.id,
                "pdf_page_index": ex.pdf_page_index,
                "printed_page_number": ex.printed_page_number,
                "layout_classification": ex.layout_classification,
                "review_status": ex.review_status,
                "overall_visual_similarity": overall_visual_score,
                "dimensions": {
                    "geometry_similarity": geom_sim,
                    "boundary_layout_match": boundary_sim,
                    "highlighted_positions_match": highlight_sim,
                    "colour_distribution_match": colour_sim,
                    "diagonal_marking_match": diag_sim,
                },
                "differences": differences,
                "uncertain_features": ex.unresolved_questions_json or [],
            }
        )

    scored.sort(key=lambda item: item["overall_visual_similarity"], reverse=True)
    top = scored[:top_k]
    return {
        "target_exemplar_id": target_exemplar_id,
        "closest_exemplar": top[0] if top else None,
        "candidates": top,
        "confirmation_required": True,
        "policy_note": "Visual exemplar similarity never automatically establishes matrix type or decoding semantics without human review.",
    }
