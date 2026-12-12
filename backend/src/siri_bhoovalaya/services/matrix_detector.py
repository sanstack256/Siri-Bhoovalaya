"""Adaptive matrix detection, perspective rectification, grid reconstruction, and cell segmentation.

Follows the 18-step reconstruction sequence without forcing fixed 27x27 dimensions.
Supports complete, incomplete, irregular, non-square, and multi-matrix pages.
"""

from dataclasses import dataclass
import cv2
import numpy as np

from siri_bhoovalaya.services.image_pipeline import (
    CoordinateMapper,
    adaptive_threshold,
    encode_png,
    normalize_illumination,
    order_quad_points,
    rectify_perspective,
    to_grayscale,
)


@dataclass
class SegmentedCell:
    row_index: int  # 0-based
    column_index: int  # 0-based
    row_number: int  # 1-based display
    column_number: int  # 1-based display
    bbox: dict[str, int]  # in rectified image
    polygon: list[list[float]]  # in rectified image
    original_coords: dict  # mapped back to original page
    rectified_coords: dict
    original_crop_png: bytes
    enhanced_crop_png: bytes
    context_crop_png: bytes
    segmentation_confidence: float


@dataclass
class ReconstructedMatrix:
    matrix_type: str  # STANDARD_CAKRA_27X27, DETECTED_GRID, IRREGULAR_GRID, TABLE_GRID
    rows: int
    columns: int
    source_quad: list[list[float]]
    rectified_png: bytes
    rectified_width: int
    rectified_height: int
    row_separators: list[int]
    col_separators: list[int]
    spacing_regularity: dict
    warnings: list[str]
    coordinate_mapper: CoordinateMapper
    reversibility_ok: bool
    cells: list[SegmentedCell]


def _cluster_1d_peaks(signal: np.ndarray, min_distance: int, threshold_ratio: float = 0.25) -> list[int]:
    """Cluster 1D projection peaks representing grid lines without forcing uniform spacing."""
    if signal.size == 0:
        return []
    max_val = float(signal.max())
    if max_val <= 0:
        return []

    thresh = max_val * threshold_ratio
    above = np.where(signal >= thresh)[0]
    if above.size == 0:
        return []

    clusters: list[list[int]] = [[int(above[0])]]
    for idx in above[1:]:
        if int(idx) - clusters[-1][-1] <= max(2, min_distance // 3):
            clusters[-1].append(int(idx))
        else:
            clusters.append([int(idx)])

    peaks: list[int] = []
    for cl in clusters:
        weights = signal[cl]
        center = int(round(float(np.average(cl, weights=weights))))
        if not peaks or (center - peaks[-1]) >= min_distance:
            peaks.append(center)
        else:
            # Keep stronger peak when two candidates are too close
            if signal[center] > signal[peaks[-1]]:
                peaks[-1] = center
    return peaks


def _estimate_quad_from_region(
    thresholded_inv: np.ndarray, bbox: dict[str, int]
) -> list[list[float]]:
    """Estimate quadrilateral corners of a matrix region using contour approximation with bbox fallback."""
    x, y, w, h = bbox["x"], bbox["y"], bbox["w"], bbox["h"]
    pad = max(4, min(w, h) // 40)
    x0 = max(0, x - pad)
    y0 = max(0, y - pad)
    x1 = min(thresholded_inv.shape[1], x + w + pad)
    y1 = min(thresholded_inv.shape[0], y + h + pad)
    roi = thresholded_inv[y0:y1, x0:x1]

    dilated = cv2.dilate(roi, cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5)), iterations=2)
    contours, _ = cv2.findContours(dilated, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if contours:
        largest = max(contours, key=cv2.contourArea)
        peri = cv2.arcLength(largest, True)
        approx = cv2.approxPolyDP(largest, 0.02 * peri, True)
        if len(approx) == 4 and cv2.contourArea(approx) >= 0.55 * (w * h):
            pts = approx.reshape(4, 2).astype(np.float32)
            pts[:, 0] += x0
            pts[:, 1] += y0
            ordered = order_quad_points(pts)
            return [[round(float(p[0]), 2), round(float(p[1]), 2)] for p in ordered]

    return [
        [float(x), float(y)],
        [float(x + w), float(y)],
        [float(x + w), float(y + h)],
        [float(x), float(y + h)],
    ]


def _evaluate_spacing_regularity(separators: list[int], axis_name: str) -> tuple[dict, list[str]]:
    warnings: list[str] = []
    if len(separators) < 2:
        return {"count": 0, "mean_px": 0.0, "std_px": 0.0, "cv": 0.0}, [
            f"Insufficient {axis_name} separators detected."
        ]
    diffs = np.diff(separators).astype(np.float64)
    mean_d = float(diffs.mean())
    std_d = float(diffs.std())
    cv = std_d / mean_d if mean_d > 1e-6 else 0.0
    if cv > 0.28:
        warnings.append(
            f"Irregular {axis_name} spacing detected (CV={cv:.2f}); preserving adaptive boundaries without forced normalization."
        )
    # Detect potential missing internal line (gap > 1.75x median)
    med_d = float(np.median(diffs))
    large_gaps = [int(i) for i, d in enumerate(diffs) if med_d > 0 and d > 1.75 * med_d]
    if large_gaps:
        warnings.append(
            f"Possible missing {axis_name} grid boundary at span index(es): {large_gaps[:10]}."
        )
    return {
        "count": len(diffs),
        "mean_px": round(mean_d, 2),
        "median_px": round(med_d, 2),
        "std_px": round(std_d, 2),
        "cv": round(cv, 4),
        "large_gap_indices": large_gaps,
    }, warnings


def reconstruct_matrix_from_region(
    original_page_bgr: np.ndarray,
    preprocessed_bgr: np.ndarray,
    thresholded_inv: np.ndarray,
    region_bbox: dict[str, int],
    page_mapper: CoordinateMapper,
) -> ReconstructedMatrix | None:
    """Reconstruct grid geometry and segment cells for a detected matrix region."""
    quad = _estimate_quad_from_region(thresholded_inv, region_bbox)
    rectified_bgr, homography = rectify_perspective(preprocessed_bgr, quad)
    matrix_mapper = page_mapper.compose(homography)

    rh, rw = rectified_bgr.shape[:2]
    gray = to_grayscale(rectified_bgr)
    thresh = adaptive_threshold(gray)

    # Morphological line extraction inside rectified matrix
    h_k = cv2.getStructuringElement(cv2.MORPH_RECT, (max(18, rw // 18), 1))
    v_k = cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(18, rh // 18)))
    h_lines = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, h_k, iterations=1)
    v_lines = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, v_k, iterations=1)

    row_proj = h_lines.sum(axis=1).astype(np.float64) / 255.0
    col_proj = v_lines.sum(axis=0).astype(np.float64) / 255.0

    min_row_dist = max(8, rh // 45)
    min_col_dist = max(8, rw // 45)

    row_seps = _cluster_1d_peaks(row_proj, min_distance=min_row_dist, threshold_ratio=0.22)
    col_seps = _cluster_1d_peaks(col_proj, min_distance=min_col_dist, threshold_ratio=0.22)

    # Ensure outer borders are included if lines are close to edges
    if not row_seps or row_seps[0] > min_row_dist:
        row_seps = [0] + row_seps
    if row_seps[-1] < rh - min_row_dist:
        row_seps = row_seps + [rh - 1]

    if not col_seps or col_seps[0] > min_col_dist:
        col_seps = [0] + col_seps
    if col_seps[-1] < rw - min_col_dist:
        col_seps = col_seps + [rw - 1]

    rows = len(row_seps) - 1
    cols = len(col_seps) - 1
    if rows < 2 or cols < 2:
        return None

    row_reg, row_warns = _evaluate_spacing_regularity(row_seps, "row")
    col_reg, col_warns = _evaluate_spacing_regularity(col_seps, "column")
    warnings = row_warns + col_warns

    if rows == 27 and cols == 27:
        matrix_type = "STANDARD_CAKRA_27X27"
    elif row_reg["cv"] > 0.28 or col_reg["cv"] > 0.28:
        matrix_type = "IRREGULAR_GRID"
    elif rows != cols:
        matrix_type = "TABLE_GRID"
    else:
        matrix_type = "DETECTED_GRID"

    # Enhanced version of rectified image for enhanced cell crops (colour original preserved!)
    rectified_enhanced = normalize_illumination(rectified_bgr)

    # Verify coordinate reversibility across corners and center
    orig_h, orig_w = original_page_bgr.shape[:2]
    sample_orig_pts = [
        (quad[0][0], quad[0][1]),
        (quad[2][0], quad[2][1]),
        ((quad[0][0] + quad[2][0]) / 2.0, (quad[0][1] + quad[2][1]) / 2.0),
    ]
    reversibility_ok = matrix_mapper.check_reversibility(sample_orig_pts, tol_px=1.0)

    cells: list[SegmentedCell] = []
    for r in range(rows):
        y0, y1 = row_seps[r], row_seps[r + 1]
        cell_h = max(1, y1 - y0)
        for c in range(cols):
            x0, x1 = col_seps[c], col_seps[c + 1]
            cell_w = max(1, x1 - x0)

            # Small adaptive padding (+2px) so marks touching grid lines are preserved
            pad_x = min(3, max(1, cell_w // 18))
            pad_y = min(3, max(1, cell_h // 18))
            cx0 = max(0, x0 - pad_x)
            cy0 = max(0, y0 - pad_y)
            cx1 = min(rw, x1 + pad_x)
            cy1 = min(rh, y1 + pad_y)

            # Context crop (+35% margin) for human reviewer orientation
            ctx_x0 = max(0, x0 - int(cell_w * 0.35))
            ctx_y0 = max(0, y0 - int(cell_h * 0.35))
            ctx_x1 = min(rw, x1 + int(cell_w * 0.35))
            ctx_y1 = min(rh, y1 + int(cell_h * 0.35))

            orig_crop = rectified_bgr[cy0:cy1, cx0:cx1]
            enh_crop = rectified_enhanced[cy0:cy1, cx0:cx1]
            ctx_crop = rectified_bgr[ctx_y0:ctx_y1, ctx_x0:ctx_x1]

            rect_poly = [
                [float(x0), float(y0)],
                [float(x1), float(y0)],
                [float(x1), float(y1)],
                [float(x0), float(y1)],
            ]
            orig_poly = matrix_mapper.map_polygon_to_original(rect_poly)
            orig_xs = [p[0] for p in orig_poly]
            orig_ys = [p[1] for p in orig_poly]
            orig_bbox = {
                "x": round(max(0.0, min(orig_xs)), 2),
                "y": round(max(0.0, min(orig_ys)), 2),
                "w": round(min(float(orig_w), max(orig_xs)) - max(0.0, min(orig_xs)), 2),
                "h": round(min(float(orig_h), max(orig_ys)) - max(0.0, min(orig_ys)), 2),
            }

            # Local segmentation confidence based on regularity of this cell's width & height
            w_ratio = cell_w / max(1.0, col_reg["median_px"])
            h_ratio = cell_h / max(1.0, row_reg["median_px"])
            dev = abs(1.0 - w_ratio) + abs(1.0 - h_ratio)
            seg_conf = max(0.25, min(0.99, 0.96 - dev * 0.35))

            cells.append(
                SegmentedCell(
                    row_index=r,
                    column_index=c,
                    row_number=r + 1,
                    column_number=c + 1,
                    bbox={"x": int(x0), "y": int(y0), "w": int(cell_w), "h": int(cell_h)},
                    polygon=rect_poly,
                    original_coords={"bbox": orig_bbox, "polygon": orig_poly},
                    rectified_coords={
                        "bbox": {"x": int(x0), "y": int(y0), "w": int(cell_w), "h": int(cell_h)},
                        "polygon": rect_poly,
                    },
                    original_crop_png=encode_png(orig_crop),
                    enhanced_crop_png=encode_png(enh_crop),
                    context_crop_png=encode_png(ctx_crop),
                    segmentation_confidence=round(seg_conf, 3),
                )
            )

    return ReconstructedMatrix(
        matrix_type=matrix_type,
        rows=rows,
        columns=cols,
        source_quad=quad,
        rectified_png=encode_png(rectified_bgr),
        rectified_width=rw,
        rectified_height=rh,
        row_separators=row_seps,
        col_separators=col_seps,
        spacing_regularity={"rows": row_reg, "columns": col_reg},
        warnings=warnings,
        coordinate_mapper=matrix_mapper,
        reversibility_ok=reversibility_ok,
        cells=cells,
    )
