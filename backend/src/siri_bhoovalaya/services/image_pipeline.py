"""Deterministic image quality analysis, preprocessing pipeline, transformation provenance, and reversible coordinate mapping."""

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import cv2
import numpy as np

from siri_bhoovalaya import __version__ as SOFTWARE_VERSION


def encode_png(img: np.ndarray) -> bytes:
    ok, buf = cv2.imencode(".png", img)
    if not ok:
        raise ValueError("Failed to encode image as PNG.")
    return buf.tobytes()


def decode_image(data: bytes) -> np.ndarray:
    arr = np.frombuffer(data, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Unable to decode image bytes.")
    return img


@dataclass
class TransformationRecord:
    parent_artifact: str
    transformation_type: str
    parameters: dict
    input_dimensions: list[int]
    output_dimensions: list[int]
    software_version: str
    timestamp: str
    output_checksum: str
    coordinate_transform: dict

    def to_dict(self) -> dict:
        return asdict(self)


class CoordinateMapper:
    """Reversible 2D coordinate mapper chaining 3x3 homogeneous transforms.

    Maps points between original page coordinates and rectified/processed image coordinates.
    """

    def __init__(self, forward_matrix: np.ndarray | None = None) -> None:
        if forward_matrix is None:
            self.forward = np.eye(3, dtype=np.float64)
        else:
            self.forward = np.asarray(forward_matrix, dtype=np.float64).reshape(3, 3)

    def compose(self, next_matrix_3x3: np.ndarray) -> "CoordinateMapper":
        m = np.asarray(next_matrix_3x3, dtype=np.float64).reshape(3, 3)
        return CoordinateMapper(m @ self.forward)

    @property
    def inverse(self) -> np.ndarray:
        return np.linalg.inv(self.forward)

    def original_to_processed(self, x: float, y: float) -> tuple[float, float]:
        pt = self.forward @ np.array([x, y, 1.0], dtype=np.float64)
        w = pt[2] if abs(pt[2]) > 1e-12 else 1.0
        return float(pt[0] / w), float(pt[1] / w)

    def processed_to_original(self, x: float, y: float) -> tuple[float, float]:
        pt = self.inverse @ np.array([x, y, 1.0], dtype=np.float64)
        w = pt[2] if abs(pt[2]) > 1e-12 else 1.0
        return float(pt[0] / w), float(pt[1] / w)

    def map_polygon_to_original(self, polygon: list[list[float]]) -> list[list[float]]:
        out = []
        for x, y in polygon:
            ox, oy = self.processed_to_original(x, y)
            out.append([round(ox, 2), round(oy, 2)])
        return out

    def check_reversibility(self, sample_points: list[tuple[float, float]], tol_px: float = 0.5) -> bool:
        for x, y in sample_points:
            px, py = self.original_to_processed(x, y)
            rx, ry = self.processed_to_original(px, py)
            if abs(rx - x) > tol_px or abs(ry - y) > tol_px:
                return False
        return True

    def to_dict(self) -> dict:
        return {
            "forward_3x3": [[round(float(v), 8) for v in row] for row in self.forward],
            "inverse_3x3": [[round(float(v), 8) for v in row] for row in self.inverse],
        }

    @classmethod
    def from_dict(cls, data: dict) -> "CoordinateMapper":
        return cls(np.array(data["forward_3x3"], dtype=np.float64))


def analyze_image_quality(img_bgr: np.ndarray) -> dict:
    """Measure blur, skew, illumination, glare, shadows, edge clipping, curvature, and grid contrast."""
    h, w = img_bgr.shape[:2]
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)

    # 1. Blur (Laplacian variance)
    lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    is_blurry = lap_var < 60.0

    # 2. Skew angle from dominant near-horizontal Hough lines
    edges = cv2.Canny(gray, 50, 150, apertureSize=3)
    lines = cv2.HoughLinesP(
        edges, 1, np.pi / 180.0, threshold=max(40, min(w, h) // 10), minLineLength=max(30, w // 8), maxLineGap=15
    )
    angles: list[float] = []
    if lines is not None:
        for line in lines[:, 0, :]:
            x1, y1, x2, y2 = line
            dx = x2 - x1
            dy = y2 - y1
            if abs(dx) > abs(dy) and abs(dx) > 10:
                ang = float(np.degrees(np.arctan2(dy, dx)))
                if -20.0 <= ang <= 20.0:
                    angles.append(ang)
    skew_angle = float(np.median(angles)) if angles else 0.0
    has_skew = abs(skew_angle) > 0.75

    # 3. Uneven illumination & shadow score (4x4 grid luminance std dev)
    bh, bw = max(1, h // 4), max(1, w // 4)
    block_means = [
        float(gray[r * bh : (r + 1) * bh, c * bw : (c + 1) * bw].mean())
        for r in range(4)
        for c in range(4)
    ]
    illum_std = float(np.std(block_means))
    uneven_illumination = illum_std > 28.0
    shadow_ratio = float(np.mean(gray < 45))
    has_shadows = shadow_ratio > 0.25 and illum_std > 25.0

    # 4. Glare (overexposed near-white saturation)
    glare_ratio = float(np.mean(gray >= 252))
    has_glare = glare_ratio > 0.35 and float(np.mean(gray)) > 235.0

    # 5. Edge clipping / occlusion indicator (dark ink directly touching frame borders)
    border_strip = max(2, min(h, w) // 200)
    dark = gray < 120
    border_dark = (
        float(dark[:border_strip, :].mean())
        + float(dark[-border_strip:, :].mean())
        + float(dark[:, :border_strip].mean())
        + float(dark[:, -border_strip:].mean())
    ) / 4.0
    possible_cropping = border_dark > 0.35

    # 6. Grid/foreground contrast
    p5, p95 = np.percentile(gray, [5, 95])
    contrast_span = float(p95 - p5)
    faded_lines = contrast_span < 55.0

    # 7. Curvature proxy: spread of horizontal line angles
    angle_iqr = float(np.percentile(angles, 75) - np.percentile(angles, 25)) if len(angles) >= 6 else 0.0
    has_curvature = angle_iqr > 3.5

    warnings: list[str] = []
    if is_blurry:
        warnings.append(f"Low sharpness detected (Laplacian variance={lap_var:.1f}).")
    if has_skew:
        warnings.append(f"Page skew detected ({skew_angle:.2f} deg).")
    if uneven_illumination:
        warnings.append(f"Uneven illumination detected (block std={illum_std:.1f}).")
    if has_shadows:
        warnings.append("Significant dark shadow regions detected.")
    if has_glare:
        warnings.append("High glare / overexposure detected.")
    if possible_cropping:
        warnings.append("Dark content touches image border; possible cropping or occlusion.")
    if faded_lines:
        warnings.append(f"Low contrast / faded lines detected (span={contrast_span:.1f}).")
    if has_curvature:
        warnings.append(f"Baseline angle variance indicates possible page curvature (IQR={angle_iqr:.2f} deg).")

    return {
        "width": w,
        "height": h,
        "blur_laplacian_variance": round(lap_var, 2),
        "is_blurry": is_blurry,
        "skew_angle_deg": round(skew_angle, 3),
        "has_skew": has_skew,
        "illumination_std": round(illum_std, 2),
        "uneven_illumination": uneven_illumination,
        "shadow_ratio": round(shadow_ratio, 4),
        "has_shadows": has_shadows,
        "glare_ratio": round(glare_ratio, 4),
        "has_glare": has_glare,
        "possible_cropping_or_occlusion": possible_cropping,
        "contrast_span": round(contrast_span, 2),
        "faded_lines": faded_lines,
        "curvature_angle_iqr": round(angle_iqr, 3),
        "has_curvature": has_curvature,
        "warnings": warnings,
    }


def rotate_image_with_matrix(img: np.ndarray, angle_deg: float) -> tuple[np.ndarray, np.ndarray]:
    """Rotate image around center without clipping and return 3x3 homogeneous forward matrix."""
    h, w = img.shape[:2]
    cx, cy = w / 2.0, h / 2.0
    m23 = cv2.getRotationMatrix2D((cx, cy), angle_deg, 1.0)
    cos = abs(m23[0, 0])
    sin = abs(m23[0, 1])
    new_w = int(np.ceil(h * sin + w * cos))
    new_h = int(np.ceil(h * cos + w * sin))
    m23[0, 2] += (new_w / 2.0) - cx
    m23[1, 2] += (new_h / 2.0) - cy
    rotated = cv2.warpAffine(
        img,
        m23,
        (new_w, new_h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(255, 255, 255),
    )
    m33 = np.vstack([m23, [0.0, 0.0, 1.0]])
    return rotated, m33


def normalize_illumination(img_bgr: np.ndarray) -> np.ndarray:
    """Apply gentle CLAHE on LAB L-channel to normalize lighting while preserving colour."""
    lab = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2LAB)
    l_ch, a_ch, b_ch = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    l_norm = clahe.apply(l_ch)
    merged = cv2.merge([l_norm, a_ch, b_ch])
    return cv2.cvtColor(merged, cv2.COLOR_LAB2BGR)


def denoise_image(img_bgr: np.ndarray) -> np.ndarray:
    return cv2.fastNlMeansDenoisingColored(img_bgr, None, 5, 5, 7, 15)


def to_grayscale(img_bgr: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)


def adaptive_threshold(gray: np.ndarray) -> np.ndarray:
    block_size = max(15, (min(gray.shape[:2]) // 40) | 1)
    return cv2.adaptiveThreshold(
        gray,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY_INV,
        block_size,
        8,
    )


def detect_edges(gray: np.ndarray) -> np.ndarray:
    return cv2.Canny(gray, 50, 150)


def order_quad_points(pts: np.ndarray) -> np.ndarray:
    """Order 4 points consistently as [top-left, top-right, bottom-right, bottom-left]."""
    pts = np.asarray(pts, dtype=np.float32).reshape(4, 2)
    rect = np.zeros((4, 2), dtype=np.float32)
    s = pts.sum(axis=1)
    rect[0] = pts[np.argmin(s)]
    rect[2] = pts[np.argmax(s)]
    diff = np.diff(pts, axis=1).reshape(-1)
    rect[1] = pts[np.argmin(diff)]
    rect[3] = pts[np.argmax(diff)]
    return rect


def rectify_perspective(img_bgr: np.ndarray, quad_pts: list[list[float]]) -> tuple[np.ndarray, np.ndarray]:
    """Warp quadrilateral region into upright rectangle and return 3x3 homography."""
    src = order_quad_points(np.array(quad_pts, dtype=np.float32))
    tl, tr, br, bl = src
    width_top = float(np.linalg.norm(tr - tl))
    width_bot = float(np.linalg.norm(br - bl))
    height_left = float(np.linalg.norm(bl - tl))
    height_right = float(np.linalg.norm(br - tr))
    out_w = max(32, int(round(max(width_top, width_bot))))
    out_h = max(32, int(round(max(height_left, height_right))))

    dst = np.array(
        [[0, 0], [out_w - 1, 0], [out_w - 1, out_h - 1], [0, out_h - 1]],
        dtype=np.float32,
    )
    homography = cv2.getPerspectiveTransform(src, dst)
    warped = cv2.warpPerspective(
        img_bgr,
        homography,
        (out_w, out_h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_REPLICATE,
    )
    return warped, homography.astype(np.float64)


def run_preprocessing_pipeline(
    img_bgr: np.ndarray, parent_artifact_ref: str
) -> dict:
    """Execute selective, evidence-driven preprocessing and preserve separate derived versions."""
    quality = analyze_image_quality(img_bgr)
    mapper = CoordinateMapper()
    transforms: list[dict] = []

    current_bgr = img_bgr.copy()
    h0, w0 = current_bgr.shape[:2]

    # Selective deskew only when measurable skew exceeds threshold
    if quality["has_skew"] and abs(quality["skew_angle_deg"]) <= 15.0:
        deskewed, m33 = rotate_image_with_matrix(current_bgr, quality["skew_angle_deg"])
        mapper = mapper.compose(m33)
        png_b = encode_png(deskewed)
        transforms.append(
            TransformationRecord(
                parent_artifact=parent_artifact_ref,
                transformation_type="deskew",
                parameters={"angle_deg": quality["skew_angle_deg"]},
                input_dimensions=[w0, h0],
                output_dimensions=[deskewed.shape[1], deskewed.shape[0]],
                software_version=SOFTWARE_VERSION,
                timestamp=datetime.now(timezone.utc).isoformat(),
                output_checksum=hashlib.sha256(png_b).hexdigest(),
                coordinate_transform=mapper.to_dict(),
            ).to_dict()
        )
        current_bgr = deskewed

    orientation_corrected = current_bgr.copy()

    # Selective illumination normalization when lighting is uneven or contrast is low
    if quality["uneven_illumination"] or quality["faded_lines"]:
        enhanced_bgr = normalize_illumination(current_bgr)
        png_e = encode_png(enhanced_bgr)
        transforms.append(
            TransformationRecord(
                parent_artifact=parent_artifact_ref,
                transformation_type="illumination_normalization",
                parameters={"method": "clahe_lab", "clip_limit": 2.0},
                input_dimensions=[current_bgr.shape[1], current_bgr.shape[0]],
                output_dimensions=[enhanced_bgr.shape[1], enhanced_bgr.shape[0]],
                software_version=SOFTWARE_VERSION,
                timestamp=datetime.now(timezone.utc).isoformat(),
                output_checksum=hashlib.sha256(png_e).hexdigest(),
                coordinate_transform=mapper.to_dict(),
            ).to_dict()
        )
    else:
        enhanced_bgr = current_bgr.copy()

    gray = to_grayscale(enhanced_bgr)
    thresh = adaptive_threshold(gray)

    return {
        "quality": quality,
        "orientation_corrected_bgr": orientation_corrected,
        "enhanced_bgr": enhanced_bgr,
        "grayscale": gray,
        "thresholded": thresh,
        "coordinate_mapper": mapper,
        "transforms": transforms,
    }
