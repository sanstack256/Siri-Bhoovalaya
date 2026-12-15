"""Hybrid spatial perception and matrix reconstruction engine.

CRITICAL DESIGN PRINCIPLE:
Does NOT assume that matrices contain printed internal grid lines, and does NOT force every
matrix into 27x27 or equal-width/equal-height cell divisions.

Reconstructs matrices through a 4-stage hybrid pipeline:
  A. Overall matrix region detection (yellow boundary frame + printed grid contour + glyph-alignment hull)
  B. Color-aware, line-suppressed glyph/symbol connected-component & cluster detection
  C. Robust 1D/2D row & column reconstruction from glyph distributions fused with printed lines when present
  D. Local adaptive cell boundaries with a glyph-non-clipping guarantee & exact 3x3 coordinate reversibility
"""

from dataclasses import asdict, dataclass, field
from typing import Any

import cv2
import numpy as np

from siri_bhoovalaya.logging_config import get_logger
from siri_bhoovalaya.services.image_pipeline import CoordinateMapper, encode_png

logger = get_logger(__name__)


@dataclass
class DetectedGlyph:
    x: int
    y: int
    w: int
    h: int
    cx: float
    cy: float
    area: int
    component_count: int = 1
    overlap_warning: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ReconstructedCell:
    row_number: int  # 1-based human-facing coordinate
    column_number: int  # 1-based human-facing coordinate
    row_index: int  # 0-based internal coordinate
    column_index: int  # 0-based internal coordinate
    bbox_rectified: dict[str, int]
    polygon_rectified: list[list[float]]
    bbox_original: dict[str, float]
    polygon_original: list[list[float]]
    segmentation_confidence: float
    original_crop_png: bytes
    enhanced_crop_png: bytes
    context_crop_png: bytes
    glyph_count: int = 0
    is_empty_cell: bool = False
    has_merged_or_clipped_warning: bool = False
    dominant_bg_hex: str | None = None


@dataclass
class ReconstructedMatrix:
    rows: int
    columns: int
    matrix_type: str
    source_quad_processed: list[list[float]]
    source_quad_original: list[list[float]]
    rectified_bgr: np.ndarray
    rectified_png: bytes
    overlay_png: bytes
    row_separators: list[int]
    col_separators: list[int]
    row_centers: list[float]
    col_centers: list[float]
    cells: list[ReconstructedCell]
    transform_matrix_3x3: list[list[float]]
    reversibility_ok: bool
    reversibility_max_error_px: float
    reconstruction_method: str
    glyph_count: int
    glyph_clipping_rate: float
    spacing_stats: dict[str, Any] = field(default_factory=dict)
    irregular_spacing_warnings: list[str] = field(default_factory=list)
    detected_glyphs: list[dict[str, Any]] = field(default_factory=list)

    @property
    def warnings(self) -> list[str]:
        return self.irregular_spacing_warnings


def _order_quad_points(pts: np.ndarray) -> np.ndarray:
    rect = np.zeros((4, 2), dtype=np.float32)
    s = pts.sum(axis=1)
    rect[0] = pts[np.argmin(s)]
    rect[2] = pts[np.argmax(s)]
    diff = np.diff(pts, axis=1).reshape(-1)
    rect[1] = pts[np.argmin(diff)]
    rect[3] = pts[np.argmax(diff)]
    return rect


def _find_refined_quad_in_region(
    thresholded_inv: np.ndarray, region_bbox: dict[str, int]
) -> np.ndarray:
    """Locate outer quadrilateral inside region_bbox when a crisp closed border exists;
    otherwise return the exact axis-aligned rectangle of region_bbox.
    """
    h_img, w_img = thresholded_inv.shape[:2]
    x = max(0, int(region_bbox["x"]))
    y = max(0, int(region_bbox["y"]))
    w = min(w_img - x, int(region_bbox["w"]))
    h = min(h_img - y, int(region_bbox["h"]))
    fallback = np.array(
        [[x, y], [x + w, y], [x + w, y + h], [x, y + h]], dtype=np.float32
    )
    if w < 30 or h < 30:
        return fallback

    roi = thresholded_inv[y : y + h, x : x + w]
    # Only snap to an inner contour if it is a crisp, closed quadrilateral covering > 75% of ROI
    dil = cv2.dilate(roi, np.ones((3, 3), np.uint8), iterations=1)
    contours, _ = cv2.findContours(dil, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return fallback

    largest = max(contours, key=cv2.contourArea)
    roi_area = float(max(w * h, 1))
    if cv2.contourArea(largest) < roi_area * 0.72:
        return fallback

    peri = cv2.arcLength(largest, True)
    approx = cv2.approxPolyDP(largest, 0.02 * peri, True)
    if len(approx) == 4 and cv2.isContourConvex(approx):
        quad = _order_quad_points(approx.reshape(4, 2).astype(np.float32))
        quad[:, 0] += x
        quad[:, 1] += y
        # Verify quad corners aren't wildly distorted relative to bbox
        qw = float(np.linalg.norm(quad[1] - quad[0]))
        qh = float(np.linalg.norm(quad[3] - quad[0]))
        if qw >= w * 0.78 and qh >= h * 0.78:
            return quad
    return fallback


def _extract_printed_separators(
    roi_gray: np.ndarray,
) -> tuple[list[int], list[int], np.ndarray, np.ndarray]:
    """Detect genuine continuous OR segmented printed horizontal and vertical internal grid lines.

    Supports both full continuous grid borders (e.g. Bandha diagrams, scanned tables) AND
    alternating-row segmented cell walls (e.g. coordinate-character spreads where every second
    row carries shaded bordered cells!).
    """
    rh, rw = roi_gray.shape[:2]
    inv = cv2.adaptiveThreshold(
        roi_gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 21, 5
    )

    h_klen = max(24, int(rw * 0.16))
    v_klen = max(24, int(rh * 0.16))
    h_mask = cv2.morphologyEx(
        inv, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (h_klen, 1))
    )
    v_mask = cv2.morphologyEx(
        inv, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, v_klen))
    )

    def _find_line_positions(mask: np.ndarray, axis: int, span: int, min_proj: float = 0.30) -> list[int]:
        proj = np.mean(mask > 0, axis=axis)
        active = np.where(proj >= min_proj)[0]
        if len(active) == 0:
            return []
        min_gap = max(6, span // 75)
        groups: list[list[int]] = [[int(active[0])]]
        for idx in active[1:]:
            if int(idx) - groups[-1][-1] <= min_gap:
                groups[-1].append(int(idx))
            else:
                groups.append([int(idx)])
        centers: list[int] = []
        for g in groups:
            weights = proj[g]
            wsum = float(np.sum(weights))
            c = int(round(float(np.sum(np.array(g) * weights)) / max(wsum, 1e-9)))
            centers.append(c)
        return centers

    h_seps = _find_line_positions(h_mask, axis=1, span=rh, min_proj=0.30)
    v_seps = _find_line_positions(v_mask, axis=0, span=rw, min_proj=0.30)

    # Segmented vertical cell walls check: if strong horizontal lines exist (like coordinate-letter spreads)
    # where vertical walls appear in alternating bordered sub-rows (~16-25px per sub-row), extract short
    # strictly-vertical strokes (1px wide, height >= 0.7 * median_row_height) and check column alignment!
    if len(h_seps) >= 8 and len(v_seps) < 5:
        med_row_h = float(np.median(np.diff(h_seps)))
        seg_v_len = max(12, min(24, int(round(med_row_h * 0.68))))
        inv_fine = cv2.adaptiveThreshold(
            roi_gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 15, 4
        )
        seg_v_mask = cv2.morphologyEx(
            inv_fine, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, seg_v_len))
        )
        cand_v = _find_line_positions(seg_v_mask, axis=0, span=rw, min_proj=0.14)
        if len(cand_v) >= 6:
            diffs = np.diff(cand_v)
            cv_val = float(np.std(diffs) / max(float(np.mean(diffs)), 1e-6))
            if cv_val <= 0.25:
                v_seps = cand_v
                v_mask = seg_v_mask

    return h_seps, v_seps, h_mask, v_mask


def _build_color_aware_glyph_mask(
    roi_bgr: np.ndarray,
    h_line_mask: np.ndarray,
    v_line_mask: np.ndarray,
) -> np.ndarray:
    """Extract dark printed glyph foreground robustly even on coloured cells (green/blue/red/yellow)
    and in the presence of coloured diagonal Bandha lines or thin printed grid lines!
    """
    rh, rw = roi_bgr.shape[:2]
    hsv = cv2.cvtColor(roi_bgr, cv2.COLOR_BGR2HSV)
    lab = cv2.cvtColor(roi_bgr, cv2.COLOR_BGR2LAB)
    l_ch = lab[:, :, 0]

    # Local adaptive threshold on Lightness channel isolates dark text cleanly inside coloured cells
    block = max(15, int(min(rh, rw) * 0.035) | 1)
    block = min(block, 31)
    fg = cv2.adaptiveThreshold(
        l_ch, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, block, 9
    )

    # Suppress bright saturated coloured diagonal strokes (red/blue/green lines with high S and medium-high V)
    # Black printed ink has lower Value (V < 125) OR low Saturation (S < 85).
    sat = hsv[:, :, 1]
    val = hsv[:, :, 2]
    coloured_stroke_only = (sat >= 105) & (val >= 95)
    fg[coloured_stroke_only] = 0

    # Subtract continuous printed grid lines cleanly without eroding adjacent glyph ink
    grid_lines = cv2.bitwise_or(h_line_mask, v_line_mask)
    if np.any(grid_lines):
        # Dilate grid lines by 1px along their own thin direction
        h_dil = cv2.dilate(h_line_mask, np.ones((3, 1), np.uint8), iterations=1)
        v_dil = cv2.dilate(v_line_mask, np.ones((1, 3), np.uint8), iterations=1)
        fg = cv2.subtract(fg, cv2.bitwise_or(h_dil, v_dil))

    # Remove single-pixel speckle noise
    fg = cv2.morphologyEx(fg, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    return fg


def _extract_raw_components(glyph_mask: np.ndarray) -> list[DetectedGlyph]:
    """Extract raw connected glyph components inside a matrix ROI, filtering specks & huge non-glyph lines."""
    rh, rw = glyph_mask.shape[:2]
    n_labels, _, stats, centroids = cv2.connectedComponentsWithStats(glyph_mask, connectivity=8)
    raw: list[DetectedGlyph] = []
    max_w = max(45, int(rw * 0.14))
    max_h = max(45, int(rh * 0.14))

    for idx in range(1, n_labels):
        x = int(stats[idx, cv2.CC_STAT_LEFT])
        y = int(stats[idx, cv2.CC_STAT_TOP])
        bw = int(stats[idx, cv2.CC_STAT_WIDTH])
        bh = int(stats[idx, cv2.CC_STAT_HEIGHT])
        area = int(stats[idx, cv2.CC_STAT_AREA])
        if area < 5 or bw < 2 or bh < 2:
            continue
        if bw > max_w or bh > max_h:
            continue
        # Reject extremely thin long diagonal/pencil artifacts spanning multiple cells
        if max(bw, bh) > 40 and (area / float(max(bw * bh, 1))) < 0.12:
            continue
        raw.append(
            DetectedGlyph(
                x=x,
                y=y,
                w=bw,
                h=bh,
                cx=float(centroids[idx][0]),
                cy=float(centroids[idx][1]),
                area=area,
                component_count=1,
            )
        )
    return raw


def _merge_symbol_components(
    raw_glyphs: list[DetectedGlyph],
    est_col_pitch: float,
    est_row_pitch: float,
) -> list[DetectedGlyph]:
    """Merge multi-component glyphs belonging to the SAME symbol/cell:
      - Multi-digit numbers (e.g. '5' + '9' -> '59')
      - Coordinate pairs (e.g. '16' + ',' + '27' -> '16,27')
      - Kannada consonant + detached halanta/virama/vowel diacritic/ottakshara
    Never merges symbols separated by an inter-cell gap!
    """
    if len(raw_glyphs) <= 1:
        return list(raw_glyphs)

    # Tight merge thresholds proportional to estimated cell pitch
    max_dx = max(3.5, min(14.0, est_col_pitch * 0.24))
    max_dy = max(2.5, min(10.0, est_row_pitch * 0.20))
    max_merged_w = max(18.0, est_col_pitch * 0.88)
    max_merged_h = max(16.0, est_row_pitch * 0.86)

    # Sort left-to-right, top-to-bottom for deterministic merging
    items = sorted(raw_glyphs, key=lambda g: (g.y, g.x))
    n = len(items)
    parent = list(range(n))

    def find(a: int) -> int:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    # Spatial bucketing by Y to keep merge O(N * small_const) even for 4,000+ glyphs on p.66!
    bucket_h = max(12.0, est_row_pitch * 0.75)
    buckets: dict[int, list[int]] = {}
    for i, g in enumerate(items):
        b_idx = int(g.cy // bucket_h)
        buckets.setdefault(b_idx, []).append(i)

    for b_idx, indices in buckets.items():
        neighbor_indices = list(indices) + buckets.get(b_idx + 1, [])
        for i in indices:
            gi = items[i]
            ix1, iy1, ix2, iy2 = gi.x, gi.y, gi.x + gi.w, gi.y + gi.h
            for j in neighbor_indices:
                if j <= i:
                    continue
                gj = items[j]
                jx1, jy1, jx2, jy2 = gj.x, gj.y, gj.x + gj.w, gj.y + gj.h
                # Gap between bounding boxes along X and Y (0 if overlapping)
                gap_x = max(0, max(ix1, jx1) - min(ix2, jx2))
                gap_y = max(0, max(iy1, jy1) - min(iy2, jy2))
                if gap_x <= max_dx and gap_y <= max_dy:
                    # Check vertical overlap or diacritic attachment
                    union_w = max(ix2, jx2) - min(ix1, jx1)
                    union_h = max(iy2, jy2) - min(iy1, jy1)
                    if union_w <= max_merged_w and union_h <= max_merged_h:
                        union(i, j)

    groups: dict[int, list[DetectedGlyph]] = {}
    for i, g in enumerate(items):
        groups.setdefault(find(i), []).append(g)

    merged: list[DetectedGlyph] = []
    for grp in groups.values():
        x1 = min(g.x for g in grp)
        y1 = min(g.y for g in grp)
        x2 = max(g.x + g.w for g in grp)
        y2 = max(g.y + g.h for g in grp)
        total_area = sum(g.area for g in grp)
        cx = sum(g.cx * g.area for g in grp) / max(float(total_area), 1.0)
        cy = sum(g.cy * g.area for g in grp) / max(float(total_area), 1.0)
        merged.append(
            DetectedGlyph(
                x=x1,
                y=y1,
                w=x2 - x1,
                h=y2 - y1,
                cx=round(cx, 2),
                cy=round(cy, 2),
                area=total_area,
                component_count=len(grp),
                overlap_warning=(x2 - x1 > est_col_pitch * 0.92 or y2 - y1 > est_row_pitch * 0.92),
            )
        )
    return merged


def _estimate_axis_pitch_from_profile(profile: np.ndarray, axis_len: int) -> float | None:
    """Estimate dominant periodic spacing (pitch in pixels) of glyph rows/columns using
    smoothed profile peak spacings + autocorrelation cross-check.
    """
    if axis_len < 20 or float(np.max(profile)) <= 1e-6:
        return None

    # Light smoothing preserves narrow gaps between tightly packed rows/cols
    k = max(3, min(7, int(axis_len / 140) | 1))
    kernel = cv2.getGaussianKernel(k, 0).ravel()
    smooth = np.convolve(profile, kernel, mode="same")

    # Find local maxima above adaptive floor
    nonzero = smooth[smooth > 0]
    if len(nonzero) < 5:
        return None
    thresh = max(float(np.percentile(nonzero, 25)) * 0.5, float(np.max(smooth)) * 0.12)

    peaks: list[int] = []
    for i in range(1, axis_len - 1):
        if smooth[i] >= thresh and smooth[i] >= smooth[i - 1] and smooth[i] >= smooth[i + 1]:
            if not peaks or i - peaks[-1] >= 5:
                peaks.append(i)
            elif smooth[i] > smooth[peaks[-1]]:
                peaks[-1] = i

    if len(peaks) < 2:
        return None

    diffs = np.diff(peaks)
    # Filter tiny sub-peaks and giant empty spans
    valid = diffs[(diffs >= 6) & (diffs <= axis_len * 0.45)]
    if len(valid) == 0:
        return None

    med = float(np.median(valid))
    # Keep spacings within [0.6*med, 1.5*med] for a crisp central estimate
    inliers = valid[(valid >= med * 0.60) & (valid <= med * 1.50)]
    return float(np.median(inliers)) if len(inliers) >= 2 else med


def _cluster_1d_axis_from_glyphs(
    axis_len: int,
    glyph_mask: np.ndarray,
    glyphs: list[DetectedGlyph],
    axis: str,  # "row" (Y) or "col" (X)
    printed_seps: list[int],
    is_yellow_framed: bool = False,
) -> tuple[list[int], list[float], str, dict[str, Any]]:
    """Reconstruct ordered separator positions and band centers along one axis using a hybrid of:
      1. Glyph occupancy & bounding-box non-crossing valley detection (primary for borderless grids!)
      2. Printed internal grid line positions (when strong continuous lines exist)

    NEVER assumes fixed dimensions (like 27) and NEVER places cuts blindly through glyph peaks.
    """
    # Build 1D ink occupancy profile & glyph-box coverage profile along this axis
    if axis == "row":
        ink_prof = np.mean(glyph_mask > 0, axis=1).astype(np.float64)
        box_prof = np.zeros(axis_len, dtype=np.float64)
        for g in glyphs:
            y1 = max(0, g.y)
            y2 = min(axis_len, g.y + g.h)
            box_prof[y1:y2] += 1.0
    else:
        ink_prof = np.mean(glyph_mask > 0, axis=0).astype(np.float64)
        box_prof = np.zeros(axis_len, dtype=np.float64)
        for g in glyphs:
            x1 = max(0, g.x)
            x2 = min(axis_len, g.x + g.w)
            box_prof[x1:x2] += 1.0

    # Check whether printed lines form a strong, regular complete grid along this axis
    use_printed = False
    clean_printed: list[int] = []
    if len(printed_seps) >= 3:
        # Ensure outer edges are accounted for
        p_sorted = sorted(set(int(p) for p in printed_seps if 0 <= p <= axis_len))
        if len(p_sorted) >= 2:
            p_diffs = np.diff(p_sorted)
            p_med = float(np.median(p_diffs))
            if p_med >= 8.0:
                # Check if lines span most of the region (>= 70%)
                span_cov = (p_sorted[-1] - p_sorted[0]) / float(max(axis_len, 1))
                # If outer boundary lines are missing at 0 or axis_len (e.g. yellow border covers outer line!),
                # add 0 and/or axis_len cleanly when gap ~ p_med
                if p_sorted[0] >= p_med * 0.55:
                    p_sorted = [0] + p_sorted
                else:
                    p_sorted[0] = min(p_sorted[0], max(0, p_sorted[0]))
                if axis_len - p_sorted[-1] >= p_med * 0.55:
                    p_sorted = p_sorted + [axis_len]
                span_cov = (p_sorted[-1] - p_sorted[0]) / float(max(axis_len, 1))
                p_diffs2 = np.diff(p_sorted)
                p_cv = float(np.std(p_diffs2) / max(float(np.mean(p_diffs2)), 1e-6))
                # Check that printed lines sit cleanly between glyphs OR form an ultra-regular printed grid
                cross_scores = [
                    box_prof[min(axis_len - 1, max(0, s))] for s in p_sorted[1:-1]
                ]
                med_box = float(np.percentile(box_prof[box_prof > 0], 75)) if np.any(box_prof > 0) else 1.0
                mean_cross = float(np.mean(cross_scores)) if cross_scores else 0.0
                ultra_regular_grid = len(p_sorted) >= 8 and span_cov >= 0.78 and p_cv <= 0.16
                if (
                    span_cov >= 0.72
                    and p_cv <= 0.38
                    and len(p_sorted) >= 3
                    and (ultra_regular_grid or mean_cross <= max(2.5, med_box * 0.42))
                ):
                    use_printed = True
                    clean_printed = p_sorted

    if use_printed:
        # Snap each internal printed line within ±2px to the exact minimum of box_prof so glyphs aren't clipped
        refined: list[int] = [clean_printed[0]]
        for s in clean_printed[1:-1]:
            lo = max(refined[-1] + 4, s - 2)
            hi = min(axis_len - 2, s + 3)
            if hi > lo:
                local = box_prof[lo:hi] + ink_prof[lo:hi] * 2.0
                best_s = lo + int(np.argmin(local))
                refined.append(best_s)
            else:
                refined.append(s)
        refined.append(clean_printed[-1])
        centers = [(refined[i] + refined[i + 1]) / 2.0 for i in range(len(refined) - 1)]
        diffs = np.diff(refined)
        stats = {
            "band_count": len(centers),
            "pitch_median": round(float(np.median(diffs)), 2),
            "pitch_std": round(float(np.std(diffs)), 2),
            "pitch_cv": round(float(np.std(diffs) / max(float(np.mean(diffs)), 1e-6)), 4),
            "interpolated_empty_bands": 0,
            "source": "printed_lines_glyph_verified",
        }
        return refined, centers, "hybrid_line_and_glyph", stats

    # PRIMARY BORDERLESS PATH: Glyph-distribution band & valley reconstruction!
    # Normalize combined occupancy signal (glyph box coverage + ink density)
    norm_box = box_prof / max(float(np.max(box_prof)), 1.0)
    norm_ink = ink_prof / max(float(np.max(ink_prof)), 1e-6)
    combined = 0.65 * norm_box + 0.35 * norm_ink

    # Light Gaussian smoothing (1px sigma) to suppress tiny internal character holes while keeping valleys sharp
    smooth = cv2.GaussianBlur(combined.reshape(1, -1), (0, 0), sigmaX=1.1).ravel()
    est_pitch = _estimate_axis_pitch_from_profile(smooth, axis_len)

    # Identify active glyph bands (contiguous segments above valley floor)
    nz = smooth[smooth > 0.01]
    if len(nz) == 0:
        return [0, axis_len], [axis_len / 2.0], "empty_region", {
            "band_count": 1,
            "pitch_median": float(axis_len),
            "pitch_std": 0.0,
            "pitch_cv": 0.0,
            "interpolated_empty_bands": 0,
            "source": "empty",
        }

    floor_thresh = min(0.14, max(0.03, float(np.percentile(nz, 15)) * 0.45))
    active_mask = smooth > floor_thresh

    bands: list[list[int]] = []  # list of [start, end]
    in_band = False
    start = 0
    for i, val in enumerate(active_mask):
        if val and not in_band:
            start = i
            in_band = True
        elif not val and in_band:
            if i - start >= 3:
                bands.append([start, i - 1])
            in_band = False
    if in_band and axis_len - start >= 3:
        bands.append([start, axis_len - 1])

    if not bands:
        return [0, axis_len], [axis_len / 2.0], "empty_region", {
            "band_count": 1,
            "pitch_median": float(axis_len),
            "pitch_std": 0.0,
            "pitch_cv": 0.0,
            "interpolated_empty_bands": 0,
            "source": "no_bands",
        }

    # If bands are merged into giant runs (e.g., slight tilt or tightly packed glyphs with shallow valleys),
    # split any run wider than 1.65 * pitch at its deepest internal local minimum!
    # First refine pitch estimate from band center spacings if we have >= 4 bands
    raw_centers = [(b[0] + b[1]) / 2.0 for b in bands]
    if len(raw_centers) >= 4:
        c_diffs = np.diff(raw_centers)
        valid_d = c_diffs[(c_diffs >= 6) & (c_diffs <= axis_len * 0.45)]
        if len(valid_d) >= 3:
            band_pitch = float(np.median(valid_d))
            est_pitch = band_pitch if est_pitch is None else float(min(est_pitch, band_pitch * 1.15))

    if est_pitch is None or est_pitch < 6.0:
        # Fallback to median band width * 1.35
        med_bw = float(np.median([b[1] - b[0] + 1 for b in bands]))
        est_pitch = max(8.0, med_bw * 1.35)

    # Step 1: Split over-wide merged bands (e.g. slight pencil diagonal bridging two columns on p.3!)
    split_bands: list[list[int]] = []
    for b_start, b_end in bands:
        queue = [[b_start, b_end]]
        while queue:
            s, e = queue.pop(0)
            span = e - s + 1
            if span > est_pitch * 1.36 and span >= 14:
                # Search for deepest valley in the interior [s + 0.30*pitch, e - 0.30*pitch]
                margin = max(4, int(round(est_pitch * 0.30)))
                if e - margin > s + margin:
                    seg = smooth[s + margin : e - margin + 1]
                    rel_min = int(np.argmin(seg))
                    cut = s + margin + rel_min
                    left_peak = float(np.max(smooth[s : cut + 1]))
                    right_peak = float(np.max(smooth[cut : e + 1]))
                    dip_val = float(smooth[cut])
                    if dip_val < min(left_peak, right_peak) * 0.90:
                        queue.insert(0, [cut + 1, e])
                        queue.insert(0, [s, max(s, cut - 1)])
                        continue
            split_bands.append([s, e])
    bands = split_bands

    # Step 2: Merge tiny sub-bands / diacritic fragments closer than 0.56 * est_pitch
    if len(bands) >= 2:
        merged_bands: list[list[int]] = [bands[0]]
        for b in bands[1:]:
            prev = merged_bands[-1]
            c_prev = (prev[0] + prev[1]) / 2.0
            c_curr = (b[0] + b[1]) / 2.0
            combined_w = b[1] - prev[0] + 1
            if (c_curr - c_prev) < est_pitch * 0.58 and combined_w <= est_pitch * 1.15:
                merged_bands[-1] = [prev[0], b[1]]
            else:
                merged_bands.append(b)
        bands = merged_bands

    # Re-estimate pitch cleanly after splitting/merging
    band_centers = [(b[0] + b[1]) / 2.0 for b in bands]
    if len(band_centers) >= 4:
        diffs_clean = np.diff(band_centers)
        inliers = diffs_clean[(diffs_clean >= est_pitch * 0.55) & (diffs_clean <= est_pitch * 1.55)]
        if len(inliers) >= 3:
            est_pitch = float(np.median(inliers))

    # Step 3: Place adaptive valley separators between consecutive bands;
    # interpolate empty bands ONLY inside genuinely wide empty gaps (>= 1.65 * est_pitch)
    seps: list[int] = []
    final_centers: list[float] = []
    interpolated_empty = 0

    # Leading edge: if there is a wide empty margin >= 1.2 * pitch inside a yellow frame, keep 0;
    # otherwise start cleanly before the first band
    if is_yellow_framed:
        seps.append(0)
        # Check if leading empty rows/cols exist before band 0 inside yellow frame
        lead_gap = bands[0][0]
        if lead_gap >= est_pitch * 1.35:
            n_lead = int(round(lead_gap / est_pitch))
            for k in range(1, n_lead):
                seps.append(int(round(k * lead_gap / n_lead)))
                interpolated_empty += 1
    else:
        lead_pad = max(2, int(round(min(bands[0][0], est_pitch * 0.25))))
        seps.append(max(0, bands[0][0] - lead_pad))

    for i in range(len(bands) - 1):
        b_curr = bands[i]
        b_next = bands[i + 1]
        c_curr = (b_curr[0] + b_curr[1]) / 2.0
        c_next = (b_next[0] + b_next[1]) / 2.0
        c_dist = c_next - c_curr

        if (
            is_yellow_framed
            and c_dist >= est_pitch * 1.72
            and (b_next[0] - b_curr[1]) >= est_pitch * 0.90
        ) or (
            not is_yellow_framed
            and est_pitch * 1.72 <= c_dist <= est_pitch * 3.5
            and (b_next[0] - b_curr[1]) >= est_pitch * 0.90
        ):
            # Genuinely empty row(s)/col(s) between b_curr and b_next — interpolate separators in the whitespace ONLY!
            n_steps = max(2, int(round(c_dist / est_pitch)))
            # Keep first separator right after b_curr and last right before b_next so active glyphs are NEVER clipped!
            gap_lo = b_curr[1] + 1
            gap_hi = b_next[0] - 1
            if gap_hi > gap_lo:
                for k in range(1, n_steps + 1):
                    # Space cleanly across the empty gap
                    pos = int(round(gap_lo + (gap_hi - gap_lo) * (k - 0.5) / float(n_steps)))
                    pos = max(seps[-1] + 3, min(gap_hi, pos))
                    if pos > seps[-1] + 2:
                        seps.append(pos)
                interpolated_empty += n_steps - 1
            else:
                seps.append(int(round((b_curr[1] + b_next[0]) / 2.0)))
        else:
            # Place separator at the exact minimum of box_prof + ink_prof inside the inter-band valley!
            v_lo = max(seps[-1] + 3, b_curr[1] - 1)
            v_hi = min(axis_len - 2, b_next[0] + 1)
            if v_hi >= v_lo:
                valley_cost = box_prof[v_lo : v_hi + 1] * 10.0 + ink_prof[v_lo : v_hi + 1] * 2.0
                # Tie-break toward the midpoint of the whitespace gap so neighboring cells share balanced padding
                min_cost = float(np.min(valley_cost))
                tied = np.where(valley_cost <= min_cost + 1e-6)[0]
                best_offset = int(tied[len(tied) // 2])
                seps.append(v_lo + best_offset)
            else:
                seps.append(int(round((b_curr[1] + b_next[0]) / 2.0)))

    # Trailing edge
    if is_yellow_framed:
        trail_gap = axis_len - 1 - bands[-1][1]
        if trail_gap >= est_pitch * 1.35:
            n_trail = int(round(trail_gap / est_pitch))
            for k in range(1, n_trail):
                pos = int(round(bands[-1][1] + k * trail_gap / n_trail))
                if pos > seps[-1] + 3 and pos < axis_len - 3:
                    seps.append(pos)
                    interpolated_empty += 1
        seps.append(axis_len)
    else:
        trail_pad = max(2, int(round(min(axis_len - 1 - bands[-1][1], est_pitch * 0.25))))
        seps.append(min(axis_len, bands[-1][1] + 1 + trail_pad))

    # Deduplicate & strictly sort
    clean_seps: list[int] = []
    for s in sorted(set(seps)):
        if not clean_seps or s - clean_seps[-1] >= 4:
            clean_seps.append(s)
    if len(clean_seps) < 2:
        clean_seps = [0, axis_len]

    final_centers = [
        round((clean_seps[i] + clean_seps[i + 1]) / 2.0, 2) for i in range(len(clean_seps) - 1)
    ]
    final_diffs = np.diff(clean_seps)
    p_med = float(np.median(final_diffs))
    p_std = float(np.std(final_diffs))
    p_cv = float(p_std / max(float(np.mean(final_diffs)), 1e-6))

    stats = {
        "band_count": len(final_centers),
        "pitch_median": round(p_med, 2),
        "pitch_std": round(p_std, 2),
        "pitch_cv": round(p_cv, 4),
        "interpolated_empty_bands": interpolated_empty,
        "source": "glyph_distribution_valley_clustering",
    }
    return clean_seps, final_centers, "hybrid_glyph_clustering", stats


def _detect_borderless_tabular_region(
    gray: np.ndarray,
    annotations: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Detect a borderless aligned matrix, symbol table (like 64-entry 1..64 Kannada table),
    or multi-column character arrangement (like p.66) purely from glyph alignment & vertical
    whitespace gutter evidence — NEVER using page numbers!

    Distinguishes tabular/columnar layouts from continuous Kannada prose/verse by requiring
    consistent vertical gutters or strong multi-column alignment across rows.
    """
    h, w = gray.shape[:2]
    # Mask outer 13% margin to cleanly exclude ornate decorative circular book borders & desk edges
    mx, my = int(w * 0.13), int(h * 0.13)
    inner = gray[my : h - my, mx : w - mx]
    ih, iw = inner.shape[:2]
    if ih < 80 or iw < 80:
        return None

    inv = cv2.adaptiveThreshold(
        inner, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 19, 8
    )
    # Remove any long continuous outer border chains/lines that still enter the cropped inner margin
    n_cc, cc_labels, stats, centroids = cv2.connectedComponentsWithStats(inv, connectivity=8)
    clean_fg = np.zeros_like(inv)
    glyph_boxes: list[tuple[int, int, int, int]] = []
    for cid in range(1, n_cc):
        x = int(stats[cid, cv2.CC_STAT_LEFT])
        y = int(stats[cid, cv2.CC_STAT_TOP])
        bw = int(stats[cid, cv2.CC_STAT_WIDTH])
        bh = int(stats[cid, cv2.CC_STAT_HEIGHT])
        area = int(stats[cid, cv2.CC_STAT_AREA])
        # Allow tiny 3px+ glyphs for dense columnar sheets (e.g. p.66 at 150 DPI)
        if area < 3 or bw < 2 or bh < 2 or bw > iw * 0.18 or bh > ih * 0.18:
            continue
        if x <= 4 or y <= 4 or x + bw >= iw - 4 or y + bh >= ih - 4:
            if max(bw, bh) > 18:
                continue
        clean_fg[cc_labels == cid] = 255
        glyph_boxes.append((x, y, bw, bh))

    if len(glyph_boxes) < 40:
        return None

    # Check if this is a dense small-glyph columnar array (like p.66: hundreds/thousands of tiny isolated glyphs!)
    med_gw = float(np.median([b[2] for b in glyph_boxes]))
    med_gh = float(np.median([b[3] for b in glyph_boxes]))
    xs = [b[0] for b in glyph_boxes] + [b[0] + b[2] for b in glyph_boxes]
    ys = [b[1] for b in glyph_boxes] + [b[1] + b[3] for b in glyph_boxes]
    gx1, gy1, gx2, gy2 = min(xs), min(ys), max(xs), max(ys)
    gw, gh = gx2 - gx1, gy2 - gy1
    if gw < iw * 0.18 or gh < ih * 0.22:
        return None

    sub = clean_fg[gy1:gy2, gx1:gx2]
    v_prof = np.mean(sub > 0, axis=0)
    h_prof = np.mean(sub > 0, axis=1)

    # Count distinct vertical active columns separated by valleys
    v_floor = max(0.005, float(np.percentile(v_prof[v_prof > 0], 10)) * 0.45) if np.any(v_prof > 0) else 0.008
    empty_x = v_prof <= min(0.015, v_floor)
    col_runs: list[tuple[int, int]] = []
    in_run = False
    rs = 0
    for i, is_empty in enumerate(empty_x):
        if not is_empty and not in_run:
            rs = i
            in_run = True
        elif is_empty and in_run:
            if i - rs >= 2:
                col_runs.append((rs, i - 1))
            in_run = False
    if in_run and gw - rs >= 2:
        col_runs.append((rs, gw - 1))

    h_floor = max(0.004, float(np.percentile(h_prof[h_prof > 0], 10)) * 0.45) if np.any(h_prof > 0) else 0.006
    empty_y = h_prof <= min(0.012, h_floor)
    row_runs: list[tuple[int, int]] = []
    in_run = False
    rs = 0
    for i, is_empty in enumerate(empty_y):
        if not is_empty and not in_run:
            rs = i
            in_run = True
        elif is_empty and in_run:
            if i - rs >= 2:
                row_runs.append((rs, i - 1))
            in_run = False
    if in_run and gh - rs >= 2:
        row_runs.append((rs, gh - 1))

    max_col_w = max((e - s + 1 for s, e in col_runs), default=gw)
    max_col_frac = max_col_w / float(max(gw, 1))
    wide_gutters = sum(
        1 for k in range(len(col_runs) - 1) if col_runs[k + 1][0] - col_runs[k][1] >= 12
    )
    has_yellow_strips = bool(
        annotations and (len(annotations.get("yellow_strips", [])) >= 1 or len(annotations.get("highlighted_cells", [])) >= 4)
    )

    # Case 1: Multi-column dense columnar character arrangement (e.g. p.66: >= 12 cols & >= 15 rows, OR tiny dense array with yellow strips)
    if (len(col_runs) >= 12 and len(row_runs) >= 15 and max_col_frac < 0.25) or (
        len(glyph_boxes) >= 900 and med_gw <= 12.0 and med_gh <= 12.0 and has_yellow_strips
    ):
        return {
            "bbox": {
                "x": int(mx + gx1),
                "y": int(my + gy1),
                "w": int(gw),
                "h": int(gh),
            },
            "layout_hint": "COLUMNAR_ARRANGEMENT",
            "estimated_rows": max(len(row_runs), 20),
            "estimated_cols": max(len(col_runs), 20),
            "glyph_count": len(glyph_boxes),
            "confidence": 0.87,
        }

    # Case 2: Borderless multi-column symbol/number table (e.g. p.1: 3..10 narrow columns, >= 10 rows, wide vertical gutters!)
    # Check using only body rows (skipping a centered title at top if present!)
    body_start_y = 0
    if len(row_runs) >= 12:
        # Check if the first row_run is a centered title spanning across column gutters
        r0_y1, r0_y2 = row_runs[0]
        r1_y1 = row_runs[1][0]
        if r1_y1 - r0_y2 >= max(12, int(med_gh * 1.2)):
            body_start_y = r1_y1
            sub_body = sub[body_start_y:, :]
            v_prof_b = np.mean(sub_body > 0, axis=0)
            empty_xb = v_prof_b <= 0.008
            col_runs_b: list[tuple[int, int]] = []
            in_r = False
            rs = 0
            for i, is_e in enumerate(empty_xb):
                if not is_e and not in_r:
                    rs = i
                    in_r = True
                elif is_e and in_r:
                    if i - rs >= 3:
                        col_runs_b.append((rs, i - 1))
                    in_r = False
            if in_r and gw - rs >= 3:
                col_runs_b.append((rs, gw - 1))
            if len(col_runs_b) >= 3:
                col_runs = col_runs_b
                max_col_w = max((e - s + 1 for s, e in col_runs), default=gw)
                max_col_frac = max_col_w / float(max(gw, 1))
                wide_gutters = sum(
                    1 for k in range(len(col_runs) - 1) if col_runs[k + 1][0] - col_runs[k][1] >= 12
                )

    if 3 <= len(col_runs) <= 14 and len(row_runs) >= 10 and max_col_frac < 0.35 and wide_gutters >= 1:
        # Tighten X bounds to active column runs
        bx1 = gx1 + col_runs[0][0]
        bx2 = gx1 + col_runs[-1][1] + 1
        by1 = gy1 + body_start_y
        return {
            "bbox": {
                "x": int(mx + bx1),
                "y": int(my + by1),
                "w": int(max(20, bx2 - bx1)),
                "h": int(max(20, gy2 - by1)),
            },
            "layout_hint": "SYMBOL_REFERENCE_TABLE",
            "estimated_rows": len(row_runs),
            "estimated_cols": len(col_runs),
            "glyph_count": len(glyph_boxes),
            "confidence": 0.85,
        }

    return None


def detect_matrix_candidate_regions(
    geometrically_corrected_bgr: np.ndarray,
    color_analysis_bgr: np.ndarray,
    thresholded_inv: np.ndarray,
    annotations: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Stage A — Hybrid overall matrix region detector combining:
      1. Yellow boundary frame inner geometry & exact 4-corner perspective quad
      2. Printed INTERNAL grid line contours (explicitly rejecting hollow decorative outer borders!)
      3. Borderless glyph-alignment & whitespace-gutter hulls (symbol tables & columnar sheets)
    """
    h, w = geometrically_corrected_bgr.shape[:2]
    gray = cv2.cvtColor(geometrically_corrected_bgr, cv2.COLOR_BGR2GRAY)
    candidates: list[dict[str, Any]] = []

    # Cue 1: Yellow boundary frame inner bbox + exact 4-corner perspective quad
    if annotations and annotations.get("yellow_frame_inner_bbox"):
        ib = annotations["yellow_frame_inner_bbox"]
        candidates.append(
            {
                "bbox": ib,
                "quad": annotations.get("yellow_frame_inner_quad"),
                "detection_cue": "yellow_boundary_frame",
                "is_yellow_framed": True,
                "layout_hint": None,
                "confidence": 0.95,
            }
        )
        return candidates

    # Cue 2: Printed INTERNAL grid lines (require >= 2 interior horizontal lines AND >= 2 interior vertical lines
    # spanning candidate box so hollow ornate decorative borders on poem pages are NEVER mistaken for grids!).
    # Runs strict axis-aligned pass first; if none found, runs a gentle 3x3-thickened pass to catch
    # perspective-tilted printed grids (e.g. 3–6 deg skew/keystone) while still requiring internal intersections.
    def _count_runs(arr: np.ndarray, thresh: float, gap: int) -> int:
        idx = np.where(arr >= thresh)[0]
        if len(idx) == 0:
            return 0
        c = 1
        last = int(idx[0])
        for v in idx[1:]:
            if int(v) - last > gap:
                c += 1
                last = int(v)
        return c

    for pass_idx, (src_mask, k_div, proj_thresh) in enumerate(
        [
            (thresholded_inv, 20, 0.42),
            (cv2.dilate(thresholded_inv, np.ones((3, 3), np.uint8)), 24, 0.28),
        ]
    ):
        if pass_idx > 0 and candidates:
            break
        h_k = max(20, w // k_div)
        v_k = max(20, h // k_div)
        h_lines = cv2.morphologyEx(
            src_mask, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (h_k, 1))
        )
        v_lines = cv2.morphologyEx(
            src_mask, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, v_k))
        )
        grid_mask = cv2.bitwise_or(h_lines, v_lines)
        intersections = cv2.bitwise_and(
            cv2.dilate(h_lines, np.ones((3, 3), np.uint8)),
            cv2.dilate(v_lines, np.ones((3, 3), np.uint8)),
        )
        dilated = cv2.dilate(grid_mask, np.ones((5, 5), np.uint8), iterations=2)
        contours, _ = cv2.findContours(dilated, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for cnt in contours:
            x, y, bw, bh = cv2.boundingRect(cnt)
            if bw * bh < (w * h) * 0.06 or bw < 100 or bh < 100:
                continue
            sub_h = h_lines[y : y + bh, x : x + bw]
            sub_v = v_lines[y : y + bh, x : x + bw]
            h_proj = np.mean(sub_h > 0, axis=1)
            v_proj = np.mean(sub_v > 0, axis=0)
            iy1, iy2 = int(bh * 0.06), int(bh * 0.94)
            ix1, ix2 = int(bw * 0.06), int(bw * 0.94)

            internal_h = _count_runs(h_proj[iy1:iy2], proj_thresh, max(6, bh // 45))
            internal_v = _count_runs(v_proj[ix1:ix2], proj_thresh, max(6, bw // 45))
            if internal_h < 2 or internal_v < 2:
                continue

            sub_inter = intersections[y : y + bh, x : x + bw]
            num_inter, _ = cv2.connectedComponents(sub_inter)
            inter_count = max(0, num_inter - 1)
            if inter_count >= 9:
                candidates.append(
                    {
                        "bbox": {"x": int(x), "y": int(y), "w": int(bw), "h": int(bh)},
                        "quad": None,
                        "detection_cue": "printed_grid_lines",
                        "is_yellow_framed": False,
                        "layout_hint": None,
                        "intersections": inter_count,
                        "internal_h_lines": internal_h,
                        "internal_v_lines": internal_v,
                        "confidence": round(min(0.95, 0.72 + min(0.23, inter_count / 300.0)), 3),
                    }
                )
    if candidates:
        candidates.sort(key=lambda c: c["bbox"]["w"] * c["bbox"]["h"], reverse=True)
        return candidates[:2]

    # Cue 3: Borderless glyph-density & vertical-gutter hull (e.g. symbol tables & columnar sheets)
    borderless = _detect_borderless_tabular_region(gray, annotations=annotations)
    if borderless is not None:
        candidates.append(
            {
                "bbox": borderless["bbox"],
                "quad": None,
                "detection_cue": "borderless_glyph_alignment",
                "is_yellow_framed": False,
                "layout_hint": borderless["layout_hint"],
                "estimated_rows": borderless["estimated_rows"],
                "estimated_cols": borderless["estimated_cols"],
                "confidence": borderless["confidence"],
            }
        )
    return candidates


def _refine_cell_bbox_to_enclose_glyphs(
    base_x0: int,
    base_y0: int,
    base_x1: int,
    base_y1: int,
    cell_glyphs: list[DetectedGlyph],
    rect_w: int,
    rect_h: int,
) -> tuple[int, int, int, int, bool]:
    """Locally adjust a cell's crop boundaries so no glyph belonging to this cell is sliced
    by the nominal separator line, bounded safely to avoid absorbing neighboring cells!
    """
    if not cell_glyphs:
        return base_x0, base_y0, base_x1, base_y1, False

    cw = max(4, base_x1 - base_x0)
    ch = max(4, base_y1 - base_y0)
    max_expand_x = max(2, int(round(cw * 0.28)))
    max_expand_y = max(2, int(round(ch * 0.28)))

    gx0 = min(g.x for g in cell_glyphs)
    gy0 = min(g.y for g in cell_glyphs)
    gx1 = max(g.x + g.w for g in cell_glyphs)
    gy1 = max(g.y + g.h for g in cell_glyphs)

    pad = 2
    nx0 = max(0, min(base_x0, max(base_x0 - max_expand_x, gx0 - pad)))
    ny0 = max(0, min(base_y0, max(base_y0 - max_expand_y, gy0 - pad)))
    nx1 = min(rect_w, max(base_x1, min(base_x1 + max_expand_x, gx1 + pad)))
    ny1 = min(rect_h, max(base_y1, min(base_y1 + max_expand_y, gy1 + pad)))

    # Check if any glyph STILL protrudes significantly outside the expanded boundary
    still_clipped = (
        (gx0 < nx0 - 1) or (gy0 < ny0 - 1) or (gx1 > nx1 + 1) or (gy1 > ny1 + 1)
    )
    return nx0, ny0, nx1, ny1, still_clipped


def reconstruct_matrix_from_region(
    original_page_bgr: np.ndarray,
    preprocessed_bgr: np.ndarray,
    thresholded_inv: np.ndarray,
    region_bbox: dict[str, int],
    page_mapper: CoordinateMapper,
    *,
    region_quad: list[list[float]] | None = None,
    color_analysis_bgr: np.ndarray | None = None,
    is_yellow_framed: bool = False,
    matrix_type_hint: str | None = None,
    extract_crops: bool = True,
) -> ReconstructedMatrix | None:
    """Reconstruct a matrix dynamically from a detected region using the hybrid glyph + line engine.

    Preserves exact 3x3 coordinate reversibility back to the unmodified original page image,
    extracts original/enhanced/context cell crops without slicing glyphs, and never assumes 27x27.
    """
    work_color = color_analysis_bgr if color_analysis_bgr is not None else preprocessed_bgr

    # 1. Determine matrix bounding quad:
    #    - If an exact 4-corner perspective quad was fitted along yellow boundary bands, use it directly
    #      so camera tilt, perspective keystone, and yellow edge bleed are eliminated to sub-pixel accuracy!
    #    - Otherwise refine quad from border contour if present, or fall back to axis-aligned region_bbox.
    if region_quad is not None and len(region_quad) == 4:
        quad_proc = _order_quad_points(np.array(region_quad, dtype=np.float32))
    elif is_yellow_framed:
        x, y, w, h = (
            max(0, int(region_bbox["x"])),
            max(0, int(region_bbox["y"])),
            int(region_bbox["w"]),
            int(region_bbox["h"]),
        )
        quad_proc = np.array(
            [[x, y], [x + w, y], [x + w, y + h], [x, y + h]], dtype=np.float32
        )
    else:
        quad_proc = _find_refined_quad_in_region(thresholded_inv, region_bbox)

    tl, tr, br, bl = quad_proc
    width_top = float(np.linalg.norm(tr - tl))
    width_bot = float(np.linalg.norm(br - bl))
    height_left = float(np.linalg.norm(bl - tl))
    height_right = float(np.linalg.norm(br - tr))
    rect_w = max(60, int(round(max(width_top, width_bot))))
    rect_h = max(60, int(round(max(height_left, height_right))))

    dst_quad = np.array(
        [[0, 0], [rect_w - 1, 0], [rect_w - 1, rect_h - 1], [0, rect_h - 1]],
        dtype=np.float32,
    )
    h_proc_to_rect = cv2.getPerspectiveTransform(quad_proc, dst_quad).astype(np.float64)
    if abs(float(np.linalg.det(h_proc_to_rect))) < 1e-8:
        return None

    rectified_bgr = cv2.warpPerspective(
        preprocessed_bgr,
        h_proc_to_rect,
        (rect_w, rect_h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_REPLICATE,
    )
    rectified_color = cv2.warpPerspective(
        work_color,
        h_proc_to_rect,
        (rect_w, rect_h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_REPLICATE,
    )

    # Compose exact Original Page -> Rectified Matrix 3x3 homography & verify reversibility
    orig_to_rect = page_mapper.compose(h_proc_to_rect)
    sample_rect_pts = [
        (0.0, 0.0),
        (float(rect_w - 1), 0.0),
        (float(rect_w - 1), float(rect_h - 1)),
        (0.0, float(rect_h - 1)),
        (rect_w / 2.0, rect_h / 2.0),
    ]
    orig_samples = orig_to_rect.processed_to_original(sample_rect_pts)
    rev_err = orig_to_rect.max_roundtrip_error(orig_samples)
    reversibility_ok = rev_err <= 0.75

    # 2. Extract printed lines (if any) AND color-aware, line-suppressed glyph foreground
    rect_gray = cv2.cvtColor(rectified_bgr, cv2.COLOR_BGR2GRAY)
    printed_h, printed_v, h_line_mask, v_line_mask = _extract_printed_separators(rect_gray)
    glyph_mask = _build_color_aware_glyph_mask(rectified_color, h_line_mask, v_line_mask)

    # 3. Extract raw glyph components -> estimate initial pitches -> merge multi-part symbols
    raw_glyphs = _extract_raw_components(glyph_mask)
    h_ink_prof = np.mean(glyph_mask > 0, axis=1).astype(np.float64)
    v_ink_prof = np.mean(glyph_mask > 0, axis=0).astype(np.float64)
    init_row_pitch = _estimate_axis_pitch_from_profile(h_ink_prof, rect_h) or max(14.0, rect_h / 27.0)
    init_col_pitch = _estimate_axis_pitch_from_profile(v_ink_prof, rect_w) or max(14.0, rect_w / 27.0)
    glyphs = _merge_symbol_components(raw_glyphs, init_col_pitch, init_row_pitch)

    # 4. Hybrid row & column reconstruction from glyph distributions + printed line evidence
    row_seps, row_centers, row_method, row_stats = _cluster_1d_axis_from_glyphs(
        rect_h, glyph_mask, glyphs, "row", printed_h, is_yellow_framed=is_yellow_framed
    )
    col_seps, col_centers, col_method, col_stats = _cluster_1d_axis_from_glyphs(
        rect_w, glyph_mask, glyphs, "col", printed_v, is_yellow_framed=is_yellow_framed
    )

    rows = len(row_seps) - 1
    cols = len(col_seps) - 1

    # On yellow-framed Bandha diagrams with heavy 45-degree diagonal strokes, one axis may
    # cleanly resolve (>= 8 uniform bands) while the orthogonal axis collapses to 1 band
    # because diagonal strokes bridge adjacent columns/rows. Recover orthogonal divisions
    # strictly from the measured orthogonal pitch and actual rectified geometry (never hardcoding 27).
    if is_yellow_framed and len(glyphs) >= 40:
        if rows >= 8 and cols < 2:
            measured_row_pitch = rect_h / float(rows)
            est_cols = max(2, min(60, int(round(rect_w / max(8.0, measured_row_pitch)))))
            col_seps = [int(round(i * rect_w / float(est_cols))) for i in range(est_cols + 1)]
            col_centers = [(col_seps[i] + col_seps[i + 1]) / 2.0 for i in range(est_cols)]
            col_method = "orthogonal_pitch_diagonal_fallback"
            col_stats = {
                **(col_stats or {}),
                "diagonal_interference_fallback": True,
                "estimated_from_orthogonal_pitch": round(measured_row_pitch, 2),
                "band_count": est_cols,
            }
            cols = est_cols
        elif cols >= 8 and rows < 2:
            measured_col_pitch = rect_w / float(cols)
            est_rows = max(2, min(60, int(round(rect_h / max(8.0, measured_col_pitch)))))
            row_seps = [int(round(i * rect_h / float(est_rows))) for i in range(est_rows + 1)]
            row_centers = [(row_seps[i] + row_seps[i + 1]) / 2.0 for i in range(est_rows)]
            row_method = "orthogonal_pitch_diagonal_fallback"
            row_stats = {
                **(row_stats or {}),
                "diagonal_interference_fallback": True,
                "estimated_from_orthogonal_pitch": round(measured_col_pitch, 2),
                "band_count": est_rows,
            }
            rows = est_rows

    if rows < 2 or cols < 2:
        logger.warning(
            "matrix_reconstruction_insufficient_bands",
            rows=rows,
            cols=cols,
            glyph_count=len(glyphs),
        )
        return None

    # Combined reconstruction method label
    if row_method == "hybrid_line_and_glyph" and col_method == "hybrid_line_and_glyph":
        method = "hybrid_line_and_glyph"
    elif row_method == "hybrid_line_and_glyph" or col_method == "hybrid_line_and_glyph":
        method = "hybrid_mixed_line_and_glyph"
    elif matrix_type_hint == "COLUMNAR_ARRANGEMENT":
        method = "glyph_columnar_clustering"
    else:
        method = "hybrid_glyph_clustering"

    # Build enhanced grayscale-BGR copy for crisp enhanced cell crops
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    rect_enh_gray = clahe.apply(rect_gray)
    rect_enh_bgr = cv2.cvtColor(rect_enh_gray, cv2.COLOR_GRAY2BGR)

    # Assign every detected glyph to its owning (row_idx, col_idx) cell by centroid!
    def _assign_glyphs(r_seps: list[int], c_seps: list[int]) -> dict[tuple[int, int], list[DetectedGlyph]]:
        r_cnt = len(r_seps) - 1
        c_cnt = len(c_seps) - 1
        mapping: dict[tuple[int, int], list[DetectedGlyph]] = {}
        for g in glyphs:
            r_idx = max(0, min(r_cnt - 1, int(np.searchsorted(r_seps, g.cy, side="right")) - 1))
            c_idx = max(0, min(c_cnt - 1, int(np.searchsorted(c_seps, g.cx, side="right")) - 1))
            mapping.setdefault((r_idx, c_idx), []).append(g)
        return mapping

    cell_glyph_map = _assign_glyphs(row_seps, col_seps)

    # Prune phantom narrow crease/gutter slices in borderless glyph-clustered grids:
    # if a narrow slice (< 0.65 * median width) has < 25% of median column/row occupancy (e.g., book fold crease),
    # merge it into its narrower adjacent band so real glyphs are never displaced into an extra phantom column/row.
    if method == "hybrid_glyph_clustering":
        changed_axes = False
        while len(col_seps) - 1 >= 8:
            c_widths = [col_seps[i + 1] - col_seps[i] for i in range(len(col_seps) - 1)]
            med_w = float(np.median(c_widths))
            c_pops = [
                sum(1 for r_i in range(rows) if (r_i, c_i) in cell_glyph_map)
                for c_i in range(len(c_widths))
            ]
            med_pop = float(np.median(c_pops))
            phantom = next(
                (
                    i
                    for i in range(len(c_widths))
                    if c_widths[i] < med_w * 0.65 and med_pop >= 4 and c_pops[i] < med_pop * 0.25
                ),
                None,
            )
            if phantom is None:
                break
            if phantom == 0:
                col_seps.pop(1)
            elif phantom == len(c_widths) - 1:
                col_seps.pop(-2)
            else:
                left_w = c_widths[phantom - 1]
                right_w = c_widths[phantom + 1]
                col_seps.pop(phantom if left_w <= right_w else phantom + 1)
            cols = len(col_seps) - 1
            col_centers = [(col_seps[i] + col_seps[i + 1]) / 2.0 for i in range(cols)]
            cell_glyph_map = _assign_glyphs(row_seps, col_seps)
            changed_axes = True

        while len(row_seps) - 1 >= 8:
            r_heights = [row_seps[i + 1] - row_seps[i] for i in range(len(row_seps) - 1)]
            med_h = float(np.median(r_heights))
            r_pops = [
                sum(1 for c_i in range(cols) if (r_i, c_i) in cell_glyph_map)
                for r_i in range(len(r_heights))
            ]
            med_pop = float(np.median(r_pops))
            phantom = next(
                (
                    i
                    for i in range(len(r_heights))
                    if r_heights[i] < med_h * 0.65 and med_pop >= 4 and r_pops[i] < med_pop * 0.25
                ),
                None,
            )
            if phantom is None:
                break
            if phantom == 0:
                row_seps.pop(1)
            elif phantom == len(r_heights) - 1:
                row_seps.pop(-2)
            else:
                top_h = r_heights[phantom - 1]
                bot_h = r_heights[phantom + 1]
                row_seps.pop(phantom if top_h <= bot_h else phantom + 1)
            rows = len(row_seps) - 1
            row_centers = [(row_seps[i] + row_seps[i + 1]) / 2.0 for i in range(rows)]
            cell_glyph_map = _assign_glyphs(row_seps, col_seps)
            changed_axes = True
        if changed_axes:
            col_stats["count"] = cols
            row_stats["count"] = rows

    # Analyze irregular spacing & collect transparent warnings
    warnings: list[str] = []
    if row_stats["pitch_cv"] > 0.28:
        warnings.append(
            f"Irregular row spacing detected (median={row_stats['pitch_median']}px, CV={row_stats['pitch_cv']})."
        )
    if col_stats["pitch_cv"] > 0.28:
        warnings.append(
            f"Irregular column spacing detected (median={col_stats['pitch_median']}px, CV={col_stats['pitch_cv']})."
        )
    if row_stats.get("interpolated_empty_bands", 0) > 0:
        warnings.append(
            f"Interpolated {row_stats['interpolated_empty_bands']} empty row gap(s) without slicing active glyphs."
        )
    if col_stats.get("interpolated_empty_bands", 0) > 0:
        warnings.append(
            f"Interpolated {col_stats['interpolated_empty_bands']} empty column gap(s) without slicing active glyphs."
        )

    # Build cells + overlay visualization + exact glyph-clipping measurement
    overlay = rectified_color.copy()
    cells: list[ReconstructedCell] = []
    clipped_glyphs = 0
    empty_cells_count = 0
    merged_warning_cells = 0

    row_heights = np.diff(row_seps)
    col_widths = np.diff(col_seps)
    med_rh = float(np.median(row_heights))
    med_cw = float(np.median(col_widths))

    orig_h, orig_w = original_page_bgr.shape[:2]

    for r in range(rows):
        base_y0, base_y1 = int(row_seps[r]), int(row_seps[r + 1])
        for c in range(cols):
            base_x0, base_x1 = int(col_seps[c]), int(col_seps[c + 1])
            c_glyphs = cell_glyph_map.get((r, c), [])
            nx0, ny0, nx1, ny1, still_clipped = _refine_cell_bbox_to_enclose_glyphs(
                base_x0, base_y0, base_x1, base_y1, c_glyphs, rect_w, rect_h
            )
            if still_clipped:
                clipped_glyphs += len(c_glyphs)

            is_empty = len(c_glyphs) == 0
            if is_empty:
                empty_cells_count += 1

            has_merge_warn = still_clipped or any(g.overlap_warning for g in c_glyphs)
            if has_merge_warn:
                merged_warning_cells += 1

            # Draw local adaptive cell rectangle onto matrix overlay
            box_color = (53, 104, 185) if has_merge_warn else (128, 74, 69)
            cv2.rectangle(overlay, (nx0, ny0), (nx1, ny1), box_color, 1)

            # Map cell polygon back to UNMODIFIED ORIGINAL page coordinates via exact inverse homography
            rect_poly = [
                (float(nx0), float(ny0)),
                (float(nx1), float(ny0)),
                (float(nx1), float(ny1)),
                (float(nx0), float(ny1)),
            ]
            orig_poly = orig_to_rect.processed_to_original(rect_poly)
            xs_o = [p[0] for p in orig_poly]
            ys_o = [p[1] for p in orig_poly]
            ox0, oy0 = max(0.0, min(xs_o)), max(0.0, min(ys_o))
            ox1, oy1 = min(float(orig_w), max(xs_o)), min(float(orig_h), max(ys_o))

            # Crops (representation #7)
            orig_crop_bytes = b""
            enh_crop_bytes = b""
            ctx_crop_bytes = b""
            if extract_crops:
                crop_orig = rectified_bgr[ny0:ny1, nx0:nx1]
                crop_enh = rect_enh_bgr[ny0:ny1, nx0:nx1]
                pad_x = max(4, int((nx1 - nx0) * 0.35))
                pad_y = max(4, int((ny1 - ny0) * 0.35))
                crop_ctx = rectified_color[
                    max(0, ny0 - pad_y) : min(rect_h, ny1 + pad_y),
                    max(0, nx0 - pad_x) : min(rect_w, nx1 + pad_x),
                ]
                orig_crop_bytes = encode_png(crop_orig) if crop_orig.size > 0 else b""
                enh_crop_bytes = encode_png(crop_enh) if crop_enh.size > 0 else b""
                ctx_crop_bytes = encode_png(crop_ctx) if crop_ctx.size > 0 else b""

            # Measurable segmentation confidence from spacing regularity + glyph containment
            size_dev = (
                abs((nx1 - nx0) - med_cw) / max(med_cw, 1.0)
                + abs((ny1 - ny0) - med_rh) / max(med_rh, 1.0)
            ) / 2.0
            clip_penalty = 0.25 if still_clipped else 0.0
            seg_conf = round(max(0.25, min(0.98, 0.96 - size_dev * 0.35 - clip_penalty)), 3)

            # Sample median cell background hex from rectified_color (preserving color info per cell!)
            cell_roi_c = rectified_color[ny0:ny1, nx0:nx1]
            dom_hex = None
            if cell_roi_c.size > 0:
                med_bgr = np.median(cell_roi_c.reshape(-1, 3), axis=0)
                dom_hex = f"#{int(med_bgr[2]):02X}{int(med_bgr[1]):02X}{int(med_bgr[0]):02X}"

            cells.append(
                ReconstructedCell(
                    row_number=r + 1,
                    column_number=c + 1,
                    row_index=r,
                    column_index=c,
                    bbox_rectified={"x": nx0, "y": ny0, "w": max(1, nx1 - nx0), "h": max(1, ny1 - ny0)},
                    polygon_rectified=[[round(px, 2), round(py, 2)] for px, py in rect_poly],
                    bbox_original={
                        "x": round(ox0, 2),
                        "y": round(oy0, 2),
                        "w": round(max(1.0, ox1 - ox0), 2),
                        "h": round(max(1.0, oy1 - oy0), 2),
                    },
                    polygon_original=[[round(px, 2), round(py, 2)] for px, py in orig_poly],
                    segmentation_confidence=seg_conf,
                    original_crop_png=orig_crop_bytes,
                    enhanced_crop_png=enh_crop_bytes,
                    context_crop_png=ctx_crop_bytes,
                    glyph_count=len(c_glyphs),
                    is_empty_cell=is_empty,
                    has_merged_or_clipped_warning=has_merge_warn,
                    dominant_bg_hex=dom_hex,
                )
            )

    glyph_clipping_rate = round(clipped_glyphs / float(max(len(glyphs), 1)), 4)
    if glyph_clipping_rate > 0.08:
        warnings.append(
            f"Glyph boundary clipping observed on {round(glyph_clipping_rate * 100, 1)}% of detected glyphs; manual boundary review recommended."
        )

    # Determine evidence-backed matrix_type (never forcing 27x27 unless detected!)
    if matrix_type_hint:
        matrix_type = matrix_type_hint
    elif rows == 27 and cols == 27:
        matrix_type = "STANDARD_CAKRA_27X27"
    elif cols == 27 and rows != 27:
        matrix_type = "PARTIAL_OR_SPREAD_27COL_MATRIX"
    else:
        matrix_type = "DETECTED_GRID"

    quad_orig = page_mapper.processed_to_original(
        [(float(p[0]), float(p[1])) for p in quad_proc.tolist()]
    )

    spacing_stats = {
        "row_stats": row_stats,
        "col_stats": col_stats,
        "total_cells": rows * cols,
        "empty_cells_count": empty_cells_count,
        "populated_cells_count": rows * cols - empty_cells_count,
        "merged_or_clipped_warning_cells": merged_warning_cells,
        "glyph_count": len(glyphs),
        "glyph_clipping_rate": glyph_clipping_rate,
        "printed_h_lines_detected": len(printed_h),
        "printed_v_lines_detected": len(printed_v),
        "is_yellow_framed": is_yellow_framed,
        "is_standard_27x27_cakra": bool(rows == 27 and cols == 27),
    }

    return ReconstructedMatrix(
        rows=rows,
        columns=cols,
        matrix_type=matrix_type,
        source_quad_processed=[[round(float(p[0]), 2), round(float(p[1]), 2)] for p in quad_proc.tolist()],
        source_quad_original=[[round(float(p[0]), 2), round(float(p[1]), 2)] for p in quad_orig],
        rectified_bgr=rectified_bgr,
        rectified_png=encode_png(rectified_bgr),
        overlay_png=encode_png(overlay),
        row_separators=row_seps,
        col_separators=col_seps,
        row_centers=row_centers,
        col_centers=col_centers,
        cells=cells,
        transform_matrix_3x3=orig_to_rect.to_list(),
        reversibility_ok=reversibility_ok,
        reversibility_max_error_px=round(rev_err, 5),
        reconstruction_method=method,
        glyph_count=len(glyphs),
        glyph_clipping_rate=glyph_clipping_rate,
        spacing_stats=spacing_stats,
        irregular_spacing_warnings=warnings,
        detected_glyphs=[g.to_dict() for g in glyphs[:1200]],
    )
