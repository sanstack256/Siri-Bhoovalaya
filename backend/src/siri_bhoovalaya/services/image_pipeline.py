"""Reversible image preprocessing, cardinal orientation detection, perspective/skew correction,
illumination & shadow normalization, color-preserving analysis derivatives, and 3x3 coordinate mapping.

Maintains separate representations so color markings (yellow, red, blue, green, purple) are NEVER
destroyed during grayscale/thresholding for OCR, and every geometric step records an exact 3x3
homogeneous transformation matrix with verified forward/inverse reversibility.
"""

from dataclasses import asdict, dataclass
import hashlib
import math
import re
from typing import Any

import cv2
import numpy as np
from PIL import Image
import pytesseract

from siri_bhoovalaya.logging_config import get_logger

logger = get_logger(__name__)

_PRINTED_PAGE_RE = re.compile(r"[-–—]\s*(\d{1,4})\s*[-–—]")
_STANDALONE_NUM_RE = re.compile(r"\b(\d{1,4})\b")


@dataclass
class TransformRecord:
    """Immutable provenance record for a single image preprocessing step."""

    step: str
    params: dict[str, Any]
    input_size: list[int]  # [width, height]
    output_size: list[int]  # [width, height]
    matrix_3x3: list[list[float]]
    inverse_matrix_3x3: list[list[float]]
    parent_uri: str | None = None
    input_sha256: str | None = None
    output_sha256: str | None = None
    reversible: bool = True
    max_reversibility_error_px: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class CoordinateMapper:
    """Maintains an exact composed 3x3 homogeneous transformation chain between original
    page coordinates and processed/rectified coordinates, guaranteeing reversibility.
    """

    def __init__(self, matrix: np.ndarray | None = None) -> None:
        if matrix is None:
            self._m = np.eye(3, dtype=np.float64)
        else:
            self._m = np.asarray(matrix, dtype=np.float64).reshape(3, 3)

    @property
    def matrix(self) -> np.ndarray:
        return self._m.copy()

    @property
    def inverse_matrix(self) -> np.ndarray:
        return np.linalg.inv(self._m)

    def compose(self, next_matrix: np.ndarray) -> "CoordinateMapper":
        nxt = np.asarray(next_matrix, dtype=np.float64).reshape(3, 3)
        return CoordinateMapper(nxt @ self._m)

    @staticmethod
    def _apply(mat: np.ndarray, points: list[tuple[float, float]]) -> list[tuple[float, float]]:
        if not points:
            return []
        arr = np.array(points, dtype=np.float64).reshape(-1, 1, 2)
        out = cv2.perspectiveTransform(arr, mat).reshape(-1, 2)
        return [(float(x), float(y)) for x, y in out]

    def original_to_processed(
        self, points: list[tuple[float, float]]
    ) -> list[tuple[float, float]]:
        return self._apply(self._m, points)

    def processed_to_original(
        self, points: list[tuple[float, float]]
    ) -> list[tuple[float, float]]:
        return self._apply(self.inverse_matrix, points)

    def max_roundtrip_error(self, sample_points: list[tuple[float, float]]) -> float:
        if not sample_points:
            return 0.0
        fwd = self.original_to_processed(sample_points)
        rev = self.processed_to_original(fwd)
        max_err = 0.0
        for (ox, oy), (rx, ry) in zip(sample_points, rev):
            err = math.hypot(ox - rx, oy - ry)
            if err > max_err:
                max_err = err
        return max_err

    def check_reversibility(
        self, sample_points: list[tuple[float, float]], tol_px: float = 0.5
    ) -> bool:
        return self.max_roundtrip_error(sample_points) <= tol_px

    def to_list(self) -> list[list[float]]:
        return [[float(v) for v in row] for row in self._m.tolist()]

    def inverse_to_list(self) -> list[list[float]]:
        return [[float(v) for v in row] for row in self.inverse_matrix.tolist()]


def image_array_sha256(bgr_or_gray: np.ndarray) -> str:
    """Deterministic SHA-256 of raw pixel array shape + dtype + bytes."""
    h = hashlib.sha256()
    h.update(f"{bgr_or_gray.shape}:{bgr_or_gray.dtype}".encode("ascii"))
    h.update(np.ascontiguousarray(bgr_or_gray).tobytes())
    return h.hexdigest()


def decode_image(image_bytes: bytes) -> np.ndarray:
    arr = np.frombuffer(image_bytes, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Failed to decode image bytes into OpenCV BGR array.")
    return img


def encode_png(image: np.ndarray) -> bytes:
    ok, buf = cv2.imencode(".png", image)
    if not ok:
        raise RuntimeError("Failed to encode image as PNG.")
    return buf.tobytes()


def encode_jpeg_thumbnail(image: np.ndarray, max_dim: int = 420) -> bytes:
    h, w = image.shape[:2]
    scale = min(1.0, max_dim / max(h, w, 1))
    resized = cv2.resize(
        image,
        (max(1, int(round(w * scale))), max(1, int(round(h * scale)))),
        interpolation=cv2.INTER_AREA,
    )
    ok, buf = cv2.imencode(".jpg", resized, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
    if not ok:
        raise RuntimeError("Failed to encode JPEG thumbnail.")
    return buf.tobytes()


def rotate_90_cw_with_matrix(
    image: np.ndarray, rotation_cw_deg: int
) -> tuple[np.ndarray, np.ndarray]:
    """Apply exact 0/90/180/270 degree clockwise rotation and return (rotated, M_3x3).

    Uses exact pixel-coordinate mapping matching cv2.rotate so forward/inverse roundtrip error is 0.0 px.
    """
    rot = int(rotation_cw_deg) % 360
    h, w = image.shape[:2]
    if rot == 90:
        rotated = cv2.rotate(image, cv2.ROTATE_90_CLOCKWISE)
        # (x, y) -> (h - 1 - y, x)
        m33 = np.array(
            [[0.0, -1.0, float(h - 1)], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]],
            dtype=np.float64,
        )
        return rotated, m33
    if rot == 180:
        rotated = cv2.rotate(image, cv2.ROTATE_180)
        # (x, y) -> (w - 1 - x, h - 1 - y)
        m33 = np.array(
            [[-1.0, 0.0, float(w - 1)], [0.0, -1.0, float(h - 1)], [0.0, 0.0, 1.0]],
            dtype=np.float64,
        )
        return rotated, m33
    if rot == 270:
        rotated = cv2.rotate(image, cv2.ROTATE_90_COUNTERCLOCKWISE)
        # (x, y) -> (y, w - 1 - x)
        m33 = np.array(
            [[0.0, 1.0, 0.0], [-1.0, 0.0, float(w - 1)], [0.0, 0.0, 1.0]],
            dtype=np.float64,
        )
        return rotated, m33
    return image.copy(), np.eye(3, dtype=np.float64)


def rotate_image_with_matrix(image: np.ndarray, angle_deg: float) -> tuple[np.ndarray, np.ndarray]:
    """Rotate image by angle_deg (counter-clockwise positive) without clipping corners,
    returning (rotated_image, 3x3 homogeneous transformation matrix).
    """
    h, w = image.shape[:2]
    center = (w / 2.0, h / 2.0)
    m23 = cv2.getRotationMatrix2D(center, angle_deg, 1.0)
    cos = abs(m23[0, 0])
    sin = abs(m23[0, 1])
    new_w = int(round((h * sin) + (w * cos)))
    new_h = int(round((h * cos) + (w * sin)))
    m23[0, 2] += (new_w / 2.0) - center[0]
    m23[1, 2] += (new_h / 2.0) - center[1]

    rotated = cv2.warpAffine(
        image,
        m23,
        (new_w, new_h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_REPLICATE,
    )
    m33 = np.vstack([m23, [0.0, 0.0, 1.0]]).astype(np.float64)
    return rotated, m33


def _detect_yellow_header_orientation(bgr: np.ndarray) -> tuple[int | None, dict[str, Any]]:
    """Fast deterministic geometric cue: if a page contains a yellow matrix boundary frame AND
    a narrower yellow header bar (e.g. chapter/page strip), determine which cardinal rotation
    places the header bar horizontally ABOVE the matrix frame.
    """
    h, w = bgr.shape[:2]
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    ymask = cv2.inRange(hsv, np.array([14, 50, 95]), np.array([42, 255, 255]))
    ymask = cv2.morphologyEx(ymask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    # Bridge black printed text sitting inside yellow header strips (e.g., chapter/page labels)
    ymask_closed = cv2.morphologyEx(ymask, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))

    # Extract directional yellow strips cleanly to detect 3-sided or 4-sided frames AND detached header bars
    h_len = max(55, int(w * 0.14))
    v_len = max(55, int(h * 0.14))
    h_mask = cv2.morphologyEx(
        ymask_closed, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (h_len, 1))
    )
    v_mask = cv2.morphologyEx(
        ymask_closed, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, v_len))
    )

    h_strips: list[tuple[int, int, int, int, float]] = []
    for c in cv2.findContours(h_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        x, y, bw, bh = cv2.boundingRect(c)
        if bw >= w * 0.15 and bh <= h * 0.12 and bw > bh * 3.0:
            h_strips.append((x, y, bw, bh, float(bw * bh)))

    v_strips: list[tuple[int, int, int, int, float]] = []
    for c in cv2.findContours(v_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        x, y, bw, bh = cv2.boundingRect(c)
        if bh >= h * 0.15 and bw <= w * 0.12 and bh > bw * 3.0:
            v_strips.append((x, y, bw, bh, float(bw * bh)))

    # Identify main frame bounding box from longest bands
    long_h = [s for s in h_strips if s[2] >= w * 0.38]
    long_v = [s for s in v_strips if s[3] >= h * 0.38]
    if not long_h and not long_v:
        return None, {"yellow_frame_found": False}

    # Case A: Vertical header strip alongside vertical frame bands (90° or 270° rotated matrix!)
    # Works for BOTH 4-sided frames (2 long_v + 1 header) AND 3-sided spreads (1 long_v + 1 header, like p.4 & p.7!)
    if len(long_v) >= 1 and len(long_h) >= 1:
        all_v = sorted(v_strips, key=lambda s: s[0])
        if len(all_v) >= 2:
            # Frame vertical extent comes from long_v (and long_h vertical span)
            fx1 = min(min(s[0] for s in long_v), min(s[0] for s in long_h))
            fx2 = max(max(s[0] + s[2] for s in long_v), max(s[0] + s[2] for s in long_h))
            fy1 = min(min(s[1] for s in long_v), min(s[1] for s in long_h))
            fy2 = max(max(s[1] + s[3] for s in long_v), max(s[1] + s[3] for s in long_h))
            fh = fy2 - fy1
            for s in all_v:
                if s in long_v:
                    continue
                sx, sy, sbw, sbh, _ = s
                scy = sy + sbh / 2.0
                if 0.14 * fh <= sbh <= 0.78 * fh and fy1 - 25 <= scy <= fy2 + 25:
                    if sx + sbw < fx1 - 2:
                        return 90, {
                            "yellow_frame_found": True,
                            "header_position": "left_of_frame",
                            "frame_bbox": [fx1, fy1, fx2 - fx1, fh],
                            "header_bbox": [sx, sy, sbw, sbh],
                        }
                    if sx > fx2 + 2:
                        return 270, {
                            "yellow_frame_found": True,
                            "header_position": "right_of_frame",
                            "frame_bbox": [fx1, fy1, fx2 - fx1, fh],
                            "header_bbox": [sx, sy, sbw, sbh],
                        }

    # Case B: Horizontal header strip above/below horizontal frame bands (0° or 180°!)
    if len(long_h) >= 1 and len(long_v) >= 1:
        all_h = sorted(h_strips, key=lambda s: s[1])
        if len(all_h) >= 2:
            fx1 = min(min(s[0] for s in long_h), min(s[0] for s in long_v))
            fx2 = max(max(s[0] + s[2] for s in long_h), max(s[0] + s[2] for s in long_v))
            fy1 = min(min(s[1] for s in long_h), min(s[1] for s in long_v))
            fy2 = max(max(s[1] + s[3] for s in long_h), max(s[1] + s[3] for s in long_v))
            fw = fx2 - fx1
            for s in all_h:
                if s in long_h:
                    continue
                sx, sy, sbw, sbh, _ = s
                scx = sx + sbw / 2.0
                if 0.14 * fw <= sbw <= 0.78 * fw and fx1 - 25 <= scx <= fx2 + 25:
                    if sy + sbh < fy1 - 2:
                        return 0, {
                            "yellow_frame_found": True,
                            "header_position": "above_frame",
                            "frame_bbox": [fx1, fy1, fw, fy2 - fy1],
                            "header_bbox": [sx, sy, sbw, sbh],
                        }
                    if sy > fy2 + 2:
                        return 180, {
                            "yellow_frame_found": True,
                            "header_position": "below_frame",
                            "frame_bbox": [fx1, fy1, fw, fy2 - fy1],
                            "header_bbox": [sx, sy, sbw, sbh],
                        }

    # Case C: 3-sided yellow frame (continuation spread without detached header bar!)
    # Two parallel yellow bands + one perpendicular yellow band tells us EXACTLY whether the
    # matrix is sideways (90°/270° when 2 horizontal + 1 vertical) or upright/upside-down (0°/180° when 2 vertical + 1 horizontal)!
    if len(long_h) == 2 and len(long_v) == 1:
        return None, {
            "yellow_frame_found": True,
            "header_position": "none",
            "frame_axis": "sideways_90_or_270",
            "long_h_count": len(long_h),
            "long_v_count": len(long_v),
        }
    if len(long_v) == 2 and len(long_h) == 1:
        return None, {
            "yellow_frame_found": True,
            "header_position": "none",
            "frame_axis": "upright_0_or_180",
            "long_h_count": len(long_h),
            "long_v_count": len(long_v),
        }

    # Case D: 4-sided yellow frame on a portrait scan with detached header bar missed or absent
    if len(long_v) >= 2 and len(long_h) >= 2:
        # Check if frame is taller than wide on portrait scan (likely rotated 90°/270° if portrait!)
        v_span = max(s[3] for s in long_v)
        h_span = max(s[2] for s in long_h)
        return None, {
            "yellow_frame_found": True,
            "header_position": "none",
            "frame_axis": "four_sided",
            "frame_aspect_h_over_w": round(v_span / max(float(h_span), 1.0), 3),
        }

    return None, {"yellow_frame_found": False}


def _measure_text_line_axis(gray: np.ndarray) -> dict[str, float]:
    """Measure whether printed text/symbol lines run horizontally or vertically without using OCR."""
    h, w = gray.shape[:2]
    # Use central 80% to exclude outer decorative borders and page edges
    crop = gray[int(h * 0.10) : int(h * 0.90), int(w * 0.10) : int(w * 0.90)]
    if crop.size == 0:
        return {"h_var": 0.0, "v_var": 0.0, "hv_ratio": 1.0, "wide_blob_ratio": 0.5}

    inv = cv2.adaptiveThreshold(
        crop, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 25, 10
    )
    # Remove very long continuous lines so borders/gridlines don't bias text-line direction
    ch, cw = inv.shape[:2]
    h_long = cv2.morphologyEx(
        inv, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (max(20, cw // 8), 1))
    )
    v_long = cv2.morphologyEx(
        inv, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(20, ch // 8)))
    )
    text_only = cv2.subtract(inv, cv2.bitwise_or(h_long, v_long))

    # Measure horizontal vs vertical projection profile energy
    h_proj = np.mean(text_only > 0, axis=1)
    v_proj = np.mean(text_only > 0, axis=0)
    h_var = float(np.var(h_proj))
    v_var = float(np.var(v_proj))

    # Also measure aspect ratio of slightly dilated word/coordinate blobs
    dil = cv2.dilate(text_only, np.ones((2, 2), np.uint8), iterations=1)
    n_labels, _, stats, _ = cv2.connectedComponentsWithStats(dil, connectivity=8)
    wide = 0
    tall = 0
    for idx in range(1, n_labels):
        bw = int(stats[idx, cv2.CC_STAT_WIDTH])
        bh = int(stats[idx, cv2.CC_STAT_HEIGHT])
        area = int(stats[idx, cv2.CC_STAT_AREA])
        if area < 15 or bw > cw * 0.4 or bh > ch * 0.4:
            continue
        if bw > bh * 1.35:
            wide += 1
        elif bh > bw * 1.35:
            tall += 1
    wide_ratio = wide / float(max(wide + tall, 1))
    return {
        "h_var": round(h_var, 6),
        "v_var": round(v_var, 6),
        "hv_ratio": round((h_var + 1e-7) / (v_var + 1e-7), 3),
        "wide_blob_ratio": round(wide_ratio, 3),
        "wide_blobs": wide,
        "tall_blobs": tall,
    }


def _score_ocr_readability(bgr: np.ndarray, scale_max: int = 900) -> tuple[float, str]:
    """Quick deterministic OCR readability score (Kannada + ASCII letters/digits/coords) for orientation disambiguation.
    Crops out outer 7% background margin so desk/tablecloth textures never bias orientation.
    """
    h, w = bgr.shape[:2]
    my, mx = int(h * 0.06), int(w * 0.06)
    inner = bgr[my : max(my + 20, h - my), mx : max(mx + 20, w - mx)]
    ih, iw = inner.shape[:2]
    scale = min(1.0, scale_max / float(max(ih, iw, 1)))
    small = cv2.resize(
        inner,
        (max(1, int(round(iw * scale))), max(1, int(round(ih * scale)))),
        interpolation=cv2.INTER_AREA,
    )
    rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
    try:
        data = pytesseract.image_to_data(
            Image.fromarray(rgb),
            lang="kan+eng",
            config="--psm 3",
            output_type=pytesseract.Output.DICT,
        )
    except Exception:  # noqa: BLE001
        return 0.0, ""

    score = 0.0
    words: list[str] = []
    for txt, conf in zip(data.get("text", []), data.get("conf", [])):
        cleaned = (txt or "").strip()
        if not cleaned:
            continue
        try:
            c = float(conf)
        except (TypeError, ValueError):
            c = 0.0
        if c < 30.0:
            continue
        valid_chars = sum(
            1 for ch in cleaned if ("\u0C80" <= ch <= "\u0CFF") or ch.isalnum() or ch in ",.-|"
        )
        if valid_chars == 0:
            continue
        words.append(cleaned)
        bonus = 1.6 if any("\u0C80" <= ch <= "\u0CFF" for ch in cleaned) else 1.0
        if len(cleaned) >= 2:
            bonus *= 1.35
        score += valid_chars * (c / 100.0) * bonus

    joined = " ".join(words)
    if "ಅಧ್ಯಾಯ" in joined or "ಪುಟ" in joined or "ಸಿರಿಭೂವಲಯ" in joined or "Chapter" in joined or "ಸಂಖ್ಯೆ" in joined:
        score += 55.0
    if re.search(r"\b\d{1,2},\d{1,2}\b", joined):
        score += 35.0
    return round(score, 2), joined[:240]


def _trim_white_letterbox(bgr: np.ndarray) -> np.ndarray:
    """Trim pure-white PDF letterbox padding around a landscape photo pasted onto a portrait page."""
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    non_white = gray < 248
    ys = np.where(np.mean(non_white, axis=1) > 0.02)[0]
    xs = np.where(np.mean(non_white, axis=0) > 0.02)[0]
    if len(ys) < 40 or len(xs) < 40:
        return bgr
    return bgr[int(ys[0]) : int(ys[-1]) + 1, int(xs[0]) : int(xs[-1]) + 1]


def _score_upright_kannada_vs_flipped(bgr: np.ndarray, scale_max: int = 950) -> float:
    """Distinguish upright (0°) vs upside-down (180°) cleanly by scoring Kannada letters &
    top-margin header text (digits like 0/1/6/8/9 are rotationally symmetric and unreliable for 180°!).
    """
    trimmed = _trim_white_letterbox(bgr)
    h, w = trimmed.shape[:2]
    my, mx = int(h * 0.03), int(w * 0.03)
    inner = trimmed[my : max(my + 20, h - my), mx : max(mx + 20, w - mx)]
    ih, iw = inner.shape[:2]
    scale = min(1.0, scale_max / float(max(ih, iw, 1)))
    small = cv2.resize(
        inner,
        (max(1, int(round(iw * scale))), max(1, int(round(ih * scale)))),
        interpolation=cv2.INTER_AREA,
    )
    rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
    score = 0.0
    try:
        data = pytesseract.image_to_data(
            Image.fromarray(rgb),
            lang="kan",
            config="--psm 6",
            output_type=pytesseract.Output.DICT,
        )
        for txt, conf in zip(data.get("text", []), data.get("conf", [])):
            cleaned = (txt or "").strip()
            if not cleaned:
                continue
            try:
                c = float(conf)
            except (TypeError, ValueError):
                c = 0.0
            if c < 35.0:
                continue
            kchars = sum(1 for ch in cleaned if "\u0C80" <= ch <= "\u0CFF")
            if kchars > 0:
                score += kchars * (c / 100.0) * (1.4 if kchars >= 2 else 1.0)
    except Exception:  # noqa: BLE001
        pass

    # Strong bonus if the EXTERIOR TOP margin (strictly above any yellow matrix frame!) contains readable Kannada running header!
    hsv_i = cv2.cvtColor(inner, cv2.COLOR_BGR2HSV)
    ym_i = cv2.inRange(hsv_i, np.array([14, 50, 95]), np.array([42, 255, 255]))
    y_rows = np.where(np.mean(ym_i > 0, axis=1) > 0.08)[0]
    top_end = int(y_rows[0]) if len(y_rows) > 0 and int(y_rows[0]) >= 20 else max(25, int(ih * 0.20))
    top_strip = inner[:top_end, :]
    if top_strip.shape[0] >= 18:
        try:
            top_txt = pytesseract.image_to_string(
                Image.fromarray(cv2.cvtColor(top_strip, cv2.COLOR_BGR2RGB)),
                lang="kan+eng",
                config="--psm 6",
            )
            top_k = sum(1 for ch in top_txt if "\u0C80" <= ch <= "\u0CFF")
            score += top_k * 2.5
            for kw in ("ಸಿರಿಭೂವಲಯ", "ಅಧ್ಯಾಯ", "ಪುಟ", "ಸಿದ್ಧಾಂತ", "ಪಾಹುಡ", "ಮ್ಯಾಟ್ರಿಕ್ಸ್", "ಸಂಖ್ಯೆ", "Mapping"):
                if kw in top_txt:
                    score += 80.0
        except Exception:  # noqa: BLE001
            pass
    return round(score, 2)


def detect_cardinal_orientation(bgr: np.ndarray) -> tuple[int, str, dict[str, Any]]:
    """Detect whether an image requires 0°, 90°, 180°, or 270° clockwise rotation to be upright.

    Purely evidence-based (NEVER uses page index):
    1. Yellow matrix header-bar geometry relative to yellow matrix frame (fast, exact).
    2. 3-sided yellow frame axis + Kannada-weighted upright vs upside-down disambiguation.
    3. Running-title margin detection + Tesseract OSD + multi-orientation OCR readability.
    """
    h, w = bgr.shape[:2]

    # Signal 1: Yellow header bar relative to yellow matrix frame
    y_rot, y_info = _detect_yellow_header_orientation(bgr)
    if y_rot is not None:
        return y_rot, "yellow_header_geometry", y_info

    # Signal 1b: 3-sided yellow frame restricts valid orientations to either {90, 270} or {0, 180}
    frame_axis = y_info.get("frame_axis")
    if frame_axis == "sideways_90_or_270":
        scores_2 = {}
        for deg in (90, 270):
            rot_img, _ = rotate_90_cw_with_matrix(bgr, deg)
            scores_2[deg] = _score_upright_kannada_vs_flipped(rot_img)
        best_deg = 90 if scores_2[90] >= scores_2[270] else 270
        return best_deg, f"yellow_3side_frame_{best_deg}cw", {"scores": scores_2, **y_info}
    if frame_axis == "upright_0_or_180":
        scores_2 = {}
        for deg in (0, 180):
            rot_img, _ = rotate_90_cw_with_matrix(bgr, deg)
            scores_2[deg] = _score_upright_kannada_vs_flipped(rot_img)
        best_deg = 0 if scores_2[0] >= scores_2[180] else 180
        return best_deg, f"yellow_3side_frame_{best_deg}cw", {"scores": scores_2, **y_info}

    # Signal 1c: Running book header check on LEFT margin (vertical bottom-to-top title on sideways plates,
    # e.g., p.2/p.3/p.6/p.66 where interior symbols alone can be ambiguous!)
    if h > w * 1.08:
        left_strip = bgr[:, int(w * 0.04) : int(w * 0.24)]
        left_90, _ = rotate_90_cw_with_matrix(left_strip, 90)
        try:
            l_txt = pytesseract.image_to_string(
                Image.fromarray(cv2.cvtColor(left_90, cv2.COLOR_BGR2RGB)),
                lang="kan+eng",
                config="--psm 6",
            )
            l_k = sum(1 for ch in l_txt if "\u0C80" <= ch <= "\u0CFF")
            if l_k >= 12 or any(
                tok in l_txt for tok in ("ಸಿರಿಭೂವಲಯ", "ಅಧ್ಯಾಯ", "ಪಾಹುಡ", "ಸಿದ್ಧಾಂತ", "ಭಾಷ್ಯ")
            ):
                return 90, "left_margin_running_title_90cw", {
                    "margin_kannada_chars": l_k,
                    "margin_snippet": l_txt[:160],
                    **y_info,
                }
        except Exception:  # noqa: BLE001
            pass

    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    axis = _measure_text_line_axis(gray)

    # Signal 2: Tesseract OSD on downscaled inner grayscale copy
    osd_rot: int | None = None
    osd_conf = 0.0
    try:
        my, mx = int(h * 0.06), int(w * 0.06)
        inner_g = gray[my : max(my + 20, h - my), mx : max(mx + 20, w - mx)]
        scale = min(1.0, 1100.0 / float(max(inner_g.shape[:2], default=1)))
        small = cv2.resize(
            inner_g,
            (max(1, int(round(inner_g.shape[1] * scale))), max(1, int(round(inner_g.shape[0] * scale)))),
            interpolation=cv2.INTER_AREA,
        )
        osd = pytesseract.image_to_osd(Image.fromarray(small), output_type=pytesseract.Output.DICT)
        rot_cand = int(osd.get("rotate", 0)) % 360
        osd_conf = float(osd.get("orientation_conf", 0.0))
        if rot_cand in (0, 90, 180, 270) and osd_conf >= 1.5:
            osd_rot = rot_cand
    except Exception:  # noqa: BLE001
        pass

    if osd_rot is not None and osd_conf >= 4.0:
        return osd_rot, "tesseract_osd_high_conf", {
            "osd_rotate": osd_rot,
            "osd_conf": round(osd_conf, 3),
            "axis": axis,
            **y_info,
        }

    portrait_scan = h > w * 1.08
    strongly_vertical_text = axis["hv_ratio"] < 0.65 or axis["wide_blob_ratio"] < 0.36
    has_yellow_frame = bool(y_info.get("yellow_frame_found"))

    if not portrait_scan and not strongly_vertical_text and (osd_rot in (None, 0)):
        return 0, "upright_landscape_or_square", {
            "osd_rotate": osd_rot,
            "osd_conf": round(osd_conf, 3),
            "axis": axis,
            **y_info,
        }

    # Signal 3: Compare candidate cardinal orientations via OCR readability score
    candidates = [0, 90]
    if osd_rot in (180, 270) and osd_rot not in candidates:
        candidates.append(osd_rot)
    if strongly_vertical_text and 270 not in candidates:
        candidates.append(270)

    scores: dict[int, float] = {}
    snippets: dict[int, str] = {}
    for deg in candidates:
        rot_img, _ = rotate_90_cw_with_matrix(bgr, deg)
        sc, snip = _score_ocr_readability(rot_img)
        scores[deg] = sc
        snippets[deg] = snip

    if max(scores.values(), default=0.0) < 20.0 and (portrait_scan or has_yellow_frame):
        for deg in (270, 180):
            if deg not in scores:
                rot_img, _ = rotate_90_cw_with_matrix(bgr, deg)
                sc, snip = _score_ocr_readability(rot_img)
                scores[deg] = sc
                snippets[deg] = snip

    best_deg = max(scores, key=lambda d: scores[d])
    best_score = scores[best_deg]
    score_0 = scores.get(0, 0.0)

    if best_deg != 0:
        if best_score < max(score_0 * 1.30, 15.0) and not (
            strongly_vertical_text and best_deg in (90, 270) and best_score >= score_0 * 1.1
        ):
            best_deg = 0
            method = "readability_keep_0"
        else:
            method = f"ocr_readability_{best_deg}cw"
    else:
        method = "ocr_readability_0"

    return best_deg, method, {
        "scores": scores,
        "osd_rotate": osd_rot,
        "osd_conf": round(osd_conf, 3),
        "axis": axis,
        **y_info,
    }


def analyze_image_quality(bgr_image: np.ndarray) -> dict[str, Any]:
    """Compute real, measurable image quality indicators — never fabricated."""
    gray = cv2.cvtColor(bgr_image, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape[:2]

    lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    mean_brightness = float(np.mean(gray))
    std_contrast = float(np.std(gray))

    # Illumination unevenness across 4x4 grid of blocks
    bh, bw = max(1, h // 4), max(1, w // 4)
    block_means = [
        float(np.mean(gray[r * bh : (r + 1) * bh, c * bw : (c + 1) * bw]))
        for r in range(4)
        for c in range(4)
    ]
    illum_range = float(max(block_means) - min(block_means))
    uneven_illumination = illum_range > 32.0

    # Shadow and overexposure ratios
    shadow_ratio = float(np.mean(gray < 48))
    glare_ratio = float(np.mean(gray > 245))

    # Skew estimate via Hough lines
    skew_deg = detect_skew_angle(gray)

    blur_warning = lap_var < 60.0
    blur_severity = "SEVERE" if lap_var < 25.0 else "MODERATE" if lap_var < 60.0 else "SHARP"
    low_contrast = std_contrast < 28.0
    dark_exposure = mean_brightness < 75.0
    overexposed = mean_brightness > 238.0

    # Deterministic composite quality indicator (0.0..1.0) strictly derived from measured signals
    sharpness_term = min(1.0, lap_var / 140.0)
    contrast_term = min(1.0, std_contrast / 55.0)
    illum_term = max(0.0, 1.0 - max(0.0, illum_range - 15.0) / 110.0)
    exposure_term = 1.0 - min(1.0, abs(mean_brightness - 165.0) / 120.0)
    quality_score = round(
        0.35 * sharpness_term + 0.25 * contrast_term + 0.20 * illum_term + 0.20 * exposure_term,
        3,
    )

    warnings: list[str] = []
    if blur_warning:
        warnings.append(f"Blur detected ({blur_severity}, Laplacian variance={lap_var:.1f}).")
    if low_contrast:
        warnings.append(f"Low contrast detected (std={std_contrast:.1f}); text may be faded.")
    if uneven_illumination:
        warnings.append(f"Uneven illumination detected across page (range={illum_range:.1f}).")
    if dark_exposure:
        warnings.append(f"Dark exposure detected (mean brightness={mean_brightness:.1f}).")
    if overexposed:
        warnings.append(f"Overexposure detected (mean brightness={mean_brightness:.1f}).")
    if abs(skew_deg) > 1.5:
        warnings.append(f"Page skew detected ({skew_deg:.2f} deg).")

    return {
        "width": w,
        "height": h,
        "laplacian_variance": round(lap_var, 2),
        "blur_warning": blur_warning,
        "blur_severity": blur_severity,
        "mean_brightness": round(mean_brightness, 2),
        "contrast_std": round(std_contrast, 2),
        "low_contrast_warning": low_contrast,
        "illumination_range": round(illum_range, 2),
        "uneven_illumination": uneven_illumination,
        "shadow_pixel_ratio": round(shadow_ratio, 4),
        "glare_pixel_ratio": round(glare_ratio, 4),
        "dark_exposure_warning": dark_exposure,
        "overexposed_warning": overexposed,
        "skew_angle_deg": round(skew_deg, 3),
        "quality_score": quality_score,
        "warnings": warnings,
    }


def detect_skew_angle(gray: np.ndarray, max_abs_angle: float = 12.0) -> float:
    """Estimate fine page/matrix skew angle in degrees using long near-horizontal/vertical lines.

    Positive angle means content is rotated clockwise (rotate CCW by +angle to deskew).
    Filters out short decorative border arcs and diagonal Bandha lines.
    """
    h, w = gray.shape[:2]
    edges = cv2.Canny(gray, 50, 150, apertureSize=3)
    min_len = max(45, int(min(h, w) * 0.14))
    lines = cv2.HoughLinesP(
        edges,
        rho=1,
        theta=np.pi / 720.0,
        threshold=70,
        minLineLength=min_len,
        maxLineGap=12,
    )
    if lines is None:
        return 0.0

    angles: list[float] = []
    weights: list[float] = []
    for line in lines[:, 0]:
        x1, y1, x2, y2 = line
        dx = float(x2 - x1)
        dy = float(y2 - y1)
        length = math.hypot(dx, dy)
        if length < min_len:
            continue
        ang = math.degrees(math.atan2(dy, dx))
        # Normalize to [-45, 45] relative to nearest cardinal axis (horizontal or vertical)
        if ang > 45.0:
            ang -= 90.0
        elif ang < -45.0:
            ang += 90.0
        if abs(ang) <= max_abs_angle:
            angles.append(ang)
            weights.append(length)

    if len(angles) < 3:
        return 0.0

    # Length-weighted median (robust against diagonal Bandha strokes & decorative borders)
    order = np.argsort(angles)
    sorted_ang = np.array(angles)[order]
    sorted_w = np.array(weights)[order]
    cdf = np.cumsum(sorted_w) / max(float(np.sum(sorted_w)), 1e-9)
    idx = int(np.searchsorted(cdf, 0.5))
    return float(sorted_ang[min(idx, len(sorted_ang) - 1)])


def _order_quad_points(pts: np.ndarray) -> np.ndarray:
    rect = np.zeros((4, 2), dtype=np.float32)
    s = pts.sum(axis=1)
    rect[0] = pts[np.argmin(s)]  # top-left
    rect[2] = pts[np.argmax(s)]  # bottom-right
    diff = np.diff(pts, axis=1).reshape(-1)
    rect[1] = pts[np.argmin(diff)]  # top-right
    rect[3] = pts[np.argmax(diff)]  # bottom-left
    return rect


def detect_and_correct_page_perspective(
    bgr: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
    """Detect photographed page quadrilateral when substantial perspective keystone distortion
    exists (dark background around tilted paper), returning (warped_bgr, H_3x3, meta).

    Conservative by design: ONLY warps when a clean 4-corner page sheet covers 40%..92% of the
    frame AND exhibits measurable keystone angle (> 2.5°) so upright flat scans are untouched.
    """
    h, w = bgr.shape[:2]
    frame_area = float(h * w)
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    blur = cv2.GaussianBlur(gray, (7, 7), 0)

    # Check if frame edges are significantly darker than center (indicating photographed page on desk)
    border_pixels = np.concatenate(
        [gray[: max(5, h // 40), :].ravel(), gray[-max(5, h // 40) :, :].ravel()]
    )
    center_med = float(np.median(gray[h // 4 : (3 * h) // 4, w // 4 : (3 * w) // 4]))
    border_med = float(np.median(border_pixels))
    if center_med - border_med < 25.0:
        return bgr, np.eye(3, dtype=np.float64), {"applied": False, "reason": "no_dark_margin"}

    _, mask = cv2.threshold(blur, int(max(40, (center_med + border_med) * 0.5)), 255, cv2.THRESH_BINARY)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not cnts:
        return bgr, np.eye(3, dtype=np.float64), {"applied": False, "reason": "no_page_contour"}

    largest = max(cnts, key=cv2.contourArea)
    area = float(cv2.contourArea(largest))
    area_ratio = area / max(frame_area, 1.0)
    if not (0.42 <= area_ratio <= 0.93):
        return bgr, np.eye(3, dtype=np.float64), {
            "applied": False,
            "reason": "area_ratio_out_of_range",
            "area_ratio": round(area_ratio, 3),
        }

    peri = cv2.arcLength(largest, True)
    approx = cv2.approxPolyDP(largest, 0.025 * peri, True)
    if len(approx) != 4 or not cv2.isContourConvex(approx):
        return bgr, np.eye(3, dtype=np.float64), {
            "applied": False,
            "reason": "non_quad_page_contour",
            "vertices": len(approx),
        }

    src = _order_quad_points(approx.reshape(4, 2).astype(np.float32))
    tl, tr, br, bl = src
    top_w = float(np.linalg.norm(tr - tl))
    bot_w = float(np.linalg.norm(br - bl))
    left_h = float(np.linalg.norm(bl - tl))
    right_h = float(np.linalg.norm(br - tr))

    # Measure keystone distortion (ratio mismatch between opposite edges)
    w_diff = abs(top_w - bot_w) / max(top_w, bot_w, 1.0)
    h_diff = abs(left_h - right_h) / max(left_h, right_h, 1.0)
    if max(w_diff, h_diff) < 0.035:
        return bgr, np.eye(3, dtype=np.float64), {
            "applied": False,
            "reason": "minimal_keystone",
            "width_ratio_diff": round(w_diff, 4),
            "height_ratio_diff": round(h_diff, 4),
        }

    out_w = max(100, int(round(max(top_w, bot_w))))
    out_h = max(100, int(round(max(left_h, right_h))))
    dst = np.array(
        [[0, 0], [out_w - 1, 0], [out_w - 1, out_h - 1], [0, out_h - 1]],
        dtype=np.float32,
    )
    h_mat = cv2.getPerspectiveTransform(src, dst).astype(np.float64)
    # Check invertibility before applying
    if abs(float(np.linalg.det(h_mat))) < 1e-8:
        return bgr, np.eye(3, dtype=np.float64), {"applied": False, "reason": "singular_homography"}

    warped = cv2.warpPerspective(
        bgr, h_mat, (out_w, out_h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE
    )
    return warped, h_mat, {
        "applied": True,
        "source_quad": [[round(float(x), 2), round(float(y), 2)] for x, y in src.tolist()],
        "width_ratio_diff": round(w_diff, 4),
        "height_ratio_diff": round(h_diff, 4),
    }


def _normalize_color_illumination(bgr_image: np.ndarray) -> np.ndarray:
    """Shadow & uneven-illumination normalization in LAB space that strictly PRESERVES
    hue/saturation of yellow, red, orange, green, blue, and purple markings!
    """
    lab = cv2.cvtColor(bgr_image, cv2.COLOR_BGR2LAB)
    l_ch, a_ch, b_ch = cv2.split(lab)

    # Estimate slow illumination field via large morphological closing on L channel
    h, w = l_ch.shape[:2]
    k = max(31, int(min(h, w) * 0.05) | 1)
    k = min(k, 101)
    bg = cv2.GaussianBlur(l_ch, (k, k), 0)
    # Divide out shadow gradients gently while preserving highlights & colored paper saturation
    bg_f = np.maximum(bg.astype(np.float32), 20.0)
    norm_l = np.clip((l_ch.astype(np.float32) / bg_f) * 215.0, 0, 255).astype(np.uint8)
    # Blend 65% normalized + 35% original L to prevent amplifying paper grain
    blended_l = cv2.addWeighted(norm_l, 0.65, l_ch, 0.35, 0)
    merged = cv2.merge([blended_l, a_ch, b_ch])
    return cv2.cvtColor(merged, cv2.COLOR_LAB2BGR)


def enhance_document_image(
    bgr_image: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, dict[str, Any]]:
    """Generate distinct non-destructive processing representations from a geometrically corrected image:
      - grayscale: clean 8-bit grayscale
      - enhanced_bgr: illumination-normalized, denoised, contrast-enhanced image for glyph recognition
      - color_analysis_bgr: shadow-normalized full-color image preserving yellow/red/blue/green/purple markings
      - thresholded: inverted adaptive-thresholded foreground mask for structure analysis
    """
    color_analysis_bgr = _normalize_color_illumination(bgr_image)
    grayscale = cv2.cvtColor(bgr_image, cv2.COLOR_BGR2GRAY)

    # Shadow/illumination division on grayscale for recognition clarity
    h, w = grayscale.shape[:2]
    k = max(25, int(min(h, w) * 0.04) | 1)
    k = min(k, 81)
    bg = cv2.GaussianBlur(grayscale, (k, k), 0)
    bg_safe = np.maximum(bg.astype(np.float32), 18.0)
    illum_norm = np.clip((grayscale.astype(np.float32) / bg_safe) * 235.0, 0, 255).astype(np.uint8)

    # Local contrast enhancement (CLAHE) + edge-preserving denoising
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    clahe_img = clahe.apply(illum_norm)
    denoised = cv2.fastNlMeansDenoising(
        clahe_img, None, h=6, templateWindowSize=7, searchWindowSize=15
    )

    enhanced_bgr = cv2.cvtColor(denoised, cv2.COLOR_GRAY2BGR)
    thresholded = cv2.adaptiveThreshold(
        denoised,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY_INV,
        25,
        10,
    )

    params = {
        "illumination_kernel": k,
        "clahe_clip_limit": 2.0,
        "clahe_tile_grid": [8, 8],
        "nlm_h": 6,
        "adaptive_block_size": 25,
        "adaptive_c": 10,
        "color_preserved_in_color_analysis": True,
    }
    return grayscale, enhanced_bgr, color_analysis_bgr, thresholded, params


def extract_printed_page_number_and_header(
    original_bgr: np.ndarray,
    upright_bgr: np.ndarray,
    rotation_cw_deg: int = 0,
) -> tuple[str | None, str, str]:
    """Extract printed page number (stored separately from PDF page index) and header text.

    Inspects BOTH upright top/bottom margins AND rotated left/right/original bottom margins because
    landscape plates in printed books often carry the printed page number upright along the book's
    portrait foot margin!
    """
    uh, uw = upright_bgr.shape[:2]
    top_crop = upright_bgr[: max(30, int(uh * 0.16)), :]
    bot_crop = upright_bgr[int(uh * 0.86) :, :]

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

    for candidate_text in (header_text, footer_text):
        m = _PRINTED_PAGE_RE.search(candidate_text)
        if m:
            return m.group(1), "EXTRACTED_OCR", header_text

    # Check bottom & top strips of ORIGINAL image AND upright left margin (rotated upright)
    # Using upscaled Otsu + --psm 11 (sparse text) cleanly reads '- 39 -' below ornate decorative borders!
    oh, ow = original_bgr.shape[:2]
    strips_to_check: list[np.ndarray] = [
        original_bgr[int(oh * 0.85) : int(oh * 0.96), int(ow * 0.28) : int(ow * 0.72)],
        original_bgr[int(oh * 0.04) : int(oh * 0.15), int(ow * 0.28) : int(ow * 0.72)],
    ]
    left_strip = upright_bgr[int(uh * 0.25) : int(uh * 0.75), int(uw * 0.04) : int(uw * 0.18)]
    left_strip_rot_ccw, _ = rotate_90_cw_with_matrix(left_strip, 270)
    left_strip_rot_cw, _ = rotate_90_cw_with_matrix(left_strip, 90)
    strips_to_check.extend([left_strip_rot_ccw, left_strip_rot_cw])

    for strip in strips_to_check:
        if strip.size == 0 or min(strip.shape[:2]) < 12:
            continue
        try:
            g = cv2.cvtColor(strip, cv2.COLOR_BGR2GRAY)
            up = cv2.resize(g, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)
            _, bw = cv2.threshold(up, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
            txt = pytesseract.image_to_string(
                Image.fromarray(bw),
                lang="eng",
                config="--psm 11 -c tessedit_char_whitelist=0123456789-–— ",
            ).strip()
            m = _PRINTED_PAGE_RE.search(txt)
            if m:
                val = int(m.group(1))
                if 1 <= val <= 999:
                    return str(val), "EXTRACTED_OCR", header_text
        except Exception:  # noqa: BLE001
            continue

    # Final check: top-center standalone number
    top_center = upright_bgr[: max(25, int(uh * 0.08)), int(uw * 0.35) : int(uw * 0.65)]
    if top_center.size > 0:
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


def run_preprocessing_pipeline(
    original_bgr: np.ndarray,
    parent_uri: str | None = None,
    *,
    parent_artifact_ref: str | None = None,
    auto_cardinal_orientation: bool = True,
    auto_perspective_correction: bool = True,
    auto_deskew: bool = True,
) -> dict[str, Any]:
    """Execute the full reversible preprocessing pipeline preserving all distinct representations
    and complete transformation provenance (type, params, input/output dims, 3x3 matrix, parent URI,
    SHA-256, and verified coordinate reversibility).
    """
    parent_uri = parent_uri or parent_artifact_ref or "unknown://source"
    orig_h, orig_w = original_bgr.shape[:2]
    orig_sha = image_array_sha256(original_bgr)
    mapper = CoordinateMapper()
    transforms: list[dict[str, Any]] = []

    current_bgr = original_bgr.copy()
    current_sha = orig_sha

    # Step 1: Evidence-based cardinal orientation detection (0° / 90° / 180° / 270° CW)
    cardinal_rot = 0
    cardinal_method = "disabled"
    cardinal_evidence: dict[str, Any] = {}
    if auto_cardinal_orientation:
        cardinal_rot, cardinal_method, cardinal_evidence = detect_cardinal_orientation(current_bgr)

    if cardinal_rot in (90, 180, 270):
        in_h, in_w = current_bgr.shape[:2]
        rotated_bgr, m_card = rotate_90_cw_with_matrix(current_bgr, cardinal_rot)
        step_mapper = CoordinateMapper(m_card)
        step_err = step_mapper.max_roundtrip_error(
            [(0.0, 0.0), (float(in_w - 1), float(in_h - 1)), (in_w / 2.0, in_h / 2.0)]
        )
        mapper = mapper.compose(m_card)
        out_sha = image_array_sha256(rotated_bgr)
        transforms.append(
            TransformRecord(
                step="cardinal_orientation_correction",
                params={
                    "rotation_cw_degrees": cardinal_rot,
                    "detection_method": cardinal_method,
                    "evidence": cardinal_evidence,
                },
                input_size=[in_w, in_h],
                output_size=[rotated_bgr.shape[1], rotated_bgr.shape[0]],
                matrix_3x3=step_mapper.to_list(),
                inverse_matrix_3x3=step_mapper.inverse_to_list(),
                parent_uri=parent_uri,
                input_sha256=current_sha,
                output_sha256=out_sha,
                reversible=step_err <= 0.1,
                max_reversibility_error_px=round(step_err, 5),
            ).to_dict()
        )
        current_bgr = rotated_bgr
        current_sha = out_sha

    # Step 2: Optional conservative perspective correction on photographed pages with clear keystone
    if auto_perspective_correction:
        in_h, in_w = current_bgr.shape[:2]
        warped_bgr, h_persp, persp_meta = detect_and_correct_page_perspective(current_bgr)
        if persp_meta.get("applied"):
            step_mapper = CoordinateMapper(h_persp)
            step_err = step_mapper.max_roundtrip_error(
                [(in_w * 0.2, in_h * 0.2), (in_w * 0.8, in_h * 0.8), (in_w * 0.5, in_h * 0.5)]
            )
            mapper = mapper.compose(h_persp)
            out_sha = image_array_sha256(warped_bgr)
            transforms.append(
                TransformRecord(
                    step="page_perspective_correction",
                    params=persp_meta,
                    input_size=[in_w, in_h],
                    output_size=[warped_bgr.shape[1], warped_bgr.shape[0]],
                    matrix_3x3=step_mapper.to_list(),
                    inverse_matrix_3x3=step_mapper.inverse_to_list(),
                    parent_uri=parent_uri,
                    input_sha256=current_sha,
                    output_sha256=out_sha,
                    reversible=step_err <= 0.5,
                    max_reversibility_error_px=round(step_err, 5),
                ).to_dict()
            )
            current_bgr = warped_bgr
            current_sha = out_sha

    # Assess image quality on the upright page (before fine deskew so skew_angle_deg reflects real scan skew!)
    quality = analyze_image_quality(current_bgr)
    skew_deg = float(quality["skew_angle_deg"])

    # Step 3: Fine deskew rotation if measurable skew in [0.35°, 12.0°]
    if auto_deskew and 0.35 <= abs(skew_deg) <= 12.0:
        in_h, in_w = current_bgr.shape[:2]
        deskewed_bgr, m_deskew = rotate_image_with_matrix(current_bgr, skew_deg)
        step_mapper = CoordinateMapper(m_deskew)
        step_err = step_mapper.max_roundtrip_error(
            [(0.0, 0.0), (float(in_w - 1), float(in_h - 1)), (in_w / 2.0, in_h / 2.0)]
        )
        mapper = mapper.compose(m_deskew)
        out_sha = image_array_sha256(deskewed_bgr)
        transforms.append(
            TransformRecord(
                step="orientation_deskew",
                params={"skew_angle_deg": round(skew_deg, 3)},
                input_size=[in_w, in_h],
                output_size=[deskewed_bgr.shape[1], deskewed_bgr.shape[0]],
                matrix_3x3=step_mapper.to_list(),
                inverse_matrix_3x3=step_mapper.inverse_to_list(),
                parent_uri=parent_uri,
                input_sha256=current_sha,
                output_sha256=out_sha,
                reversible=step_err <= 0.2,
                max_reversibility_error_px=round(step_err, 5),
            ).to_dict()
        )
        current_bgr = deskewed_bgr
        current_sha = out_sha

    geometrically_corrected_bgr = current_bgr
    geo_h, geo_w = geometrically_corrected_bgr.shape[:2]

    # Step 4: Non-destructive derivative image generation (preserving color in color_analysis_bgr!)
    grayscale, enhanced_bgr, color_analysis_bgr, thresholded, enh_params = enhance_document_image(
        geometrically_corrected_bgr
    )
    identity = np.eye(3, dtype=np.float64).tolist()
    transforms.append(
        TransformRecord(
            step="illumination_color_and_recognition_enhancement",
            params=enh_params,
            input_size=[geo_w, geo_h],
            output_size=[geo_w, geo_h],
            matrix_3x3=identity,
            inverse_matrix_3x3=identity,
            parent_uri=parent_uri,
            input_sha256=current_sha,
            output_sha256=image_array_sha256(enhanced_bgr),
            reversible=True,
            max_reversibility_error_px=0.0,
        ).to_dict()
    )

    # Verify end-to-end coordinate reversibility across corners and interior of original page
    sample_pts = [
        (0.0, 0.0),
        (float(orig_w - 1), 0.0),
        (float(orig_w - 1), float(orig_h - 1)),
        (0.0, float(orig_h - 1)),
        (orig_w * 0.5, orig_h * 0.5),
        (orig_w * 0.25, orig_h * 0.75),
    ]
    max_rev_err = mapper.max_roundtrip_error(sample_pts)
    reversibility_ok = max_rev_err <= 0.5

    return {
        "quality": quality,
        "transforms": transforms,
        "coordinate_mapper": mapper,
        "cardinal_rotation_cw": cardinal_rot,
        "cardinal_rotation_method": cardinal_method,
        "reversibility_ok": reversibility_ok,
        "reversibility_max_error_px": round(max_rev_err, 5),
        "input_sha256": orig_sha,
        "output_sha256": current_sha,
        # Separate image representations (1..5; #6 annotation_overlay & #7 cell crops created downstream)
        "original_bgr": original_bgr,
        "geometrically_corrected_bgr": geometrically_corrected_bgr,
        "orientation_corrected_bgr": geometrically_corrected_bgr,  # backward-compatible alias
        "grayscale": grayscale,
        "enhanced_bgr": enhanced_bgr,
        "color_analysis_bgr": color_analysis_bgr,
        "thresholded": thresholded,
    }
