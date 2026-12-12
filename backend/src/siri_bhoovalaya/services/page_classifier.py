"""Page classification (4 archival categories + explicit uncertainty deferral) and multi-region detection."""

from dataclasses import dataclass
import cv2
import numpy as np


@dataclass
class DetectedRegion:
    region_type: str  # CAKRA_MATRIX, NUMERICAL_SYMBOL_TABLE, KANNADA_PROSE, MARGINAL_METADATA
    polygon: list[list[float]]
    bbox: dict[str, int]
    confidence: float
    metadata: dict


@dataclass
class PageClassificationResult:
    category: str  # CAKRA_MATRIX, NUMERICAL_SYMBOL_TABLE, KANNADA_PROSE, MARGINAL_METADATA, UNCERTAIN_DEFERRED
    confidence: float
    evidence: dict
    regions: list[DetectedRegion]


def _extract_line_masks(binary_inv: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    h, w = binary_inv.shape[:2]
    h_kernel_len = max(20, w // 25)
    v_kernel_len = max(20, h // 25)
    h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (h_kernel_len, 1))
    v_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, v_kernel_len))
    h_lines = cv2.morphologyEx(binary_inv, cv2.MORPH_OPEN, h_kernel, iterations=1)
    v_lines = cv2.morphologyEx(binary_inv, cv2.MORPH_OPEN, v_kernel, iterations=1)
    return h_lines, v_lines


def _sample_dominant_colours(img_bgr: np.ndarray, bbox: dict[str, int]) -> list[str]:
    x, y, w, h = bbox["x"], bbox["y"], bbox["w"], bbox["h"]
    crop = img_bgr[y : y + h, x : x + w]
    if crop.size == 0:
        return []
    # Sample non-white, non-black saturated pixels for legend/colour-key detection
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    mask = (hsv[:, :, 1] > 55) & (hsv[:, :, 2] > 45) & (hsv[:, :, 2] < 245)
    if int(mask.sum()) < 20:
        return []
    pixels = crop[mask]
    median_bgr = np.median(pixels, axis=0).astype(int)
    hex_color = f"#{median_bgr[2]:02X}{median_bgr[1]:02X}{median_bgr[0]:02X}"
    return [hex_color]


def classify_page_and_detect_regions(
    img_bgr: np.ndarray, thresholded_inv: np.ndarray
) -> PageClassificationResult:
    """Identify page category and detect multiple distinct artifact regions on the page."""
    h, w = thresholded_inv.shape[:2]
    page_area = float(max(1, h * w))

    h_lines, v_lines = _extract_line_masks(thresholded_inv)
    intersections = cv2.bitwise_and(h_lines, v_lines)
    num_intersections, _, _, _ = cv2.connectedComponentsWithStats(intersections)
    # Subtract 1 for background label
    intersection_count = max(0, int(num_intersections) - 1)

    grid_mask = cv2.bitwise_or(h_lines, v_lines)
    grid_dilated = cv2.dilate(grid_mask, cv2.getStructuringElement(cv2.MORPH_RECT, (9, 9)), iterations=2)
    contours, _ = cv2.findContours(grid_dilated, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    regions: list[DetectedRegion] = []
    matrix_region_boxes: list[tuple[int, int, int, int]] = []

    for cnt in contours:
        x, y, cw, ch = cv2.boundingRect(cnt)
        area = cw * ch
        if area < page_area * 0.04 or cw < 60 or ch < 60:
            continue
        sub_inter = intersections[y : y + ch, x : x + cw]
        sub_count = max(0, int(cv2.connectedComponents(sub_inter)[0]) - 1)
        if sub_count < 9:
            continue
        aspect = cw / float(max(1, ch))
        is_cakra_like = 0.65 <= aspect <= 1.55 and sub_count >= 16
        rtype = "CAKRA_MATRIX" if is_cakra_like else "NUMERICAL_SYMBOL_TABLE"
        conf = min(0.98, 0.55 + min(0.4, sub_count / 200.0))
        bbox = {"x": int(x), "y": int(y), "w": int(cw), "h": int(ch)}
        poly = [[float(x), float(y)], [float(x + cw), float(y)], [float(x + cw), float(y + ch)], [float(x), float(y + ch)]]
        regions.append(
            DetectedRegion(
                region_type=rtype,
                polygon=poly,
                bbox=bbox,
                confidence=round(conf, 3),
                metadata={
                    "intersection_count": sub_count,
                    "aspect_ratio": round(aspect, 3),
                    "sampled_colours": _sample_dominant_colours(img_bgr, bbox),
                },
            )
        )
        matrix_region_boxes.append((x, y, cw, ch))

    # Mask out detected grid/table regions to inspect remaining prose & marginal metadata
    non_grid = thresholded_inv.copy()
    for x, y, cw, ch in matrix_region_boxes:
        non_grid[y : y + ch, x : x + cw] = 0

    text_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (max(12, w // 45), max(4, h // 180)))
    text_blocks = cv2.dilate(non_grid, text_kernel, iterations=2)
    t_contours, _ = cv2.findContours(text_blocks, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    prose_area = 0.0
    for cnt in t_contours:
        x, y, cw, ch = cv2.boundingRect(cnt)
        area = cw * ch
        if area < page_area * 0.002 or cw < 20 or ch < 10:
            continue
        bbox = {"x": int(x), "y": int(y), "w": int(cw), "h": int(ch)}
        poly = [[float(x), float(y)], [float(x + cw), float(y)], [float(x + cw), float(y + ch)], [float(x), float(y + ch)]]
        is_margin = (
            y < h * 0.12
            or (y + ch) > h * 0.88
            or x < w * 0.10
            or (x + cw) > w * 0.90
        ) and area < page_area * 0.08
        colours = _sample_dominant_colours(img_bgr, bbox)
        if is_margin or colours:
            regions.append(
                DetectedRegion(
                    region_type="MARGINAL_METADATA",
                    polygon=poly,
                    bbox=bbox,
                    confidence=0.72,
                    metadata={"sampled_colours": colours},
                )
            )
        elif area >= page_area * 0.015:
            prose_area += area
            regions.append(
                DetectedRegion(
                    region_type="KANNADA_PROSE",
                    polygon=poly,
                    bbox=bbox,
                    confidence=0.70,
                    metadata={"area_ratio": round(area / page_area, 4)},
                )
            )

    # Determine overall page category (explicitly deferring uncertain pages)
    has_cakra = any(r.region_type == "CAKRA_MATRIX" for r in regions)
    has_table = any(r.region_type == "NUMERICAL_SYMBOL_TABLE" for r in regions)
    has_prose = prose_area / page_area > 0.05
    has_margin = any(r.region_type == "MARGINAL_METADATA" for r in regions)

    if has_cakra:
        best = max((r.confidence for r in regions if r.region_type == "CAKRA_MATRIX"), default=0.75)
        category, confidence = "CAKRA_MATRIX", best
    elif has_table:
        best = max((r.confidence for r in regions if r.region_type == "NUMERICAL_SYMBOL_TABLE"), default=0.70)
        category, confidence = "NUMERICAL_SYMBOL_TABLE", best
    elif has_prose:
        category, confidence = "KANNADA_PROSE", min(0.88, 0.55 + (prose_area / page_area))
    elif has_margin:
        category, confidence = "MARGINAL_METADATA", 0.65
    else:
        category, confidence = "UNCERTAIN_DEFERRED", 0.0

    return PageClassificationResult(
        category=category,
        confidence=round(float(confidence), 3),
        evidence={
            "intersection_count": intersection_count,
            "detected_region_count": len(regions),
            "prose_area_ratio": round(prose_area / page_area, 4),
        },
        regions=regions,
    )
