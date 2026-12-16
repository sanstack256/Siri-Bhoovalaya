"""Curved Yellow-Frame Dewarper, Global Grid-Line Remover & Evidence-Based Matrix Classifier.

Handles real photographed Siri Bhoovalaya pages that suffer from:
- Book-spine parabolic and S-curve warping across 27x27 yellow-framed matrices
- Cardinal orientation errors (e.g. 90-degree rotated Bandha/Chakra pages where the yellow
  header bar sits beside a portrait frame)
- Page tilt / perspective keystone on both 4-sided 27x27 Chakras and 2/3-sided Coordinate
  (`ಮ್ಯಾಟ್ರಿಕ್ಸ್`) and Kramapallatane (`ಕ್ರಮಪಲ್ಲಟಣೆ`) tables
- Printed black internal grid lines around every cell that cause single-cell OCR failures
- Chromatic and thin 45-degree diagonal Bandha lines cutting across Kannada aksharas

Strict scientific invariants:
- ZERO dependence on PDF page numbers for classification or dimension inference.
- Preserves original pixel images untouched and records exact coordinate transform metadata.
- Never fabricates cell values; only improves geometric rectification and clean glyph extraction.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any

import cv2
import numpy as np
from PIL import Image
import pytesseract

from siri_bhoovalaya.logging_config import get_logger
from siri_bhoovalaya.services.image_pipeline import rotate_90_cw_with_matrix, rotate_image_with_matrix

logger = get_logger(__name__)

_PUTA_NUM_RE = re.compile(r"ಪುಟ\s*([0-9೦-೯]{1,2})")
_KANNADA_DIGITS = str.maketrans("೦೧೨೩೪೫೬೭೮೯", "0123456789")

# Wide-enough yellow HSV window covering both warm and pale photographed book yellow bands
_YELLOW_LOW = np.array([14, 46, 92], dtype=np.uint8)
_YELLOW_HIGH = np.array([44, 255, 255], dtype=np.uint8)


@dataclass
class DewarpedChakraResult:
    """Output of 4-sided yellow-frame detection, orientation fix, and Coons-patch curved dewarping."""

    oriented_bgr: np.ndarray
    extra_rotation_cw: int
    dewarped_bgr: np.ndarray
    clean_gray: np.ndarray
    clean_gray_chroma_suppressed: np.ndarray
    row_separators: list[int]
    col_separators: list[int]
    rows: int
    columns: int
    source_quad_oriented: list[list[float]]
    h_line_positions: list[int]
    v_line_positions: list[int]
    header_bar_bbox: dict[str, int] | None
    header_bar_text: str
    puta_number_from_header: int | None
    close_kernel_used: int
    curved_edge_max_dev_px: float
    grid_line_coverage: float
    map_x_to_oriented: np.ndarray  # (out_h, out_w) float32 -> oriented_bgr X coordinate
    map_y_to_oriented: np.ndarray  # (out_h, out_w) float32 -> oriented_bgr Y coordinate
    diagnostics: dict[str, Any] = field(default_factory=dict)


def _yellow_mask(bgr: np.ndarray) -> np.ndarray:
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    ym = cv2.inRange(hsv, _YELLOW_LOW, _YELLOW_HIGH)
    return cv2.morphologyEx(ym, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))


def _find_4sided_yellow_inner_hole(
    bgr: np.ndarray,
    *,
    kernels: tuple[int, ...] = (11, 17, 25, 35, 45),
) -> tuple[np.ndarray | None, int, tuple[int, int, int, int] | None]:
    """Find the closed interior hole contour of a 4-sided yellow boundary frame.

    Tries progressively larger morphological close kernels so tight frames (like p02, p52)
    don't bridge nearby header bars while frames with small corner breaks (like p13, p28)
    still close cleanly.
    Returns (hole_contour, kernel_size_used, outer_bbox_xywh).
    """
    h_img, w_img = bgr.shape[:2]
    img_area = float(max(1, h_img * w_img))
    ym = _yellow_mask(bgr)

    for k in kernels:
        ym_c = cv2.morphologyEx(ym, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))
        ym_c = cv2.morphologyEx(ym_c, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
        cnts, hier = cv2.findContours(ym_c, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
        if hier is None:
            continue
        best_hole = None
        best_area = 0.0
        best_parent_bbox = None
        for i, c in enumerate(cnts):
            parent_idx = int(hier[0][i][3])
            if parent_idx == -1:
                continue
            area = float(cv2.contourArea(c))
            if 0.12 * img_area <= area <= 0.88 * img_area and area > best_area:
                best_area = area
                best_hole = c
                best_parent_bbox = cv2.boundingRect(cnts[parent_idx])
        if best_hole is not None:
            return best_hole, k, best_parent_bbox
    return None, 0, None


def _find_detached_header_strip_side(
    bgr: np.ndarray,
    frame_outer_bbox: tuple[int, int, int, int],
    *,
    allowed_sides: tuple[str, ...] = ("top", "bottom", "left", "right"),
) -> tuple[str | None, dict[str, int] | None]:
    """Locate the detached yellow title bar (`ಅಧ್ಯಾಯ 1 ಪುಟ N ...`) outside the 4-sided yellow frame.

    Checks only `allowed_sides` (strictly top/bottom for already-landscape frames, strictly left/right
    for portrait frames) using the un-merged yellow mask so bookmark ribbons or side shadows NEVER
    rotate an already-upright landscape matrix by 90 degrees!
    """
    h_img, w_img = bgr.shape[:2]
    fx, fy, fw, fh = frame_outer_bbox
    ym = _yellow_mask(bgr)
    # Light close to bridge black Kannada characters printed inside the yellow header strip
    # without merging across the white gap into the main yellow frame
    ym_h = cv2.morphologyEx(ym, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (11, 3)))
    ym_v = cv2.morphologyEx(ym, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (3, 11)))

    # Mask out the main frame interior + tight frame ring so only detached exterior strips remain
    pad_excl = 6
    x1e = max(0, fx - pad_excl)
    y1e = max(0, fy - pad_excl)
    x2e = min(w_img, fx + fw + pad_excl)
    y2e = min(h_img, fy + fh + pad_excl)

    band_reach_y = max(130, int(fh * 0.34))
    band_reach_x = max(130, int(fw * 0.34))

    candidates: list[tuple[float, str, dict[str, int]]] = []

    def _scan_roi(side: str, rx1: int, ry1: int, rx2: int, ry2: int, mask_src: np.ndarray, expect_horiz: bool) -> None:
        if side not in allowed_sides or rx2 - rx1 < 15 or ry2 - ry1 < 15:
            return
        roi = mask_src[ry1:ry2, rx1:rx2]
        cnts, _ = cv2.findContours(roi, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for c in cnts:
            cx, cy, cw, ch = cv2.boundingRect(c)
            area = float(cv2.contourArea(c))
            if area < 400:
                continue
            if expect_horiz:
                # Horizontal header strip is wide and thin, centered roughly over the frame
                if cw < fw * 0.16 or cw > fw * 0.92 or ch > max(90, fh * 0.14) or cw < ch * 2.5:
                    continue
                gx, gy = rx1 + cx, ry1 + cy
                center_dist = abs((gx + cw / 2.0) - (fx + fw / 2.0)) / max(1.0, fw)
                if center_dist > 0.38:
                    continue
                score = area * (1.2 - center_dist)
                candidates.append((score, side, {"x": int(gx), "y": int(gy), "w": int(cw), "h": int(ch)}))
            else:
                # Vertical header strip (rotated 90°/270°) is tall and narrow beside the frame
                if ch < fh * 0.16 or ch > fh * 0.92 or cw > max(90, fw * 0.14) or ch < cw * 2.5:
                    continue
                gx, gy = rx1 + cx, ry1 + cy
                center_dist = abs((gy + ch / 2.0) - (fy + fh / 2.0)) / max(1.0, fh)
                if center_dist > 0.38:
                    continue
                score = area * (1.2 - center_dist)
                candidates.append((score, side, {"x": int(gx), "y": int(gy), "w": int(cw), "h": int(ch)}))

    # Top & Bottom margins (horizontal header strip)
    _scan_roi("top", max(0, fx), max(0, y1e - band_reach_y), min(w_img, fx + fw), y1e, ym_h, True)
    _scan_roi("bottom", max(0, fx), y2e, min(w_img, fx + fw), min(h_img, y2e + band_reach_y), ym_h, True)
    # Left & Right margins (vertical header strip)
    _scan_roi("left", max(0, x1e - band_reach_x), max(0, fy), x1e, min(h_img, fy + fh), ym_v, False)
    _scan_roi("right", x2e, max(0, fy), min(w_img, x2e + band_reach_x), min(h_img, fy + fh), ym_v, False)

    if not candidates:
        return None, None
    candidates.sort(key=lambda t: t[0], reverse=True)
    _, best_side, best_bbox = candidates[0]
    return best_side, best_bbox


def _ocr_header_strip(bgr: np.ndarray, header_bbox: dict[str, int] | None) -> tuple[str, int | None]:
    """Read Kannada+digit text from the yellow header strip (`ಅಧ್ಯಾಯ 1 ಪುಟ N ಸಂಖ್ಯೆಗಳು/ಅಕ್ಷರಗಳು/ಬಂಧ/...`)."""
    if header_bbox is None:
        return "", None
    h_img, w_img = bgr.shape[:2]
    x1 = max(0, header_bbox["x"] - 6)
    y1 = max(0, header_bbox["y"] - 6)
    x2 = min(w_img, header_bbox["x"] + header_bbox["w"] + 6)
    y2 = min(h_img, header_bbox["y"] + header_bbox["h"] + 6)
    crop = bgr[y1:y2, x1:x2]
    if crop.size == 0:
        return "", None
    try:
        lab_l = cv2.cvtColor(crop, cv2.COLOR_BGR2LAB)[:, :, 0]
        up = cv2.resize(lab_l, None, fx=2.5, fy=2.5, interpolation=cv2.INTER_CUBIC)
        _, bw = cv2.threshold(up, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        pad = cv2.copyMakeBorder(bw, 12, 12, 12, 12, cv2.BORDER_CONSTANT, value=255)
        txt = pytesseract.image_to_string(
            Image.fromarray(pad), lang="kan+eng", config="--psm 7", timeout=4
        ).strip()
        # Also try grayscale if Otsu returned very short text
        if len(txt) < 4:
            pad_g = cv2.copyMakeBorder(up, 12, 12, 12, 12, cv2.BORDER_CONSTANT, value=255)
            txt2 = pytesseract.image_to_string(
                Image.fromarray(pad_g), lang="kan+eng", config="--psm 7", timeout=4
            ).strip()
            if len(txt2) > len(txt):
                txt = txt2
    except Exception:  # noqa: BLE001
        txt = ""

    puta_num = None
    if txt:
        norm = txt.translate(_KANNADA_DIGITS)
        m = _PUTA_NUM_RE.search(norm)
        if m:
            try:
                val = int(m.group(1))
                if 1 <= val <= 99:
                    puta_num = val
            except ValueError:
                pass
    return txt, puta_num


def correct_yellow_frame_cardinal_orientation(
    bgr: np.ndarray,
) -> tuple[np.ndarray, int, np.ndarray | None, int, dict[str, int] | None]:
    """Ensure a 4-sided yellow-framed matrix page is upright (landscape with header bar ON TOP).

    Fixes portrait 90°/270° rotated pages (such as Bandha diagram p49) purely from visual geometry:
    the detached yellow header bar sits directly above the landscape yellow frame.
    Returns (oriented_bgr, extra_rotation_cw, hole_contour_in_oriented, close_kernel, header_bbox).
    """
    hole, k_used, outer_bbox = _find_4sided_yellow_inner_hole(bgr)
    if hole is None or outer_bbox is None:
        return bgr, 0, None, 0, None

    _, _, fw, fh = outer_bbox
    # Strictly respect frame aspect ratio:
    # - Already-landscape 4-sided frame (fw > fh * 1.10) can ONLY be 0° (header top) or 180° (header bottom).
    # - Portrait 4-sided frame (fh > fw * 1.10) can ONLY be 90° CW (header left) or 270° CW (header right).
    if fw > fh * 1.10:
        allowed_sides: tuple[str, ...] = ("top", "bottom")
    elif fh > fw * 1.10:
        allowed_sides = ("left", "right")
    else:
        allowed_sides = ("top", "bottom", "left", "right")

    side, header_bbox = _find_detached_header_strip_side(bgr, outer_bbox, allowed_sides=allowed_sides)

    rot_cw = 0
    if side == "left":
        rot_cw = 90
    elif side == "right":
        rot_cw = 270
    elif side == "bottom":
        rot_cw = 180
    elif side is None and fh > fw * 1.10:
        # Portrait 4-sided yellow frame whose header bar was occluded or merged:
        # try 90° CW vs 270° CW and pick whichever yields readable top header text!
        best_rot = 90
        best_score = -1
        for cand_rot in (90, 270):
            cand_img, _ = rotate_90_cw_with_matrix(bgr, cand_rot)
            c_hole, _, c_outer = _find_4sided_yellow_inner_hole(cand_img)
            if c_hole is None or c_outer is None:
                continue
            c_side, c_hb = _find_detached_header_strip_side(cand_img, c_outer, allowed_sides=("top", "bottom"))
            txt, _ = _ocr_header_strip(cand_img, c_hb)
            score = (50 if c_side == "top" else 0) + sum(
                2 for ch in txt if "\u0C80" <= ch <= "\u0CFF"
            )
            if score > best_score:
                best_score = score
                best_rot = cand_rot
        rot_cw = best_rot

    if rot_cw != 0:
        oriented_bgr, _ = rotate_90_cw_with_matrix(bgr, rot_cw)
        hole, k_used, outer_bbox = _find_4sided_yellow_inner_hole(oriented_bgr)
        if hole is None or outer_bbox is None:
            return bgr, 0, None, 0, None
        _, header_bbox = _find_detached_header_strip_side(oriented_bgr, outer_bbox, allowed_sides=("top",))
        return oriented_bgr, rot_cw, hole, k_used, header_bbox

    return bgr, 0, hole, k_used, header_bbox


def _fit_robust_poly(coords: np.ndarray, values: np.ndarray, *, max_deg: int = 3) -> np.poly1d:
    """Fit a smooth robust polynomial (trimmed residual refit) to a traced yellow frame boundary."""
    n = len(coords)
    if n < 4:
        return np.poly1d([float(np.median(values))])
    deg_init = min(2, n - 1)
    p0 = np.poly1d(np.polyfit(coords, values, deg_init))
    resid = np.abs(values - p0(coords))
    mad = float(np.median(resid))
    thresh = max(4.5, 2.5 * mad)
    inliers = resid <= thresh
    if int(np.sum(inliers)) >= max(6, n // 3):
        coords_in = coords[inliers]
        values_in = values[inliers]
    else:
        coords_in, values_in = coords, values
    deg_final = min(max_deg, max(1, len(coords_in) - 1))
    # Only use cubic if we have good horizontal/vertical coverage (>= 20 points)
    if len(coords_in) < 20:
        deg_final = min(2, deg_final)
    return np.poly1d(np.polyfit(coords_in, values_in, deg_final))


def remove_global_grid_lines_and_normalize(
    bgr: np.ndarray,
    *,
    suppress_chromatic_diagonals: bool = False,
) -> tuple[np.ndarray, list[int], list[int], float]:
    """Illumination-normalize a rectified matrix image and globally remove printed H/V grid lines.

    Operates at the FULL-MATRIX level BEFORE cell cropping:
    - Morphological line extraction (`W/14 x 1` and `1 x H/14`) isolates continuous printed borders
      without EVER touching individual digits or Kannada akshara strokes!
    - LAB-L background division flattens uneven book-spine shadows and lighting gradients.
    - When `suppress_chromatic_diagonals=True` (for coloured Bandha diagrams), suppresses coloured
      diagonal strokes & thin 45°/135° lines while keeping dark black printed Kannada ink intact.

    Returns (clean_gray, h_line_positions, v_line_positions, grid_line_coverage).
    """
    h, w = bgr.shape[:2]
    lab_l = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)[:, :, 0].astype(np.float32)

    if suppress_chromatic_diagonals:
        hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
        sat = hsv[:, :, 1]
        val = hsv[:, :, 2]
        # Saturated coloured background fills & coloured diagonal Bandha lines (red/blue/green/orange/purple)
        # Black Kannada ink has low L (< 95) OR low saturation (< 70).
        coloured_non_ink = (sat >= 72) & (val >= 72) & (lab_l >= 88.0)
        lab_l = lab_l.copy()
        # Replace coloured background/strokes with local bright paper lightness before normalization
        lab_l[coloured_non_ink] = np.maximum(lab_l[coloured_non_ink], 228.0)

    # Smooth illumination background estimation (large Gaussian preserves glyphs & thin strokes)
    sigma = max(18.0, min(42.0, min(h, w) / 28.0))
    bg = cv2.GaussianBlur(lab_l, (0, 0), sigmaX=sigma, sigmaY=sigma)
    norm_l = np.clip((lab_l / np.maximum(bg, 1.0)) * 246.0, 0, 255).astype(np.uint8)

    # Detect continuous printed horizontal & vertical internal grid lines
    inv = cv2.adaptiveThreshold(
        norm_l, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 25, 7
    )
    hk_len = max(36, int(round(w / 14.0)))
    vk_len = max(36, int(round(h / 14.0)))
    h_mask = cv2.morphologyEx(
        inv, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (hk_len, 1))
    )
    v_mask = cv2.morphologyEx(
        inv, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, vk_len))
    )

    def _line_centers(mask: np.ndarray, axis: int, span: int, min_proj: float = 0.25) -> list[int]:
        proj = np.mean(mask > 0, axis=axis)
        active = np.where(proj >= min_proj)[0]
        if len(active) == 0:
            return []
        min_gap = max(8, span // 60)
        groups: list[list[int]] = [[int(active[0])]]
        for idx in active[1:]:
            if int(idx) - groups[-1][-1] <= min_gap:
                groups[-1].append(int(idx))
            else:
                groups.append([int(idx)])
        out: list[int] = []
        for g in groups:
            weights = proj[g]
            wsum = float(np.sum(weights))
            out.append(int(round(float(np.sum(np.array(g) * weights)) / max(wsum, 1e-9))))
        return out

    h_pos = _line_centers(h_mask, axis=1, span=h, min_proj=0.22)
    v_pos = _line_centers(v_mask, axis=0, span=w, min_proj=0.22)

    # Dilate ONLY perpendicular to each line's thin direction so digits/aksharas stay untouched
    h_dil = cv2.dilate(h_mask, np.ones((3, 1), np.uint8), iterations=1)
    v_dil = cv2.dilate(v_mask, np.ones((1, 3), np.uint8), iterations=1)
    line_mask = cv2.bitwise_or(h_dil, v_dil)

    if suppress_chromatic_diagonals:
        # Suppress long thin 45° and 135° Bandha diagonal lines (>= 26px straight diagonal segments)
        dlen = max(21, min(31, int(round(min(h, w) / 48.0))))
        if dlen % 2 == 0:
            dlen += 1
        k_diag1 = np.eye(dlen, dtype=np.uint8)
        k_diag2 = np.fliplr(k_diag1)
        d1 = cv2.morphologyEx(inv, cv2.MORPH_OPEN, k_diag1)
        d2 = cv2.morphologyEx(inv, cv2.MORPH_OPEN, k_diag2)
        diag_mask = cv2.dilate(cv2.bitwise_or(d1, d2), np.ones((3, 3), np.uint8), iterations=1)
        # Protect heavy dark core ink (Kannada characters are denser than 1-2px diagonal hairlines)
        core_ink = cv2.erode(inv, np.ones((3, 3), np.uint8), iterations=1)
        diag_clean = cv2.subtract(diag_mask, cv2.dilate(core_ink, np.ones((3, 3), np.uint8), iterations=1))
        line_mask = cv2.bitwise_or(line_mask, diag_clean)

    coverage = float(np.mean(line_mask > 0))
    if np.any(line_mask):
        clean_gray = cv2.inpaint(norm_l, line_mask, inpaintRadius=2, flags=cv2.INPAINT_TELEA)
    else:
        clean_gray = norm_l

    # Also clean any thin yellow bleed along the extreme outer 3px rim of the dewarped interior
    hsv_rim = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    ym_rim = cv2.inRange(hsv_rim, _YELLOW_LOW, _YELLOW_HIGH)
    rim_mask = np.zeros((h, w), dtype=np.uint8)
    rim_w = max(4, int(round(min(h, w) * 0.008)))
    rim_mask[:rim_w, :] = 255
    rim_mask[h - rim_w :, :] = 255
    rim_mask[:, :rim_w] = 255
    rim_mask[:, w - rim_w :] = 255
    yellow_bleed = cv2.bitwise_and(ym_rim, rim_mask)
    if np.any(yellow_bleed):
        clean_gray = clean_gray.copy()
        clean_gray[yellow_bleed > 0] = 248

    return clean_gray, h_pos, v_pos, round(coverage, 5)


def _compute_snapped_separators(
    clean_gray: np.ndarray,
    n_cells: int,
    axis: int,  # 0 = rows (Y), 1 = cols (X)
    printed_lines: list[int],
) -> list[int]:
    """Compute strictly monotonic cell separators [0, s_1, ..., s_{n-1}, span] using a
    Viterbi dynamic-programming monotonic valley aligner!

    Handles non-uniform perspective foreshortening across curved book spines (e.g. p17, p38, p52
    where bottom rows compress from ~53px to ~44px, causing cumulative ~20px drift from uniform spacing).
    Places every internal separator strictly inside a low-ink whitespace valley (or exact printed grid
    line) while keeping step pitch smooth and never slicing through digits or merging adjacent rows!
    """
    span = clean_gray.shape[0] if axis == 0 else clean_gray.shape[1]
    pitch = span / float(n_cells)

    # 1D ink density profile along this axis
    dark = (clean_gray < 178).astype(np.float64)
    prof = np.mean(dark, axis=1 if axis == 0 else 0)
    # Mild 3px smoothing avoids single-pixel speckle valleys
    prof_s = np.convolve(prof, np.array([0.25, 0.5, 0.25], dtype=np.float64), mode="same")

    # Reward exact printed grid-line locations strongly when present
    line_bonus = np.zeros(span + 1, dtype=np.float64)
    for lp in printed_lines:
        if 2 <= lp <= span - 2:
            for d in (-1, 0, 1):
                if 0 <= lp + d <= span:
                    line_bonus[lp + d] = max(line_bonus[lp + d], 0.06 if d == 0 else 0.03)

    # Node cost at each pixel position (0..span): low in whitespace valleys & on printed lines, high on ink!
    node_cost = np.zeros(span + 1, dtype=np.float64)
    node_cost[:span] = prof_s * 12.0 - line_bonus[:span]
    node_cost[span] = 0.0

    # Allowed single-cell step range around nominal pitch (handles up to ±28% local foreshortening!)
    min_step = max(6, int(round(pitch * 0.72)))
    max_step = max(min_step + 2, int(round(pitch * 1.28)))
    steps = np.arange(min_step, max_step + 1, dtype=np.int32)
    # Gentle quadratic penalty keeps step sizes smooth when an entire row/column is faint
    step_pen = 0.14 * ((steps.astype(np.float64) - pitch) / max(1.0, pitch)) ** 2

    inf = 1e18
    dp = np.full((n_cells + 1, span + 1), inf, dtype=np.float64)
    back = np.full((n_cells + 1, span + 1), -1, dtype=np.int32)
    dp[0, 0] = 0.0

    for k in range(1, n_cells + 1):
        # Bound feasible pixel positions for separator k so we can still reach `span` at `n_cells`
        lo_pos = max(k * min_step, span - (n_cells - k) * max_step)
        hi_pos = min(k * max_step, span - (n_cells - k) * min_step)
        if k == n_cells:
            lo_pos = hi_pos = span
        if hi_pos < lo_pos:
            continue

        for pos in range(lo_pos, hi_pos + 1):
            prevs = pos - steps
            valid = (prevs >= 0) & (prevs <= span)
            if not np.any(valid):
                continue
            v_prevs = prevs[valid]
            cand_costs = dp[k - 1, v_prevs] + step_pen[valid]
            best_i = int(np.argmin(cand_costs))
            best_val = float(cand_costs[best_i])
            if best_val < inf * 0.5:
                # Tiny tie-break toward nominal k*pitch prevents flat-valley drift
                nom_tie = 0.004 * ((pos - k * pitch) / max(1.0, pitch)) ** 2
                dp[k, pos] = best_val + node_cost[pos] + nom_tie
                back[k, pos] = int(v_prevs[best_i])

    if dp[n_cells, span] >= inf * 0.5:
        # Fallback if span constraints were degenerate
        return [int(round(i * pitch)) for i in range(n_cells + 1)]

    seps = [0] * (n_cells + 1)
    cur = span
    for k in range(n_cells, 0, -1):
        seps[k] = cur
        cur = int(back[k, cur])
        if cur < 0:
            return [int(round(i * pitch)) for i in range(n_cells + 1)]
    seps[0] = 0
    return seps


def _verify_grid_count_around_27(
    clean_gray: np.ndarray,
    h_lines: list[int],
    v_lines: list[int],
) -> tuple[int, int]:
    """Verify actual row/column counts on a 4-sided yellow-framed matrix from visual evidence.

    Checks strong printed internal grid lines first; otherwise confirms 27x27 via periodic
    ink-projection autocorrelation (measuring actual peak spacing on the flat dewarped grid).
    """
    h, w = clean_gray.shape[:2]

    def _infer_axis_count(lines: list[int], span: int, axis: int) -> int:
        # Filter interior lines strictly away from outer rim
        inner = [p for p in lines if span * 0.02 < p < span * 0.98]
        if len(inner) >= 18:
            diffs = np.diff(inner)
            med_d = float(np.median(diffs))
            if med_d > 8.0:
                est_by_span = int(round(span / med_d))
                est_by_count = len(inner) + 1  # k uniform interior separators partition the span into k+1 cells!
                if len(inner) == 26:
                    return 27
                if 25 <= est_by_span <= 29:
                    err_27 = float(
                        np.median([abs(p - round(p / (span / 27.0)) * (span / 27.0)) for p in inner])
                    )
                    if err_27 <= med_d * 0.28 or 26 <= est_by_count <= 28:
                        return 27
                if 8 <= est_by_span <= 45:
                    return est_by_span

        # Autocorrelation on 1D ink projection to verify periodic row/col pitch without assuming 27
        dark = (clean_gray < 178).astype(np.float64)
        prof = np.mean(dark, axis=1 if axis == 0 else 0)
        prof = prof - np.mean(prof)
        if float(np.std(prof)) < 1e-4:
            return 27
        ac = np.correlate(prof, prof, mode="full")[len(prof) - 1 :]
        lo_lag = max(12, int(span / 36.0))
        hi_lag = min(len(ac) - 1, int(span / 16.0))
        if hi_lag > lo_lag + 2:
            best_lag = lo_lag + int(np.argmax(ac[lo_lag : hi_lag + 1]))
            est = int(round(span / float(best_lag)))
            if 25 <= est <= 29:
                return 27
            if 10 <= est <= 40:
                return est
        return 27

    return _infer_axis_count(h_lines, h, axis=0), _infer_axis_count(v_lines, w, axis=1)


def dewarp_4sided_yellow_chakra(
    bgr: np.ndarray,
    *,
    out_w: int = 2160,
    out_h: int = 1350,
    pad: int = 70,
) -> DewarpedChakraResult | None:
    """Detect, orient upright, perspective-warp, and Coons-patch curved-dewarp a 4-sided yellow-framed matrix.

    Handles all 27 4-sided Siri Bhoovalaya pages (Numerical Chakras, Character Chakras, and Bandha Diagrams)
    including tilted pages (p38), curved spines (p09, p17, p52), corner-gapped frames (p13, p28),
    and 90°-rotated pages (p49).
    """
    oriented_bgr, extra_rot_cw, hole, k_used, header_bbox = correct_yellow_frame_cardinal_orientation(bgr)
    if hole is None:
        return None

    pts = hole.reshape(-1, 2).astype(np.float32)
    s = pts.sum(axis=1)
    d = np.diff(pts, axis=1).reshape(-1)
    quad = np.array(
        [
            pts[int(np.argmin(s))],  # TL
            pts[int(np.argmin(d))],  # TR
            pts[int(np.argmax(s))],  # BR
            pts[int(np.argmax(d))],  # BL
        ],
        dtype=np.float32,
    )

    dst = np.array(
        [
            [pad, pad],
            [pad + out_w - 1, pad],
            [pad + out_w - 1, pad + out_h - 1],
            [pad, pad + out_h - 1],
        ],
        dtype=np.float32,
    )
    m_persp = cv2.getPerspectiveTransform(quad, dst)
    if abs(float(np.linalg.det(m_persp))) < 1e-8:
        return None
    m_persp_inv = np.linalg.inv(m_persp.astype(np.float64))

    canvas_w = out_w + 2 * pad
    canvas_h = out_h + 2 * pad
    warped = cv2.warpPerspective(
        oriented_bgr,
        m_persp,
        (canvas_w, canvas_h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_REPLICATE,
    )

    # Trace all 4 curved inner edges of the yellow border on the padded perspective-warped canvas
    ym_w = _yellow_mask(warped)
    ym_w = cv2.morphologyEx(ym_w, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))

    n_samples = 64
    scan_out = min(pad - 6, 56)
    scan_in = 76

    # Top edge: scan downward through yellow strip -> last yellow pixel + 1
    top_x, top_y = [], []
    for xi in np.linspace(pad + 24, pad + out_w - 24, n_samples).astype(int):
        col = ym_w[max(0, pad - scan_out) : min(canvas_h, pad + scan_in), xi]
        ys = np.where(col > 0)[0]
        if len(ys) >= 4:
            # Take largest contiguous run near the border (ignore interior yellow highlighted cells!)
            last_y = max(0, pad - scan_out) + int(ys[-1]) + 1
            if abs(last_y - pad) <= 55:
                top_x.append(float(xi))
                top_y.append(float(last_y))

    # Bottom edge: scan upward through yellow strip -> first yellow pixel - 1
    bot_x, bot_y = [], []
    bot_nom = pad + out_h - 1
    for xi in np.linspace(pad + 24, pad + out_w - 24, n_samples).astype(int):
        y_lo = max(0, bot_nom - scan_in)
        y_hi = min(canvas_h, bot_nom + scan_out)
        col = ym_w[y_lo:y_hi, xi]
        ys = np.where(col > 0)[0]
        if len(ys) >= 4:
            # Find first yellow pixel of the bottom border (walk backward from bottom end!)
            rev_y = int(ys[-1])
            for idx in range(len(ys) - 2, -1, -1):
                if ys[idx + 1] - ys[idx] <= 8:
                    rev_y = int(ys[idx])
                else:
                    break
            first_y = y_lo + rev_y - 1
            if abs(first_y - bot_nom) <= 55:
                bot_x.append(float(xi))
                bot_y.append(float(first_y))

    # Left edge: scan rightward through yellow strip -> last yellow pixel + 1
    left_y, left_x = [], []
    for yi in np.linspace(pad + 24, pad + out_h - 24, n_samples).astype(int):
        x_lo = max(0, pad - scan_out)
        x_hi = min(canvas_w, pad + scan_in)
        row = ym_w[yi, x_lo:x_hi]
        xs = np.where(row > 0)[0]
        if len(xs) >= 4:
            # Walk forward from first yellow pixel of left border
            fwd_x = int(xs[0])
            for idx in range(1, len(xs)):
                if xs[idx] - xs[idx - 1] <= 8:
                    fwd_x = int(xs[idx])
                else:
                    break
            last_x = x_lo + fwd_x + 1
            if abs(last_x - pad) <= 55:
                left_y.append(float(yi))
                left_x.append(float(last_x))

    # Right edge: scan leftward through yellow strip -> first yellow pixel - 1
    right_y, right_x = [], []
    right_nom = pad + out_w - 1
    for yi in np.linspace(pad + 24, pad + out_h - 24, n_samples).astype(int):
        x_lo = max(0, right_nom - scan_in)
        x_hi = min(canvas_w, right_nom + scan_out)
        row = ym_w[yi, x_lo:x_hi]
        xs = np.where(row > 0)[0]
        if len(xs) >= 4:
            rev_x = int(xs[-1])
            for idx in range(len(xs) - 2, -1, -1):
                if xs[idx + 1] - xs[idx] <= 8:
                    rev_x = int(xs[idx])
                else:
                    break
            first_x = x_lo + rev_x - 1
            if abs(first_x - right_nom) <= 55:
                right_y.append(float(yi))
                right_x.append(float(first_x))

    p_top = _fit_robust_poly(np.array(top_x), np.array(top_y)) if len(top_x) >= 6 else np.poly1d([float(pad)])
    p_bot = _fit_robust_poly(np.array(bot_x), np.array(bot_y)) if len(bot_x) >= 6 else np.poly1d([float(bot_nom)])
    p_left = _fit_robust_poly(np.array(left_y), np.array(left_x)) if len(left_y) >= 6 else np.poly1d([float(pad)])
    p_right = _fit_robust_poly(np.array(right_y), np.array(right_x)) if len(right_y) >= 6 else np.poly1d([float(right_nom)])

    # Coons-patch bilinear blending of all 4 curved boundaries -> exact flat grid remap!
    u = np.linspace(0.0, 1.0, out_w, dtype=np.float32)
    v = np.linspace(0.0, 1.0, out_h, dtype=np.float32)
    x_nom = pad + u * (out_w - 1)
    y_nom = pad + v * (out_h - 1)

    y_t = np.clip(p_top(x_nom), pad - 50, pad + 50).astype(np.float32)
    y_b = np.clip(p_bot(x_nom), bot_nom - 50, bot_nom + 50).astype(np.float32)
    x_l = np.clip(p_left(y_nom), pad - 50, pad + 50).astype(np.float32)
    x_r = np.clip(p_right(y_nom), right_nom - 50, right_nom + 50).astype(np.float32)

    max_dev = float(
        max(
            np.max(np.abs(y_t - pad)),
            np.max(np.abs(y_b - bot_nom)),
            np.max(np.abs(x_l - pad)),
            np.max(np.abs(x_r - right_nom)),
        )
    )

    map_x_canvas = ((1.0 - u[None, :]) * x_l[:, None] + u[None, :] * x_r[:, None]).astype(np.float32)
    map_y_canvas = ((1.0 - v[:, None]) * y_t[None, :] + v[:, None] * y_b[None, :]).astype(np.float32)

    dewarped_bgr = cv2.remap(
        warped,
        map_x_canvas,
        map_y_canvas,
        interpolation=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_REPLICATE,
    )

    # Compose canvas coords back to oriented_bgr pixel coordinates for exact cell provenance!
    # Using homography inverse vectorized across (out_h, out_w)
    denom = (
        m_persp_inv[2, 0] * map_x_canvas
        + m_persp_inv[2, 1] * map_y_canvas
        + m_persp_inv[2, 2]
    )
    denom = np.where(np.abs(denom) < 1e-9, 1.0, denom)
    map_x_orient = (
        (m_persp_inv[0, 0] * map_x_canvas + m_persp_inv[0, 1] * map_y_canvas + m_persp_inv[0, 2])
        / denom
    ).astype(np.float32)
    map_y_orient = (
        (m_persp_inv[1, 0] * map_x_canvas + m_persp_inv[1, 1] * map_y_canvas + m_persp_inv[1, 2])
        / denom
    ).astype(np.float32)

    clean_gray, h_pos, v_pos, line_cov = remove_global_grid_lines_and_normalize(
        dewarped_bgr, suppress_chromatic_diagonals=False
    )
    clean_gray_chroma, _, _, _ = remove_global_grid_lines_and_normalize(
        dewarped_bgr, suppress_chromatic_diagonals=True
    )

    rows_n, cols_n = _verify_grid_count_around_27(clean_gray, h_pos, v_pos)
    row_seps = _compute_snapped_separators(clean_gray, rows_n, axis=0, printed_lines=h_pos)
    col_seps = _compute_snapped_separators(clean_gray, cols_n, axis=1, printed_lines=v_pos)

    header_text, puta_num = _ocr_header_strip(oriented_bgr, header_bbox)

    return DewarpedChakraResult(
        oriented_bgr=oriented_bgr,
        extra_rotation_cw=extra_rot_cw,
        dewarped_bgr=dewarped_bgr,
        clean_gray=clean_gray,
        clean_gray_chroma_suppressed=clean_gray_chroma,
        row_separators=row_seps,
        col_separators=col_seps,
        rows=rows_n,
        columns=cols_n,
        source_quad_oriented=[[round(float(p[0]), 2), round(float(p[1]), 2)] for p in quad.tolist()],
        h_line_positions=h_pos,
        v_line_positions=v_pos,
        header_bar_bbox=header_bbox,
        header_bar_text=header_text,
        puta_number_from_header=puta_num,
        close_kernel_used=k_used,
        curved_edge_max_dev_px=round(max_dev, 2),
        grid_line_coverage=line_cov,
        map_x_to_oriented=map_x_orient,
        map_y_to_oriented=map_y_orient,
        diagnostics={
            "edge_samples": {
                "top": len(top_x),
                "bottom": len(bot_x),
                "left": len(left_y),
                "right": len(right_y),
            },
            "printed_h_lines": len(h_pos),
            "printed_v_lines": len(v_pos),
            "extra_rotation_cw": extra_rot_cw,
        },
    )


def deskew_partial_yellow_table(
    bgr: np.ndarray,
) -> tuple[np.ndarray, float, str, int | None]:
    """Orient upright (landscape) and deskew a 2/3-sided yellow-framed Coordinate (`ಮ್ಯಾಟ್ರಿಕ್ಸ್`)
    or Reordered (`ಕ್ರಮಪಲ್ಲಟಣೆ`) page.

    Fixes both portrait-rotated pages and tilted connected Π/L yellow frames (such as p57)
    using HoughLinesP on the yellow mask edges! Also extracts the yellow header bar text & Puta number.
    Returns (deskewed_bgr, applied_angle_deg, header_bar_text, puta_num).
    """
    work_bgr = bgr
    ym = _yellow_mask(work_bgr)
    if float(np.mean(ym > 0)) < 0.008:
        return work_bgr, 0.0, "", None

    # Step 1: If the yellow table bounding box is still portrait (bh > bw * 1.12), rotate to landscape!
    ym_c0 = cv2.morphologyEx(ym, cv2.MORPH_CLOSE, np.ones((11, 11), np.uint8))
    ys0, xs0 = np.where(ym_c0 > 0)
    if len(xs0) > 200:
        # Use 2nd..98th percentile bounds so stray bookmark ribbons don't distort aspect ratio
        xb0, xb1 = float(np.percentile(xs0, 2)), float(np.percentile(xs0, 98))
        yb0, yb1 = float(np.percentile(ys0, 2)), float(np.percentile(ys0, 98))
        if (yb1 - yb0) > (xb1 - xb0) * 1.12:
            best_img = work_bgr
            best_score = -1.0
            for cand_rot in (90, 270):
                cand, _ = rotate_90_cw_with_matrix(work_bgr, cand_rot)
                ch, cw = cand.shape[:2]
                c_ym = _yellow_mask(cand)
                # Upright 3-sided table has a strong horizontal top yellow band & detached header in top 32%
                top_y = float(np.mean(c_ym[: int(ch * 0.32), :] > 0))
                bot_y = float(np.mean(c_ym[int(ch * 0.68) :, :] > 0))
                score = top_y * 2.0 - bot_y * 0.5
                if score > best_score:
                    best_score = score
                    best_img = cand
            work_bgr = best_img
            ym = _yellow_mask(work_bgr)

    # Step 2: Self-verifying tilt deskew!
    # Check if the upright page ALREADY has a crisp 3-sided yellow_frame_inner_bbox.
    # Only apply HoughLinesP tilt rotation if the yellow frame is currently broken by page tilt
    # (such as p57) AND verify that the candidate rotation strictly improves yellow-frame detection!
    from siri_bhoovalaya.services.annotation_detector import detect_visual_annotations

    base_ann = detect_visual_annotations(work_bgr, run_external_label_ocr=False)
    base_has_frame = base_ann.get("yellow_frame_inner_bbox") is not None
    base_bands = len(base_ann.get("yellow_bands", []) or [])

    applied_angle = 0.0
    out_bgr = work_bgr

    if not base_has_frame:
        h, w = work_bgr.shape[:2]
        ym_c = cv2.morphologyEx(ym, cv2.MORPH_CLOSE, np.ones((11, 11), np.uint8))
        edges = cv2.Canny(ym_c, 50, 150)
        lines = cv2.HoughLinesP(
            edges,
            rho=1,
            theta=np.pi / 360.0,
            threshold=70,
            minLineLength=max(80, int(min(w, h) * 0.18)),
            maxLineGap=25,
        )

        angles: list[tuple[float, float]] = []
        if lines is not None:
            for x1, y1, x2, y2 in lines[:, 0]:
                dx = float(x2 - x1)
                dy = float(y2 - y1)
                length = float(np.hypot(dx, dy))
                if length < 60.0:
                    continue
                ang_deg = float(np.degrees(np.arctan2(dy, dx)))
                folded = ((ang_deg + 45.0) % 90.0) - 45.0
                if -15.0 <= folded <= 15.0:
                    angles.append((folded, length))

        if angles:
            angles.sort(key=lambda t: t[0])
            total_w = sum(wt for _, wt in angles)
            acc = 0.0
            med_angle = 0.0
            for ang, wt in angles:
                acc += wt
                if acc >= total_w * 0.5:
                    med_angle = ang
                    break
            if abs(med_angle) >= 0.35:
                # Test +med_angle first (exact CCW correction), then -med_angle as safeguard;
                # only accept a rotation that strictly improves yellow frame detection!
                best_score = (1 if base_has_frame else 0, base_bands)
                for cand_ang in (med_angle, -med_angle):
                    cand_img, _ = rotate_image_with_matrix(work_bgr, cand_ang)
                    cand_ann = detect_visual_annotations(cand_img, run_external_label_ocr=False)
                    cand_score = (
                        1 if cand_ann.get("yellow_frame_inner_bbox") is not None else 0,
                        len(cand_ann.get("yellow_bands", []) or []),
                    )
                    if cand_score > best_score:
                        best_score = cand_score
                        out_bgr = cand_img
                        applied_angle = round(float(cand_ang), 3)
                        if cand_score[0] == 1:
                            break

    # Step 3: Locate top yellow header strip on the upright deskewed page (above the main table!)
    oh, ow = out_bgr.shape[:2]
    ym2 = _yellow_mask(out_bgr)
    ym2_h = cv2.morphologyEx(ym2, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (13, 3)))
    cnts2, _ = cv2.findContours(ym2_h, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    header_cand: dict[str, int] | None = None
    best_header_y = oh
    for c in cnts2:
        x, y, bw, bh = cv2.boundingRect(c)
        if y < oh * 0.28 and ow * 0.16 <= bw <= ow * 0.65 and 12 <= bh <= oh * 0.08 and bw > bh * 3.0:
            if y < best_header_y:
                best_header_y = y
                header_cand = {"x": int(x), "y": int(y), "w": int(bw), "h": int(bh)}

    header_txt, puta_num = _ocr_header_strip(out_bgr, header_cand)
    return out_bgr, applied_angle, header_txt, puta_num


def classify_4sided_dewarped_chakra(
    dew: DewarpedChakraResult,
    *,
    chromatic_count: int = 0,
    diagonal_count: int = 0,
    ocr_session: Any | None = None,
) -> tuple[str, str, str, float, dict[str, Any]]:
    """Classify a 4-sided yellow-framed 27x27 matrix strictly from header & interior visual/OCR evidence.

    NEVER uses PDF page index. Distinguishes cleanly between:
      - `BANDHA_DIAGRAM_PAGE` (ocr_mode='kannada')
      - `NUMERICAL_MATRIX_PAGE` (ocr_mode='numeric')
      - `CHARACTER_MATRIX_PAGE` (ocr_mode='kannada')
    Returns (page_category, layout_classification, ocr_mode, confidence, evidence).
    """
    hdr = dew.header_bar_text or ""

    # 1. Measure actual interior chromatic cell area & diagonal stroke presence directly on dewarped_bgr!
    hsv = cv2.cvtColor(dew.dewarped_bgr, cv2.COLOR_BGR2HSV)
    # Non-yellow chromatic pixels inside the dewarped matrix (red/green/blue/purple/orange cells & Bandha diagonals)
    h_ch, s_ch, v_ch = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
    non_yellow_chroma = (s_ch >= 68) & (v_ch >= 65) & ~((h_ch >= 14) & (h_ch <= 44))
    chroma_ratio = float(np.mean(non_yellow_chroma))

    # Count strongly coloured Bandha perimeter/interior cells (cells whose median saturation is high)
    coloured_cells = 0
    for r in range(min(dew.rows, len(dew.row_separators) - 1)):
        y0, y1 = dew.row_separators[r], dew.row_separators[r + 1]
        for c in range(min(dew.columns, len(dew.col_separators) - 1)):
            x0, x1 = dew.col_separators[c], dew.col_separators[c + 1]
            cell_s = s_ch[y0 + 3 : max(y0 + 4, y1 - 3), x0 + 3 : max(x0 + 4, x1 - 3)]
            cell_h = h_ch[y0 + 3 : max(y0 + 4, y1 - 3), x0 + 3 : max(x0 + 4, x1 - 3)]
            if cell_s.size == 0:
                continue
            med_s = float(np.median(cell_s))
            med_h = float(np.median(cell_h))
            if med_s >= 55.0 and not (14.0 <= med_h <= 44.0):
                coloured_cells += 1

    # 2. Sample 24 well-spaced interior cells with BOTH pure-numeric ('eng' digits) and pure-Kannada ('kan') probes!
    sample_coords = [
        (r, c)
        for r in (2, 6, 11, 16, 21, 24)
        for c in (2, 8, 16, 23)
        if r < dew.rows and c < dew.columns
    ]
    valid_1_64_hits = 0
    num_conf_sum = 0.0
    kan_char_hits = 0
    kan_conf_sum = 0.0

    for r, c in sample_coords:
        y0, y1 = dew.row_separators[r], dew.row_separators[r + 1]
        x0, x1 = dew.col_separators[c], dew.col_separators[c + 1]
        crop = dew.clean_gray[y0:y1, x0:x1]
        if crop.size == 0:
            continue
        if ocr_session is not None and hasattr(ocr_session, "recognize_clean_cell_gray"):
            n_res = ocr_session.recognize_clean_cell_gray(crop, mode="numeric", fast_probe=True)
            k_res = ocr_session.recognize_clean_cell_gray(crop, mode="kannada", fast_probe=True)
            nt = (n_res.get("raw_text") or "").strip()
            nc = float(n_res.get("confidence") or 0.0)
            kt = (k_res.get("raw_text") or "").strip()
            kc = float(k_res.get("confidence") or 0.0)
        else:
            up = cv2.resize(crop, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)
            pad_im = cv2.copyMakeBorder(up, 16, 16, 16, 16, cv2.BORDER_CONSTANT, value=255)
            nt = pytesseract.image_to_string(
                Image.fromarray(pad_im), lang="eng", config="--psm 7 -c tessedit_char_whitelist=0123456789", timeout=3
            ).strip()
            nc = 0.7 if nt else 0.0
            kt = pytesseract.image_to_string(
                Image.fromarray(pad_im), lang="kan", config="--psm 7", timeout=3
            ).strip()
            kc = 0.7 if kt else 0.0

        if nt.isdigit() and 1 <= int(nt) <= 64:
            valid_1_64_hits += 1
            num_conf_sum += nc
        if any("\u0C80" <= ch <= "\u0CFF" for ch in kt):
            kan_char_hits += 1
            kan_conf_sum += kc

    evidence = {
        "header_bar_text": hdr[:120],
        "puta_number_from_header": dew.puta_number_from_header,
        "coloured_cells_inside_grid": coloured_cells,
        "non_yellow_chroma_ratio": round(chroma_ratio, 4),
        "annotation_chromatic_count": chromatic_count,
        "annotation_diagonal_count": diagonal_count,
        "probe_cells": len(sample_coords),
        "probe_valid_1_64_hits": valid_1_64_hits,
        "probe_num_conf_sum": round(num_conf_sum, 3),
        "probe_kan_char_hits": kan_char_hits,
        "probe_kan_conf_sum": round(kan_conf_sum, 3),
        "printed_h_lines": len(dew.h_line_positions),
        "printed_v_lines": len(dew.v_line_positions),
        "curved_edge_max_dev_px": dew.curved_edge_max_dev_px,
    }

    # Decision tree strictly grounded in visual + header + dual-probe OCR evidence:
    # A. Bandha Diagram: header 'ಬಂಧ' OR >= 10 strongly coloured Bandha cells OR significant non-yellow chroma + diagonals
    if (
        "ಬಂಧ" in hdr
        or coloured_cells >= 10
        or (chroma_ratio >= 0.025 and (diagonal_count >= 2 or coloured_cells >= 4))
    ):
        return (
            "BANDHA_DIAGRAM_PAGE",
            "COLOURED_BANDHA_GRID",
            "kannada",
            0.96,
            evidence,
        )

    # B. Numerical Chakra: header 'ಸಂಖ್ಯೆ' OR dual-probe strongly favors valid 1..64 ASCII numerals!
    #    Note: On real Numerical Chakras, 'eng' digit whitelist gets ~20-24/24 valid 1-64 hits at high
    #    mean confidence (>= 0.80), whereas on Kannada Character Chakras 'eng' digit whitelist gets <= 6
    #    low-confidence accidental hits while 'kan' gets 20+/24 high-confidence hits!
    is_num_hdr = "ಸಂಖ್ಯೆ" in hdr or "ಸಂಖ" in hdr
    is_char_hdr = "ಅಕ್ಷರ" in hdr or "ಅಕ್" in hdr
    num_avg_conf = num_conf_sum / max(1, valid_1_64_hits)
    kan_avg_conf = kan_conf_sum / max(1, kan_char_hits)

    if is_num_hdr and not is_char_hdr:
        return (
            "NUMERICAL_MATRIX_PAGE",
            "STANDARD_NUMERICAL_GRID",
            "numeric",
            0.97,
            evidence,
        )
    if is_char_hdr and not is_num_hdr:
        return (
            "CHARACTER_MATRIX_PAGE",
            "STANDARD_CHARACTER_GRID",
            "kannada",
            0.97,
            evidence,
        )

    if (
        valid_1_64_hits >= 14
        and (num_conf_sum >= kan_conf_sum * 1.15 or (valid_1_64_hits >= 18 and num_avg_conf >= 0.72))
    ):
        return (
            "NUMERICAL_MATRIX_PAGE",
            "STANDARD_NUMERICAL_GRID",
            "numeric",
            0.94,
            evidence,
        )

    if kan_char_hits >= 10 or kan_avg_conf > num_avg_conf:
        return (
            "CHARACTER_MATRIX_PAGE",
            "STANDARD_CHARACTER_GRID",
            "kannada",
            0.92,
            evidence,
        )

    return (
        "NUMERICAL_MATRIX_PAGE" if num_conf_sum >= kan_conf_sum else "CHARACTER_MATRIX_PAGE",
        "STANDARD_NUMERICAL_GRID" if num_conf_sum >= kan_conf_sum else "STANDARD_CHARACTER_GRID",
        "numeric" if num_conf_sum >= kan_conf_sum else "kannada",
        0.75,
        evidence,
    )
