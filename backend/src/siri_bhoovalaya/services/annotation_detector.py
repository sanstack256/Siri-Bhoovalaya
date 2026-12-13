"""Dedicated visual color, highlight, boundary, diagonal-line, connecting-path, and external-label
annotation detector for Siri Bhoovalaya source pages.

Operates on the color-preserving `color_analysis_bgr` representation so yellow, red, orange,
green, blue, and purple/pink markings are NEVER degraded by grayscale/thresholding.

CRITICAL SCIENTIFIC INVARIANT:
Every detected annotation stores measurable visual properties (geometry, HSV/RGB/Hex color,
pixel area, alignment, detection confidence) STRICTLY SEPARATELY from interpreted semantics.
All automatically detected annotations default to `interpretation_status = "UNRESOLVED"` and
`human_interpretation = None`.
"""

from dataclasses import asdict, dataclass, field
import math
import re
from typing import Any

import cv2
import numpy as np
from PIL import Image
import pytesseract

_TRAVERSAL_IND_RE = re.compile(
    r"\b(\d{1,3}s|\d{1,3}(?:st|nd|rd|th)|Title|HEADLINE|Chapter\s*\d*)\b",
    re.IGNORECASE,
)


@dataclass
class VisualAnnotation:
    annotation_type: str
    # YELLOW_BOUNDARY_BAND | YELLOW_HEADER_BAR | HIGHLIGHTED_CELL | COLOURED_EDGE_CELL |
    # INTERIOR_COLOURED_REGION | DIAGONAL_LINE | CONNECTING_PATH | EXTERNAL_LABEL |
    # NUMBERED_TRAVERSAL_INDICATOR
    bbox: dict[str, int]
    polygon: list[list[float]] | None = None
    approximate_colour_hex: str | None = None
    colour_group: str | None = None
    hsv_mean: dict[str, float] | None = None
    associated_boundary: str | None = None  # TOP | BOTTOM | LEFT | RIGHT | INTERIOR | EXTERIOR
    area_px: int = 0
    detection_confidence: float = 0.0
    visual_properties: dict[str, Any] = field(default_factory=dict)
    interpretation_status: str = "UNRESOLVED"
    human_interpretation: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _bgr_to_hex(bgr_tuple: tuple[float, float, float]) -> str:
    b, g, r = [max(0, min(255, int(round(c)))) for c in bgr_tuple]
    return f"#{r:02X}{g:02X}{b:02X}"


def _sample_color_stats(
    bgr: np.ndarray, hsv: np.ndarray, mask: np.ndarray | None, x: int, y: int, bw: int, bh: int
) -> tuple[str, dict[str, float]]:
    roi_bgr = bgr[y : y + bh, x : x + bw]
    roi_hsv = hsv[y : y + bh, x : x + bw]
    if mask is not None:
        roi_m = mask[y : y + bh, x : x + bw] > 0
        if np.any(roi_m):
            mean_bgr = tuple(float(v) for v in np.mean(roi_bgr[roi_m], axis=0))
            mean_hsv = tuple(float(v) for v in np.mean(roi_hsv[roi_m], axis=0))
            return _bgr_to_hex(mean_bgr), {
                "h": round(mean_hsv[0], 1),
                "s": round(mean_hsv[1], 1),
                "v": round(mean_hsv[2], 1),
            }
    mean_bgr = tuple(float(v) for v in np.mean(roi_bgr.reshape(-1, 3), axis=0))
    mean_hsv = tuple(float(v) for v in np.mean(roi_hsv.reshape(-1, 3), axis=0))
    return _bgr_to_hex(mean_bgr), {
        "h": round(mean_hsv[0], 1),
        "s": round(mean_hsv[1], 1),
        "v": round(mean_hsv[2], 1),
    }


def _fit_line_huber(xs: np.ndarray, ys: np.ndarray) -> tuple[float, float, float] | None:
    """Fit ax + by + c = 0 robustly using Huber loss on (xs, ys)."""
    if len(xs) < 12:
        return None
    pts = np.column_stack([xs, ys]).astype(np.float32)
    vx, vy, x0, y0 = [float(v) for v in cv2.fitLine(pts, cv2.DIST_HUBER, 0, 0.01, 0.01).ravel()]
    # Line direction (vx, vy) through (x0, y0) => normal (-vy, vx)
    a = -vy
    b = vx
    c = -(a * x0 + b * y0)
    norm = math.hypot(a, b)
    if norm < 1e-8:
        return None
    return a / norm, b / norm, c / norm


def _intersect_lines(
    l1: tuple[float, float, float], l2: tuple[float, float, float]
) -> tuple[float, float] | None:
    a1, b1, c1 = l1
    a2, b2, c2 = l2
    det = a1 * b2 - a2 * b1
    if abs(det) < 1e-6:
        return None
    x = (b1 * c2 - b2 * c1) / det
    y = (c1 * a2 - c2 * a1) / det
    return float(x), float(y)


def _fit_yellow_frame_inner_quad(
    yellow_mask: np.ndarray,
    left_band: dict[str, Any],
    right_band: dict[str, Any],
    top_band: dict[str, Any] | None,
    bottom_band: dict[str, Any] | None,
) -> list[list[float]] | None:
    """Fit exact 4-corner inner perspective quad [TL, TR, BR, BL] along the interior edges of the
    yellow boundary bands, removing camera tilt, keystone perspective, and yellow border bleed.
    """
    h, w = yellow_mask.shape[:2]
    # Close small digit gaps inside yellow strips so inner edge detection is continuous
    solid_y = cv2.morphologyEx(yellow_mask, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))

    lb = left_band["bbox"]
    rb = right_band["bbox"]

    # Sample inner edge of LEFT band (rightmost yellow pixel per row in middle 80% of band height)
    ly1 = max(0, lb["y"] + int(lb["h"] * 0.10))
    ly2 = min(h, lb["y"] + int(lb["h"] * 0.90))
    lx1 = max(0, lb["x"])
    lx2 = min(w, lb["x"] + lb["w"] + 4)
    l_xs, l_ys = [], []
    for y in range(ly1, ly2, 2):
        cols = np.where(solid_y[y, lx1:lx2] > 0)[0]
        if len(cols) >= 3:
            l_xs.append(float(lx1 + int(cols[-1])))
            l_ys.append(float(y))
    line_left = _fit_line_huber(np.array(l_xs), np.array(l_ys))

    # Sample inner edge of RIGHT band (leftmost yellow pixel per row in middle 80% of band height)
    ry1 = max(0, rb["y"] + int(rb["h"] * 0.10))
    ry2 = min(h, rb["y"] + int(rb["h"] * 0.90))
    rx1 = max(0, rb["x"] - 4)
    rx2 = min(w, rb["x"] + rb["w"])
    r_xs, r_ys = [], []
    for y in range(ry1, ry2, 2):
        cols = np.where(solid_y[y, rx1:rx2] > 0)[0]
        if len(cols) >= 3:
            r_xs.append(float(rx1 + int(cols[0])))
            r_ys.append(float(y))
    line_right = _fit_line_huber(np.array(r_xs), np.array(r_ys))

    if line_left is None or line_right is None:
        return None

    line_top = None
    if top_band is not None:
        tb = top_band["bbox"]
        tx1 = max(0, tb["x"] + int(tb["w"] * 0.10))
        tx2 = min(w, tb["x"] + int(tb["w"] * 0.90))
        ty1 = max(0, tb["y"])
        ty2 = min(h, tb["y"] + tb["h"] + 4)
        t_xs, t_ys = [], []
        for x in range(tx1, tx2, 2):
            rows = np.where(solid_y[ty1:ty2, x] > 0)[0]
            if len(rows) >= 3:
                t_xs.append(float(x))
                t_ys.append(float(ty1 + int(rows[-1])))
        line_top = _fit_line_huber(np.array(t_xs), np.array(t_ys))

    line_bottom = None
    if bottom_band is not None:
        bb = bottom_band["bbox"]
        bx1 = max(0, bb["x"] + int(bb["w"] * 0.10))
        bx2 = min(w, bb["x"] + int(bb["w"] * 0.90))
        by1 = max(0, bb["y"] - 4)
        by2 = min(h, bb["y"] + bb["h"])
        b_xs, b_ys = [], []
        for x in range(bx1, bx2, 2):
            rows = np.where(solid_y[by1:by2, x] > 0)[0]
            if len(rows) >= 3:
                b_xs.append(float(x))
                b_ys.append(float(by1 + int(rows[0])))
        line_bottom = _fit_line_huber(np.array(b_xs), np.array(b_ys))

    # For 3-sided spreads (e.g. p.4/p.5/p.7/p.8/p.65), construct missing 4th edge through the exact endpoints of left & right bands!
    if line_top is None and line_bottom is not None:
        p_tl = (float(lb["x"] + lb["w"]), float(lb["y"]))
        p_tr = (float(rb["x"]), float(rb["y"]))
        line_top = _fit_line_huber(
            np.linspace(p_tl[0], p_tr[0], 20), np.linspace(p_tl[1], p_tr[1], 20)
        )
    elif line_bottom is None and line_top is not None:
        p_bl = (float(lb["x"] + lb["w"]), float(lb["y"] + lb["h"]))
        p_br = (float(rb["x"]), float(rb["y"] + rb["h"]))
        line_bottom = _fit_line_huber(
            np.linspace(p_bl[0], p_br[0], 20), np.linspace(p_bl[1], p_br[1], 20)
        )

    if line_top is None or line_bottom is None:
        return None

    tl = _intersect_lines(line_top, line_left)
    tr = _intersect_lines(line_top, line_right)
    br = _intersect_lines(line_bottom, line_right)
    bl = _intersect_lines(line_bottom, line_left)
    if not (tl and tr and br and bl):
        return None

    # Validate corners are sane inside image and form a valid convex quad
    pts = np.array([tl, tr, br, bl], dtype=np.float64)
    if np.any(pts[:, 0] < -20) or np.any(pts[:, 0] > w + 20) or np.any(pts[:, 1] < -20) or np.any(pts[:, 1] > h + 20):
        return None
    # Inset by 2px toward centroid so zero yellow border pixels bleed into the data interior
    centroid = np.mean(pts, axis=0)
    inset_pts = []
    for p in pts:
        vec = centroid - p
        dist = max(float(np.linalg.norm(vec)), 1.0)
        adj = p + (vec / dist) * 2.5
        inset_pts.append([round(float(np.clip(adj[0], 0, w - 1)), 2), round(float(np.clip(adj[1], 0, h - 1)), 2)])
    return inset_pts


def _extract_yellow_bands_and_frame(
    bgr: np.ndarray, hsv: np.ndarray
) -> dict[str, Any]:
    """Separate horizontal and vertical yellow boundary bands cleanly even when all 4 corners
    touch in a hollow ring, distinguish detached yellow header strips, and compute exact
    `inner_bbox`, `inner_quad` (4-corner perspective quad!), and `outer_bbox`.
    """
    h, w = bgr.shape[:2]
    # Tuned for photographed matte yellow book bands under variable illumination
    yellow_mask = cv2.inRange(hsv, np.array([15, 50, 95]), np.array([42, 255, 255]))
    yellow_mask = cv2.morphologyEx(yellow_mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    yellow_mask_closed = cv2.morphologyEx(yellow_mask, cv2.MORPH_CLOSE, np.ones((11, 11), np.uint8))
    yellow_ratio = float(np.mean(yellow_mask > 0))

    # Morphological directional extraction separates touching 4-sided rings cleanly!
    h_len = max(55, int(w * 0.14))
    v_len = max(55, int(h * 0.14))
    h_bands_mask = cv2.morphologyEx(
        yellow_mask_closed, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (h_len, 1))
    )
    h_bands_mask = cv2.morphologyEx(h_bands_mask, cv2.MORPH_CLOSE, np.ones((5, 13), np.uint8))

    v_bands_mask = cv2.morphologyEx(
        yellow_mask_closed, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, v_len))
    )
    v_bands_mask = cv2.morphologyEx(v_bands_mask, cv2.MORPH_CLOSE, np.ones((13, 5), np.uint8))

    raw_h_bands: list[dict[str, Any]] = []
    cnts_h, _ = cv2.findContours(h_bands_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for cnt in cnts_h:
        x, y, bw, bh = cv2.boundingRect(cnt)
        area = int(cv2.contourArea(cnt))
        if bw < w * 0.15 or bh > h * 0.12 or area < 300:
            continue
        hex_col, hsv_mean = _sample_color_stats(bgr, hsv, yellow_mask, x, y, bw, bh)
        raw_h_bands.append(
            {
                "bbox": {"x": int(x), "y": int(y), "w": int(bw), "h": int(bh)},
                "area_px": area,
                "hex": hex_col,
                "hsv": hsv_mean,
            }
        )

    raw_v_bands: list[dict[str, Any]] = []
    cnts_v, _ = cv2.findContours(v_bands_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for cnt in cnts_v:
        x, y, bw, bh = cv2.boundingRect(cnt)
        area = int(cv2.contourArea(cnt))
        if bh < h * 0.18 or bw > w * 0.12 or area < 300:
            continue
        hex_col, hsv_mean = _sample_color_stats(bgr, hsv, yellow_mask, x, y, bw, bh)
        raw_v_bands.append(
            {
                "bbox": {"x": int(x), "y": int(y), "w": int(bw), "h": int(bh)},
                "area_px": area,
                "hex": hex_col,
                "hsv": hsv_mean,
            }
        )

    # Identify the primary matrix frame bands vs detached yellow header strip above top band
    raw_h_bands.sort(key=lambda b: b["bbox"]["y"])
    raw_v_bands.sort(key=lambda b: b["bbox"]["x"])

    header_bars: list[dict[str, Any]] = []
    frame_h_bands: list[dict[str, Any]] = []
    frame_v_bands: list[dict[str, Any]] = []

    # Filter vertical bands: pick leftmost and rightmost spanning a substantial height
    long_v = [b for b in raw_v_bands if b["bbox"]["h"] >= h * 0.28]
    left_band = None
    right_band = None
    if len(long_v) >= 2:
        # Pick widest horizontal pair enclosing substantial interior width
        best_pair = None
        best_span = 0
        for i in range(len(long_v)):
            for j in range(i + 1, len(long_v)):
                span = long_v[j]["bbox"]["x"] - (long_v[i]["bbox"]["x"] + long_v[i]["bbox"]["w"])
                # Must vertically overlap significantly
                ov_top = max(long_v[i]["bbox"]["y"], long_v[j]["bbox"]["y"])
                ov_bot = min(
                    long_v[i]["bbox"]["y"] + long_v[i]["bbox"]["h"],
                    long_v[j]["bbox"]["y"] + long_v[j]["bbox"]["h"],
                )
                ov_h = ov_bot - ov_top
                if span > w * 0.30 and ov_h > min(long_v[i]["bbox"]["h"], long_v[j]["bbox"]["h"]) * 0.65:
                    if span > best_span:
                        best_span = span
                        best_pair = (long_v[i], long_v[j])
        if best_pair is not None:
            left_band, right_band = best_pair
            left_band["boundary"] = "LEFT_BOUNDARY"
            right_band["boundary"] = "RIGHT_BOUNDARY"
            frame_v_bands = [left_band, right_band]

    # Classify horizontal bands as TOP_BOUNDARY, BOTTOM_BOUNDARY, or YELLOW_HEADER_BAR
    top_band = None
    bottom_band = None
    long_h = [b for b in raw_h_bands if b["bbox"]["w"] >= w * 0.35]

    if left_band is not None and right_band is not None:
        v_top = min(left_band["bbox"]["y"], right_band["bbox"]["y"])
        v_bot = max(
            left_band["bbox"]["y"] + left_band["bbox"]["h"],
            right_band["bbox"]["y"] + right_band["bbox"]["h"],
        )
        v_span = right_band["bbox"]["x"] + right_band["bbox"]["w"] - left_band["bbox"]["x"]
        for hb in raw_h_bands:
            by = hb["bbox"]["y"]
            bh = hb["bbox"]["h"]
            bw = hb["bbox"]["w"]
            # Check if aligned near top of vertical bands
            if abs(by - v_top) <= max(35, bh * 2.5) and bw >= v_span * 0.72:
                if top_band is None or bw > top_band["bbox"]["w"]:
                    top_band = hb
            elif abs((by + bh) - v_bot) <= max(35, bh * 2.5) and bw >= v_span * 0.72:
                if bottom_band is None or bw > bottom_band["bbox"]["w"]:
                    bottom_band = hb
            elif (by + bh) < v_top - 4 and bw >= w * 0.15:
                hb["boundary"] = "HEADER_ABOVE"
                header_bars.append(hb)
    elif len(long_h) >= 2:
        # Top and bottom horizontal bands without full vertical bands
        long_h_sorted = sorted(long_h, key=lambda b: b["bbox"]["y"])
        # If top-most is noticeably narrower than the next one, treat as header bar
        if len(long_h_sorted) >= 3 and long_h_sorted[0]["bbox"]["w"] < long_h_sorted[1]["bbox"]["w"] * 0.78:
            long_h_sorted[0]["boundary"] = "HEADER_ABOVE"
            header_bars.append(long_h_sorted[0])
            top_band = long_h_sorted[1]
            bottom_band = long_h_sorted[-1]
        else:
            top_band = long_h_sorted[0]
            bottom_band = long_h_sorted[-1]

    if top_band is not None:
        top_band["boundary"] = "TOP_BOUNDARY"
        frame_h_bands.append(top_band)
    if bottom_band is not None and bottom_band is not top_band:
        bottom_band["boundary"] = "BOTTOM_BOUNDARY"
        frame_h_bands.append(bottom_band)

    frame_bands = frame_h_bands + frame_v_bands

    # Compute exact inner data bbox, exact 4-corner perspective inner quad, & outer frame bbox
    inner_bbox: dict[str, int] | None = None
    inner_quad: list[list[float]] | None = None
    outer_bbox: dict[str, int] | None = None
    frame_sides: list[str] = [b["boundary"] for b in frame_bands]

    if left_band is not None and right_band is not None and (top_band is not None or bottom_band is not None):
        in_x1 = left_band["bbox"]["x"] + left_band["bbox"]["w"]
        in_x2 = right_band["bbox"]["x"]
        out_x1 = left_band["bbox"]["x"]
        out_x2 = right_band["bbox"]["x"] + right_band["bbox"]["w"]

        if top_band is not None:
            in_y1 = top_band["bbox"]["y"] + top_band["bbox"]["h"]
            out_y1 = min(top_band["bbox"]["y"], left_band["bbox"]["y"], right_band["bbox"]["y"])
        else:
            in_y1 = min(left_band["bbox"]["y"], right_band["bbox"]["y"])
            out_y1 = in_y1

        if bottom_band is not None:
            in_y2 = bottom_band["bbox"]["y"]
            out_y2 = max(
                bottom_band["bbox"]["y"] + bottom_band["bbox"]["h"],
                left_band["bbox"]["y"] + left_band["bbox"]["h"],
                right_band["bbox"]["y"] + right_band["bbox"]["h"],
            )
        else:
            in_y2 = max(
                left_band["bbox"]["y"] + left_band["bbox"]["h"],
                right_band["bbox"]["y"] + right_band["bbox"]["h"],
            )
            out_y2 = in_y2

        if in_x2 - in_x1 >= w * 0.25 and in_y2 - in_y1 >= h * 0.18:
            inner_bbox = {
                "x": int(in_x1),
                "y": int(in_y1),
                "w": int(in_x2 - in_x1),
                "h": int(in_y2 - in_y1),
            }
            outer_bbox = {
                "x": int(out_x1),
                "y": int(out_y1),
                "w": int(out_x2 - out_x1),
                "h": int(out_y2 - out_y1),
            }
            inner_quad = _fit_yellow_frame_inner_quad(
                yellow_mask, left_band, right_band, top_band, bottom_band
            )
            if inner_quad is not None:
                qxs = [p[0] for p in inner_quad]
                qys = [p[1] for p in inner_quad]
                inner_bbox = {
                    "x": int(round(min(qxs))),
                    "y": int(round(min(qys))),
                    "w": max(20, int(round(max(qxs) - min(qxs)))),
                    "h": max(20, int(round(max(qys) - min(qys)))),
                }

    # Subtract boundary bands & header bars from yellow_mask to isolate interior highlighted cells & strips!
    band_exclude = np.zeros((h, w), dtype=np.uint8)
    for b in frame_bands + header_bars:
        bb = b["bbox"]
        pad = 3
        cv2.rectangle(
            band_exclude,
            (max(0, bb["x"] - pad), max(0, bb["y"] - pad)),
            (min(w, bb["x"] + bb["w"] + pad), min(h, bb["y"] + bb["h"] + pad)),
            255,
            -1,
        )
    non_band_yellow = cv2.bitwise_and(yellow_mask, cv2.bitwise_not(band_exclude))
    # Morphological open removes tiny noise while preserving single highlighted cells (~15x15+ px)
    non_band_yellow = cv2.morphologyEx(non_band_yellow, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))

    highlighted_cells: list[dict[str, Any]] = []
    yellow_strips: list[dict[str, Any]] = []
    ycnts, _ = cv2.findContours(non_band_yellow, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for cnt in ycnts:
        area = int(cv2.contourArea(cnt))
        if area < 70:
            continue
        x, y, bw, bh = cv2.boundingRect(cnt)
        aspect = max(bw / max(bh, 1), bh / max(bw, 1))
        hex_col, hsv_mean = _sample_color_stats(bgr, hsv, non_band_yellow, x, y, bw, bh)
        if aspect >= 4.0 and max(bw, bh) >= min(h, w) * 0.08:
            yellow_strips.append(
                {
                    "bbox": {"x": int(x), "y": int(y), "w": int(bw), "h": int(bh)},
                    "area_px": area,
                    "hex": hex_col,
                    "hsv": hsv_mean,
                    "orientation": "HORIZONTAL" if bw > bh else "VERTICAL",
                }
            )
        elif area < h * w * 0.03:
            in_interior = True
            if inner_bbox is not None:
                cx, cy = x + bw / 2.0, y + bh / 2.0
                in_interior = (
                    inner_bbox["x"] - 4 <= cx <= inner_bbox["x"] + inner_bbox["w"] + 4
                    and inner_bbox["y"] - 4 <= cy <= inner_bbox["y"] + inner_bbox["h"] + 4
                )
            if in_interior or inner_bbox is None:
                highlighted_cells.append(
                    {
                        "bbox": {"x": int(x), "y": int(y), "w": int(bw), "h": int(bh)},
                        "area_px": area,
                        "hex": hex_col,
                        "hsv": hsv_mean,
                    }
                )

    return {
        "yellow_mask": yellow_mask,
        "yellow_ratio": round(yellow_ratio, 5),
        "yellow_bands": frame_bands,
        "header_bars": header_bars,
        "frame_sides": frame_sides,
        "yellow_frame_inner_bbox": inner_bbox,
        "yellow_frame_inner_quad": inner_quad,
        "yellow_frame_outer_bbox": outer_bbox,
        "highlighted_cells": highlighted_cells[:80],
        "yellow_strips": yellow_strips[:40],
    }


def _group_diagonal_paths(segments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group endpoint-adjacent or colinear diagonal segments into multi-segment connecting paths."""
    if len(segments) < 2:
        return []
    used = [False] * len(segments)
    paths: list[dict[str, Any]] = []

    def _dist(p1: tuple[float, float], p2: tuple[float, float]) -> float:
        return math.hypot(p1[0] - p2[0], p1[1] - p2[1])

    for i, seg in enumerate(segments):
        if used[i]:
            continue
        used[i] = True
        chain = [seg]
        changed = True
        while changed:
            changed = False
            for j, cand in enumerate(segments):
                if used[j]:
                    continue
                if cand.get("colour_group") != seg.get("colour_group"):
                    continue
                # Check if angle is similar (within 15°) and endpoints are close (<= 45 px)
                ang_diff = abs(cand["angle_deg"] - chain[-1]["angle_deg"])
                if ang_diff > 18.0:
                    continue
                c_pts = [(cand["x1"], cand["y1"]), (cand["x2"], cand["y2"])]
                chain_pts = [
                    pt
                    for s in chain
                    for pt in ((s["x1"], s["y1"]), (s["x2"], s["y2"]))
                ]
                min_d = min(_dist(p1, p2) for p1 in c_pts for p2 in chain_pts)
                if min_d <= 48.0:
                    used[j] = True
                    chain.append(cand)
                    changed = True

        if len(chain) >= 2:
            xs = [p for s in chain for p in (s["x1"], s["x2"])]
            ys = [p for s in chain for p in (s["y1"], s["y2"])]
            total_len = round(sum(s["length_px"] for s in chain), 1)
            paths.append(
                {
                    "colour_group": seg.get("colour_group", "DARK"),
                    "segment_count": len(chain),
                    "total_length_px": total_len,
                    "mean_angle_deg": round(sum(s["angle_deg"] for s in chain) / len(chain), 1),
                    "bbox": {
                        "x": int(min(xs)),
                        "y": int(min(ys)),
                        "w": int(max(xs) - min(xs) + 1),
                        "h": int(max(ys) - min(ys) + 1),
                    },
                    "segments": chain[:10],
                }
            )
    return paths[:20]


def detect_visual_annotations(
    color_analysis_bgr: np.ndarray,
    *,
    region_bbox: dict[str, int] | None = None,
    run_external_label_ocr: bool = True,
) -> dict[str, Any]:
    """Detect all visual annotations separately from semantic interpretation:
      - Yellow boundary bands & yellow header bar + exact inner/outer frame geometry
      - Highlighted interior cells & yellow highlight strips
      - Coloured edge cells & interior coloured regions (red/orange, green, blue, purple/pink)
      - Diagonal lines (coloured and dark strokes) & connecting paths
      - External labels & numbered traversal indicators (e.g. '1s..21s', '118th', 'Chapter 1')

    Returns structured observations + unified `annotations` list + `annotation_overlay_bgr`.
    """
    h, w = color_analysis_bgr.shape[:2]
    area_total = float(max(h * w, 1))
    hsv = cv2.cvtColor(color_analysis_bgr, cv2.COLOR_BGR2HSV)
    gray = cv2.cvtColor(color_analysis_bgr, cv2.COLOR_BGR2GRAY)

    # 1. Yellow boundary bands, header bar, frame geometry, and interior highlights
    y_res = _extract_yellow_bands_and_frame(color_analysis_bgr, hsv)
    inner_bbox = region_bbox or y_res["yellow_frame_inner_bbox"]
    outer_bbox = y_res["yellow_frame_outer_bbox"] or inner_bbox

    # 2. Non-yellow chromatic markings: separate FILLED cells vs THIN strokes
    colour_ranges = [
        ("RED_ORANGE", [((0, 70, 65), (13, 255, 255)), ((165, 70, 65), (179, 255, 255))]),
        ("GREEN", [((43, 45, 55), (88, 255, 255))]),
        ("BLUE", [((92, 48, 55), (134, 255, 255))]),
        ("PURPLE_PINK", [((135, 42, 55), (164, 255, 255))]),
    ]
    coloured_edge_cells: list[dict[str, Any]] = []
    interior_coloured_regions: list[dict[str, Any]] = []
    colour_summary: dict[str, int] = {}
    colour_stroke_masks: dict[str, np.ndarray] = {}

    for cname, ranges in colour_ranges:
        raw_mask = np.zeros((h, w), dtype=np.uint8)
        for lo, hi in ranges:
            raw_mask = cv2.bitwise_or(raw_mask, cv2.inRange(hsv, np.array(lo), np.array(hi)))

        # Filled blocks survive a 7x7 morphological opening; thin 1-4px diagonal lines do not!
        filled_mask = cv2.morphologyEx(raw_mask, cv2.MORPH_OPEN, np.ones((7, 7), np.uint8))
        stroke_mask = cv2.subtract(raw_mask, cv2.dilate(filled_mask, np.ones((3, 3), np.uint8)))
        colour_stroke_masks[cname] = stroke_mask

        cnts, _ = cv2.findContours(filled_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        matched = 0
        for cnt in cnts:
            area = int(cv2.contourArea(cnt))
            if area < 75 or area > area_total * 0.12:
                continue
            x, y, bw, bh = cv2.boundingRect(cnt)
            # Exclude outer page photograph border artifacts
            if x <= 3 or y <= 3 or x + bw >= w - 3 or y + bh >= h - 3:
                continue
            matched += 1
            hex_col, hsv_mean = _sample_color_stats(color_analysis_bgr, hsv, filled_mask, x, y, bw, bh)

            # Determine whether cell is on the matrix perimeter (edge) or interior
            is_edge = False
            boundary_side = "INTERIOR"
            if inner_bbox is not None:
                ibx, iby, ibw, ibh = (
                    inner_bbox["x"],
                    inner_bbox["y"],
                    inner_bbox["w"],
                    inner_bbox["h"],
                )
                cx, cy = x + bw / 2.0, y + bh / 2.0
                edge_tol_x = max(25.0, ibw * 0.065)
                edge_tol_y = max(25.0, ibh * 0.065)
                in_box = (
                    ibx - 10 <= cx <= ibx + ibw + 10 and iby - 10 <= cy <= iby + ibh + 10
                )
                if not in_box:
                    boundary_side = "EXTERIOR"
                else:
                    if cx - ibx <= edge_tol_x:
                        is_edge = True
                        boundary_side = "LEFT_EDGE"
                    elif (ibx + ibw) - cx <= edge_tol_x:
                        is_edge = True
                        boundary_side = "RIGHT_EDGE"
                    elif cy - iby <= edge_tol_y:
                        is_edge = True
                        boundary_side = "TOP_EDGE"
                    elif (iby + ibh) - cy <= edge_tol_y:
                        is_edge = True
                        boundary_side = "BOTTOM_EDGE"

            entry = {
                "colour_group": cname,
                "bbox": {"x": int(x), "y": int(y), "w": int(bw), "h": int(bh)},
                "area_px": area,
                "hex": hex_col,
                "hsv": hsv_mean,
                "boundary": boundary_side,
            }
            if is_edge:
                if len(coloured_edge_cells) < 50:
                    coloured_edge_cells.append(entry)
            else:
                if len(interior_coloured_regions) < 50:
                    interior_coloured_regions.append(entry)
        colour_summary[cname] = matched

    total_chromatic_regions = sum(colour_summary.values())

    # 3. Diagonal lines & connecting paths (both coloured strokes and dark Bandha strokes)
    diagonal_lines: list[dict[str, Any]] = []
    if inner_bbox is not None:
        bx, by, bw, bh = inner_bbox["x"], inner_bbox["y"], inner_bbox["w"], inner_bbox["h"]
        min_len = max(40, int(min(bw, bh) * 0.10))

        # 3a. Coloured diagonal strokes (RED_ORANGE, BLUE, GREEN)
        for cname in ("RED_ORANGE", "BLUE", "GREEN"):
            smask = colour_stroke_masks[cname][by : by + bh, bx : bx + bw]
            smask = cv2.dilate(smask, np.ones((2, 2), np.uint8), iterations=1)
            lines = cv2.HoughLinesP(
                smask, 1, np.pi / 180.0, threshold=28, minLineLength=min_len, maxLineGap=16
            )
            if lines is not None:
                for ln in lines[:25]:
                    x1, y1, x2, y2 = [int(v) for v in ln[0]]
                    angle = abs(math.degrees(math.atan2(y2 - y1, x2 - x1)))
                    if 16.0 <= angle <= 74.0 or 106.0 <= angle <= 164.0:
                        length = round(math.hypot(x2 - x1, y2 - y1), 1)
                        diagonal_lines.append(
                            {
                                "x1": bx + x1,
                                "y1": by + y1,
                                "x2": bx + x2,
                                "y2": by + y2,
                                "angle_deg": round(angle, 1),
                                "length_px": length,
                                "colour_group": cname,
                                "source": "coloured_stroke_hough",
                            }
                        )

        # 3b. Dark diagonal lines (suppressing horizontal/vertical gridlines & small glyphs)
        roi_gray = gray[by : by + bh, bx : bx + bw]
        roi_inv = cv2.adaptiveThreshold(
            roi_gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 19, 8
        )
        # Keep only elongated connected components (aspect >= 2.5 or span >= min_len)
        n_cc, cc_labels, cc_stats, _ = cv2.connectedComponentsWithStats(roi_inv, connectivity=8)
        long_dark = np.zeros_like(roi_inv)
        for cid in range(1, n_cc):
            cw = int(cc_stats[cid, cv2.CC_STAT_WIDTH])
            ch = int(cc_stats[cid, cv2.CC_STAT_HEIGHT])
            if max(cw, ch) >= min_len and min(cw, ch) >= min_len * 0.45:
                long_dark[cc_labels == cid] = 255
        if np.any(long_dark):
            dlines = cv2.HoughLinesP(
                long_dark,
                1,
                np.pi / 180.0,
                threshold=45,
                minLineLength=max(55, int(min(bw, bh) * 0.14)),
                maxLineGap=14,
            )
            if dlines is not None:
                for ln in dlines[:15]:
                    x1, y1, x2, y2 = [int(v) for v in ln[0]]
                    angle = abs(math.degrees(math.atan2(y2 - y1, x2 - x1)))
                    if 20.0 <= angle <= 70.0 or 110.0 <= angle <= 160.0:
                        length = round(math.hypot(x2 - x1, y2 - y1), 1)
                        diagonal_lines.append(
                            {
                                "x1": bx + x1,
                                "y1": by + y1,
                                "x2": bx + x2,
                                "y2": by + y2,
                                "angle_deg": round(angle, 1),
                                "length_px": length,
                                "colour_group": "DARK",
                                "source": "dark_stroke_hough",
                            }
                        )

    connecting_paths = _group_diagonal_paths(diagonal_lines)

    # 4. External labels & numbered traversal indicators immediately outside the outer matrix frame
    external_labels: list[dict[str, Any]] = []
    numbered_traversal_indicators: list[dict[str, Any]] = []
    if outer_bbox is not None:
        ox, oy, ow, oh = outer_bbox["x"], outer_bbox["y"], outer_bbox["w"], outer_bbox["h"]
        # Define 4 margin zones outside outer_bbox (but inside outer decorative page frame ~6% margin)
        pad_x = max(35, int(w * 0.09))
        pad_y = max(30, int(h * 0.08))
        margin_zones = [
            ("LEFT_MARGIN", max(int(w * 0.04), ox - pad_x), max(0, oy - 10), max(0, ox - 3), min(h, oy + oh + 10)),
            ("RIGHT_MARGIN", min(w, ox + ow + 3), max(0, oy - 10), min(int(w * 0.96), ox + ow + pad_x), min(h, oy + oh + 10)),
            ("TOP_MARGIN", max(0, ox - 10), max(int(h * 0.04), oy - pad_y), min(w, ox + ow + 10), max(0, oy - 3)),
            ("BOTTOM_MARGIN", max(0, ox - 10), min(h, oy + oh + 3), min(w, ox + ow + 10), min(int(h * 0.96), oy + oh + pad_y)),
        ]

        inv_full = cv2.adaptiveThreshold(
            gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 21, 9
        )
        # Exclude yellow header bars from external label blobs
        for hb in y_res["header_bars"]:
            b = hb["bbox"]
            inv_full[max(0, b["y"] - 3) : min(h, b["y"] + b["h"] + 3), max(0, b["x"] - 3) : min(w, b["x"] + b["w"] + 3)] = 0

        for side_name, x1, y1, x2, y2 in margin_zones:
            if x2 - x1 < 12 or y2 - y1 < 12:
                continue
            zone_inv = inv_full[y1:y2, x1:x2]
            dil = cv2.dilate(zone_inv, np.ones((4, 6), np.uint8), iterations=1)
            cnts, _ = cv2.findContours(dil, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            for cnt in cnts:
                cx, cy, cw, ch = cv2.boundingRect(cnt)
                if 10 <= cw <= w * 0.22 and 8 <= ch <= h * 0.18 and cw * ch >= 110:
                    if len(external_labels) < 40:
                        external_labels.append(
                            {
                                "boundary": side_name,
                                "bbox": {"x": int(x1 + cx), "y": int(y1 + cy), "w": int(cw), "h": int(ch)},
                                "area_px": int(cw * ch),
                            }
                        )

            # Fast margin OCR to detect numbered traversal indicators (e.g. 1s..21s, 118th..125th, Title, Chapter 1)
            if run_external_label_ocr and np.mean(zone_inv > 0) > 0.004:
                zone_bgr = color_analysis_bgr[y1:y2, x1:x2]
                try:
                    data = pytesseract.image_to_data(
                        Image.fromarray(cv2.cvtColor(zone_bgr, cv2.COLOR_BGR2RGB)),
                        lang="eng",
                        config="--psm 6",
                        output_type=pytesseract.Output.DICT,
                    )
                    for txt, conf, lx, ly, lw, lh in zip(
                        data.get("text", []),
                        data.get("conf", []),
                        data.get("left", []),
                        data.get("top", []),
                        data.get("width", []),
                        data.get("height", []),
                    ):
                        cleaned = (txt or "").strip()
                        if not cleaned:
                            continue
                        if _TRAVERSAL_IND_RE.search(cleaned):
                            try:
                                c_score = max(0.0, min(1.0, float(conf) / 100.0))
                            except (TypeError, ValueError):
                                c_score = 0.0
                            if len(numbered_traversal_indicators) < 60:
                                numbered_traversal_indicators.append(
                                    {
                                        "text": cleaned,
                                        "boundary": side_name,
                                        "bbox": {
                                            "x": int(x1 + lx),
                                            "y": int(y1 + ly),
                                            "w": int(max(1, lw)),
                                            "h": int(max(1, lh)),
                                        },
                                        "confidence": round(c_score, 3),
                                    }
                                )
                except Exception:  # noqa: BLE001
                    pass

    # 5. Assemble unified typed VisualAnnotation records (all strictly UNRESOLVED!)
    annotations: list[VisualAnnotation] = []
    for yb in y_res["yellow_bands"]:
        annotations.append(
            VisualAnnotation(
                annotation_type="YELLOW_BOUNDARY_BAND",
                bbox=yb["bbox"],
                approximate_colour_hex=yb["hex"],
                colour_group="YELLOW",
                hsv_mean=yb["hsv"],
                associated_boundary=yb["boundary"],
                area_px=yb["area_px"],
                detection_confidence=0.92,
                visual_properties={"band_role_observed": yb["boundary"]},
            )
        )
    for hb in y_res["header_bars"]:
        annotations.append(
            VisualAnnotation(
                annotation_type="YELLOW_HEADER_BAR",
                bbox=hb["bbox"],
                approximate_colour_hex=hb["hex"],
                colour_group="YELLOW",
                hsv_mean=hb["hsv"],
                associated_boundary="TOP",
                area_px=hb["area_px"],
                detection_confidence=0.90,
            )
        )
    for hc in y_res["highlighted_cells"]:
        annotations.append(
            VisualAnnotation(
                annotation_type="HIGHLIGHTED_CELL",
                bbox=hc["bbox"],
                approximate_colour_hex=hc["hex"],
                colour_group="YELLOW",
                hsv_mean=hc["hsv"],
                associated_boundary="INTERIOR",
                area_px=hc["area_px"],
                detection_confidence=0.84,
            )
        )
    for ys in y_res["yellow_strips"]:
        annotations.append(
            VisualAnnotation(
                annotation_type="INTERIOR_COLOURED_REGION",
                bbox=ys["bbox"],
                approximate_colour_hex=ys["hex"],
                colour_group="YELLOW_STRIP",
                hsv_mean=ys["hsv"],
                associated_boundary="INTERIOR",
                area_px=ys["area_px"],
                detection_confidence=0.85,
                visual_properties={"strip_orientation": ys["orientation"]},
            )
        )
    for ce in coloured_edge_cells:
        annotations.append(
            VisualAnnotation(
                annotation_type="COLOURED_EDGE_CELL",
                bbox=ce["bbox"],
                approximate_colour_hex=ce["hex"],
                colour_group=ce["colour_group"],
                hsv_mean=ce["hsv"],
                associated_boundary=ce["boundary"],
                area_px=ce["area_px"],
                detection_confidence=0.86,
            )
        )
    for ic in interior_coloured_regions:
        annotations.append(
            VisualAnnotation(
                annotation_type="INTERIOR_COLOURED_REGION",
                bbox=ic["bbox"],
                approximate_colour_hex=ic["hex"],
                colour_group=ic["colour_group"],
                hsv_mean=ic["hsv"],
                associated_boundary=ic["boundary"],
                area_px=ic["area_px"],
                detection_confidence=0.82,
            )
        )
    for dl in diagonal_lines[:30]:
        annotations.append(
            VisualAnnotation(
                annotation_type="DIAGONAL_LINE",
                bbox={
                    "x": min(dl["x1"], dl["x2"]),
                    "y": min(dl["y1"], dl["y2"]),
                    "w": max(1, abs(dl["x2"] - dl["x1"])),
                    "h": max(1, abs(dl["y2"] - dl["y1"])),
                },
                polygon=[[float(dl["x1"]), float(dl["y1"])], [float(dl["x2"]), float(dl["y2"])]],
                colour_group=dl["colour_group"],
                associated_boundary="INTERIOR",
                detection_confidence=0.78,
                visual_properties={
                    "angle_deg": dl["angle_deg"],
                    "length_px": dl["length_px"],
                    "source": dl["source"],
                },
            )
        )
    for cp in connecting_paths:
        annotations.append(
            VisualAnnotation(
                annotation_type="CONNECTING_PATH",
                bbox=cp["bbox"],
                colour_group=cp["colour_group"],
                associated_boundary="INTERIOR",
                detection_confidence=0.74,
                visual_properties={
                    "segment_count": cp["segment_count"],
                    "total_length_px": cp["total_length_px"],
                    "mean_angle_deg": cp["mean_angle_deg"],
                },
            )
        )
    for nti in numbered_traversal_indicators:
        annotations.append(
            VisualAnnotation(
                annotation_type="NUMBERED_TRAVERSAL_INDICATOR",
                bbox=nti["bbox"],
                associated_boundary=nti["boundary"],
                detection_confidence=max(0.5, nti["confidence"]),
                visual_properties={"observed_text": nti["text"]},
            )
        )
    for el in external_labels[:25]:
        annotations.append(
            VisualAnnotation(
                annotation_type="EXTERNAL_LABEL",
                bbox=el["bbox"],
                associated_boundary=el["boundary"],
                area_px=el["area_px"],
                detection_confidence=0.70,
            )
        )

    # 6. Build representation #6: annotation_overlay_bgr
    overlay = build_annotation_overlay(
        color_analysis_bgr,
        inner_bbox=inner_bbox,
        yellow_bands=y_res["yellow_bands"],
        header_bars=y_res["header_bars"],
        highlighted_cells=y_res["highlighted_cells"],
        coloured_cells=coloured_edge_cells + interior_coloured_regions,
        diagonal_lines=diagonal_lines,
        traversal_indicators=numbered_traversal_indicators,
    )

    return {
        "yellow_pixel_ratio": y_res["yellow_ratio"],
        "yellow_bands": y_res["yellow_bands"],
        "header_bars": y_res["header_bars"],
        "frame_sides": y_res["frame_sides"],
        "yellow_frame_inner_bbox": y_res["yellow_frame_inner_bbox"],
        "yellow_frame_inner_quad": y_res["yellow_frame_inner_quad"],
        "yellow_frame_outer_bbox": y_res["yellow_frame_outer_bbox"],
        "highlighted_cells": y_res["highlighted_cells"],
        "yellow_strips": y_res["yellow_strips"],
        "coloured_edge_cells": coloured_edge_cells,
        "interior_coloured_regions": interior_coloured_regions,
        "colour_annotations": coloured_edge_cells + interior_coloured_regions,
        "colour_summary": colour_summary,
        "total_chromatic_regions": total_chromatic_regions,
        "diagonal_markings": diagonal_lines,
        "connecting_paths": connecting_paths,
        "external_labels": external_labels,
        "numbered_traversal_indicators": numbered_traversal_indicators,
        "annotations": [a.to_dict() for a in annotations],
        "overlay_bgr": overlay,
    }


def build_annotation_overlay(
    base_bgr: np.ndarray,
    *,
    inner_bbox: dict[str, int] | None = None,
    yellow_bands: list[dict[str, Any]] | None = None,
    header_bars: list[dict[str, Any]] | None = None,
    highlighted_cells: list[dict[str, Any]] | None = None,
    coloured_cells: list[dict[str, Any]] | None = None,
    diagonal_lines: list[dict[str, Any]] | None = None,
    traversal_indicators: list[dict[str, Any]] | None = None,
    cell_boxes_in_page: list[dict[str, int]] | None = None,
) -> np.ndarray:
    """Render a clean scholarly overlay visualization (Representation #6) onto a copy of base_bgr."""
    overlay = base_bgr.copy()
    if cell_boxes_in_page:
        for cb in cell_boxes_in_page:
            cv2.rectangle(
                overlay,
                (cb["x"], cb["y"]),
                (cb["x"] + cb["w"], cb["y"] + cb["h"]),
                (156, 105, 98),  # Muted indigo #62699C in BGR
                1,
            )
    if inner_bbox:
        cv2.rectangle(
            overlay,
            (inner_bbox["x"], inner_bbox["y"]),
            (inner_bbox["x"] + inner_bbox["w"], inner_bbox["y"] + inner_bbox["h"]),
            (128, 74, 69),  # Deep indigo #454A80 in BGR
            3,
        )
    for yb in yellow_bands or []:
        b = yb["bbox"]
        cv2.rectangle(overlay, (b["x"], b["y"]), (b["x"] + b["w"], b["y"] + b["h"]), (0, 195, 225), 2)
    for hb in header_bars or []:
        b = hb["bbox"]
        cv2.rectangle(overlay, (b["x"], b["y"]), (b["x"] + b["w"], b["y"] + b["h"]), (0, 165, 230), 2)
    for hc in highlighted_cells or []:
        b = hc["bbox"]
        cv2.rectangle(overlay, (b["x"], b["y"]), (b["x"] + b["w"], b["y"] + b["h"]), (0, 140, 255), 2)
    for cc in (coloured_cells or [])[:40]:
        b = cc["bbox"]
        cv2.rectangle(overlay, (b["x"], b["y"]), (b["x"] + b["w"], b["y"] + b["h"]), (53, 104, 185), 2)
    for dm in (diagonal_lines or [])[:25]:
        cv2.line(overlay, (dm["x1"], dm["y1"]), (dm["x2"], dm["y2"]), (40, 40, 220), 2)
    for nti in (traversal_indicators or [])[:40]:
        b = nti["bbox"]
        cv2.rectangle(overlay, (b["x"], b["y"]), (b["x"] + b["w"], b["y"] + b["h"]), (150, 90, 40), 1)
    return overlay
