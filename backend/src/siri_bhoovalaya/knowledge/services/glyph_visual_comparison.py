"""Computer-vision glyph visual descriptor extraction and palaeographic similarity comparison.

Operates directly on actual glyph crop pixels (NEVER relies on Unicode range detection as the
primary means of identifying historical glyph forms).

Extracts:
  1. Shape descriptors: log-Hu invariant moments, aspect ratio, extent, solidity, compactness, symmetry.
  2. Stroke topology: morphological skeleton density, connected components, enclosed holes (Euler number),
     stroke endpoints, and stroke branch/junction points.
  3. Structural similarity (SSIM + Normalized Cross-Correlation) on centered 32x32 normalized glyph templates.

SCIENTIFIC RULE:
Visual similarity is a measurable palaeographic cue ONLY — it NEVER proves historical descent,
shared script identity, or phonetic equivalence without independent source evidence.
"""

import math
from typing import Any

import cv2
import numpy as np


def _normalize_glyph_binary(image_bytes: bytes, size: int = 32) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
    """Decode a glyph crop and produce a tight, centered binary foreground mask + grayscale template."""
    arr = np.frombuffer(image_bytes, dtype=np.uint8)
    bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if bgr is None:
        raise ValueError("Unable to decode glyph crop image bytes.")

    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)
    l_ch = lab[:, :, 0]
    h, w = l_ch.shape[:2]

    # Otsu inverted foreground extraction (white glyph on black background)
    _, fg = cv2.threshold(l_ch, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    fg = cv2.morphologyEx(fg, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))

    ys, xs = np.where(fg > 0)
    if len(xs) < 4:
        empty = np.zeros((size, size), dtype=np.uint8)
        return empty, np.full((size, size), 255, dtype=np.uint8), {
            "source_width": w,
            "source_height": h,
            "ink_pixels": 0,
            "aspect_ratio": 1.0,
            "is_empty": True,
        }

    x1, x2 = int(xs.min()), int(xs.max()) + 1
    y1, y2 = int(ys.min()), int(ys.max()) + 1
    tight_fg = fg[y1:y2, x1:x2]
    tight_gray = l_ch[y1:y2, x1:x2]
    th, tw = tight_fg.shape[:2]

    # Preserve aspect ratio inside a centered (size x size) square canvas with 2px margin
    inner_sz = size - 4
    scale = inner_sz / float(max(th, tw, 1))
    nw = max(1, int(round(tw * scale)))
    nh = max(1, int(round(th * scale)))
    res_fg = cv2.resize(tight_fg, (nw, nh), interpolation=cv2.INTER_AREA)
    _, res_fg = cv2.threshold(res_fg, 80, 255, cv2.THRESH_BINARY)
    res_gray = cv2.resize(tight_gray, (nw, nh), interpolation=cv2.INTER_AREA)

    canvas_fg = np.zeros((size, size), dtype=np.uint8)
    canvas_gray = np.full((size, size), 255, dtype=np.uint8)
    oy = (size - nh) // 2
    ox = (size - nw) // 2
    canvas_fg[oy : oy + nh, ox : ox + nw] = res_fg
    canvas_gray[oy : oy + nh, ox : ox + nw] = res_gray

    return canvas_fg, canvas_gray, {
        "source_width": w,
        "source_height": h,
        "tight_width": tw,
        "tight_height": th,
        "ink_pixels": int(len(xs)),
        "aspect_ratio": round(tw / float(max(th, 1)), 4),
        "is_empty": False,
    }


def _morphological_skeleton(binary_255: np.ndarray) -> np.ndarray:
    """Deterministic morphological thinning skeleton without extra contrib packages."""
    img = (binary_255 > 0).astype(np.uint8) * 255
    skel = np.zeros_like(img)
    elem = cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
    for _ in range(32):
        eroded = cv2.erode(img, elem)
        opened = cv2.dilate(eroded, elem)
        temp = cv2.subtract(img, opened)
        skel = cv2.bitwise_or(skel, temp)
        img = eroded
        if cv2.countNonZero(img) == 0:
            break
    return skel


def extract_glyph_visual_descriptor(image_bytes: bytes) -> dict[str, Any]:
    """Compute a complete, serializable visual descriptor (shape + topology + compact structural grid)
    from a glyph crop image.
    """
    fg32, gray32, base = _normalize_glyph_binary(image_bytes, size=32)
    if base["is_empty"]:
        return {
            **base,
            "hu_moments": [0.0] * 7,
            "solidity": 0.0,
            "extent": 0.0,
            "compactness": 0.0,
            "h_symmetry": 0.0,
            "v_symmetry": 0.0,
            "component_count": 0,
            "hole_count": 0,
            "euler_number": 0,
            "skeleton_density": 0.0,
            "endpoint_count": 0,
            "junction_count": 0,
            "grid_8x8": [0.0] * 64,
        }

    # 1. Hu invariant moments (log-signed scale for numerical stability)
    m = cv2.moments(fg32)
    raw_hu = cv2.HuMoments(m).ravel()
    hu_log = [
        round(float(-math.copysign(1.0, v) * math.log10(abs(v))) if abs(v) > 1e-12 else 0.0, 4)
        for v in raw_hu
    ]

    # 2. Contour shape properties (solidity, extent, compactness, hole count)
    cnts, hierarchy = cv2.findContours(fg32, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    total_area = float(np.sum(fg32 > 0))
    total_peri = sum(float(cv2.arcLength(c, True)) for c in cnts)
    compactness = round(
        min(1.0, (4.0 * math.pi * total_area) / max(total_peri * total_peri, 1.0)), 4
    )

    all_pts = np.vstack(cnts) if cnts else np.zeros((1, 1, 2), dtype=np.int32)
    hull = cv2.convexHull(all_pts)
    hull_area = max(float(cv2.contourArea(hull)), 1.0)
    solidity = round(min(1.0, total_area / hull_area), 4)
    extent = round(min(1.0, total_area / float(32 * 32)), 4)

    # Connected components & enclosed holes (Euler number = components - holes)
    n_cc, _ = cv2.connectedComponents(fg32, connectivity=8)
    comp_count = max(0, n_cc - 1)
    hole_count = 0
    if hierarchy is not None and len(hierarchy) > 0:
        for h_row in hierarchy[0]:
            if h_row[3] != -1:  # Has parent contour => enclosed hole!
                hole_count += 1
    euler = comp_count - hole_count

    # Horizontal & vertical mirror symmetry (IoU with flipped mask)
    fg_bool = fg32 > 0
    h_flip = np.fliplr(fg_bool)
    v_flip = np.flipud(fg_bool)
    h_sym = round(float(np.sum(fg_bool & h_flip)) / max(float(np.sum(fg_bool | h_flip)), 1.0), 4)
    v_sym = round(float(np.sum(fg_bool & v_flip)) / max(float(np.sum(fg_bool | v_flip)), 1.0), 4)

    # 3. Stroke topology from morphological skeleton
    skel = _morphological_skeleton(fg32)
    skel_bin = (skel > 0).astype(np.uint8)
    skel_px = int(np.sum(skel_bin))
    skel_density = round(skel_px / float(32 * 32), 4)

    # 8-neighbor count per skeleton pixel: 1 neighbor => endpoint, >= 3 neighbors => junction/branch
    k_nb = np.array([[1, 1, 1], [1, 0, 1], [1, 1, 1]], dtype=np.uint8)
    nb_count = cv2.filter2D(skel_bin, -1, k_nb)
    endpoints = int(np.sum((skel_bin == 1) & (nb_count == 1)))
    junctions = int(np.sum((skel_bin == 1) & (nb_count >= 3)))

    # 4. Compact 8x8 spatial ink-density descriptor (64 floats for fast stored structural comparison)
    grid_8 = cv2.resize(fg32.astype(np.float32) / 255.0, (8, 8), interpolation=cv2.INTER_AREA)
    grid_64 = [round(float(v), 4) for v in grid_8.ravel()]

    return {
        **base,
        "hu_moments": hu_log,
        "solidity": solidity,
        "extent": extent,
        "compactness": compactness,
        "h_symmetry": h_sym,
        "v_symmetry": v_sym,
        "component_count": comp_count,
        "hole_count": hole_count,
        "euler_number": euler,
        "skeleton_density": skel_density,
        "endpoint_count": endpoints,
        "junction_count": junctions,
        "grid_8x8": grid_64,
    }


def _compute_ssim_32(img_a: np.ndarray, img_b: np.ndarray) -> float:
    """Compute Wang et al. Structural Similarity Index (SSIM) on two 32x32 grayscale glyph crops."""
    a = img_a.astype(np.float64)
    b = img_b.astype(np.float64)
    c1 = (0.01 * 255.0) ** 2
    c2 = (0.03 * 255.0) ** 2
    mu_a, mu_b = float(np.mean(a)), float(np.mean(b))
    var_a, var_b = float(np.var(a)), float(np.var(b))
    cov_ab = float(np.mean((a - mu_a) * (b - mu_b)))
    num = (2.0 * mu_a * mu_b + c1) * (2.0 * cov_ab + c2)
    den = (mu_a**2 + mu_b**2 + c1) * (var_a + var_b + c2)
    return max(0.0, min(1.0, float(num / max(den, 1e-9))))


def compare_glyph_descriptors(
    desc_a: dict[str, Any],
    desc_b: dict[str, Any],
    *,
    image_bytes_a: bytes | None = None,
    image_bytes_b: bytes | None = None,
) -> dict[str, Any]:
    """Compare two glyphs across shape, structural similarity, and stroke topology.

    Works either from pre-computed `visual_descriptor_json` OR directly from raw crop image bytes
    (which additionally computes pixel-level 32x32 SSIM & binary IoU).
    """
    if desc_a.get("is_empty") or desc_b.get("is_empty"):
        return {
            "overall_visual_similarity": 0.0,
            "shape_similarity": 0.0,
            "structural_similarity": 0.0,
            "topology_similarity": 0.0,
            "note": "One or both glyph crops are visually empty.",
            "palaeographic_caution": "Visual similarity does NOT establish historical descent or linguistic identity.",
        }

    # 1. Shape similarity (Hu moments + aspect + solidity + symmetry)
    hu_a = np.array(desc_a.get("hu_moments", [0.0] * 7), dtype=np.float64)
    hu_b = np.array(desc_b.get("hu_moments", [0.0] * 7), dtype=np.float64)
    hu_dist = float(np.linalg.norm(hu_a[:5] - hu_b[:5]))
    hu_sim = math.exp(-hu_dist / 4.5)

    asp_diff = abs(float(desc_a.get("aspect_ratio", 1.0)) - float(desc_b.get("aspect_ratio", 1.0)))
    asp_sim = math.exp(-asp_diff / 0.65)
    sol_sim = 1.0 - abs(float(desc_a.get("solidity", 0.0)) - float(desc_b.get("solidity", 0.0)))
    sym_sim = 1.0 - 0.5 * (
        abs(float(desc_a.get("h_symmetry", 0.0)) - float(desc_b.get("h_symmetry", 0.0)))
        + abs(float(desc_a.get("v_symmetry", 0.0)) - float(desc_b.get("v_symmetry", 0.0)))
    )
    shape_sim = max(0.0, min(1.0, 0.45 * hu_sim + 0.25 * asp_sim + 0.15 * sol_sim + 0.15 * sym_sim))

    # 2. Structural similarity (8x8 spatial cosine/correlation + exact 32x32 SSIM when image bytes provided)
    g_a = np.array(desc_a.get("grid_8x8", [0.0] * 64), dtype=np.float64)
    g_b = np.array(desc_b.get("grid_8x8", [0.0] * 64), dtype=np.float64)
    denom = float(np.linalg.norm(g_a) * np.linalg.norm(g_b))
    grid_cos = float(np.dot(g_a, g_b) / denom) if denom > 1e-8 else 0.0

    ssim_val = None
    iou_val = None
    if image_bytes_a and image_bytes_b:
        fg_a, gray_a, _ = _normalize_glyph_binary(image_bytes_a, size=32)
        fg_b, gray_b, _ = _normalize_glyph_binary(image_bytes_b, size=32)
        ssim_val = _compute_ssim_32(gray_a, gray_b)
        ba, bb = fg_a > 0, fg_b > 0
        iou_val = float(np.sum(ba & bb)) / max(float(np.sum(ba | bb)), 1.0)
        struct_sim = 0.50 * ssim_val + 0.30 * iou_val + 0.20 * max(0.0, grid_cos)
    else:
        struct_sim = max(0.0, min(1.0, grid_cos))

    # 3. Stroke topology similarity (holes, Euler number, endpoints, junctions, skeleton density)
    hole_diff = abs(int(desc_a.get("hole_count", 0)) - int(desc_b.get("hole_count", 0)))
    comp_diff = abs(int(desc_a.get("component_count", 0)) - int(desc_b.get("component_count", 0)))
    ep_diff = abs(int(desc_a.get("endpoint_count", 0)) - int(desc_b.get("endpoint_count", 0)))
    junc_diff = abs(int(desc_a.get("junction_count", 0)) - int(desc_b.get("junction_count", 0)))
    sk_diff = abs(float(desc_a.get("skeleton_density", 0.0)) - float(desc_b.get("skeleton_density", 0.0)))

    topo_sim = (
        0.35 * math.exp(-hole_diff / 1.2)
        + 0.20 * math.exp(-comp_diff / 1.5)
        + 0.20 * math.exp(-ep_diff / 4.0)
        + 0.15 * math.exp(-junc_diff / 4.0)
        + 0.10 * math.exp(-sk_diff / 0.08)
    )
    topo_sim = max(0.0, min(1.0, topo_sim))

    overall = round(0.45 * struct_sim + 0.30 * shape_sim + 0.25 * topo_sim, 4)

    return {
        "overall_visual_similarity": overall,
        "shape_similarity": round(shape_sim, 4),
        "structural_similarity": round(struct_sim, 4),
        "topology_similarity": round(topo_sim, 4),
        "ssim_32x32": round(ssim_val, 4) if ssim_val is not None else None,
        "binary_iou_32x32": round(iou_val, 4) if iou_val is not None else None,
        "topology_comparison": {
            "holes_a": desc_a.get("hole_count"),
            "holes_b": desc_b.get("hole_count"),
            "euler_a": desc_a.get("euler_number"),
            "euler_b": desc_b.get("euler_number"),
            "endpoints_a": desc_a.get("endpoint_count"),
            "endpoints_b": desc_b.get("endpoint_count"),
            "junctions_a": desc_a.get("junction_count"),
            "junctions_b": desc_b.get("junction_count"),
        },
        "palaeographic_caution": (
            "Visual similarity compares pixel shape, structure, and stroke topology only. "
            "It does NOT prove historical script descent, identical phonetic value, or linguistic equivalence."
        ),
    }
