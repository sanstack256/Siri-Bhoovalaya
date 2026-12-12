"""Synthetic test fixture generators (strictly separated from production data)."""

import io
import cv2
import fitz
import numpy as np
from PIL import Image, ImageDraw


def generate_grid_image_png(
    rows: int = 5,
    cols: int = 5,
    cell_px: int = 64,
    margin: int = 80,
    draw_numbers: bool = True,
    rotate_deg: float = 0.0,
    perspective_shift: float = 0.0,
    uneven_lighting: bool = False,
    faded: bool = False,
    missing_internal_row: int | None = None,
) -> bytes:
    """Create a synthetic grid test fixture image (for automated testing only)."""
    grid_w = cols * cell_px
    grid_h = rows * cell_px
    w = grid_w + 2 * margin
    h = grid_h + 2 * margin

    img = np.full((h, w, 3), 255, dtype=np.uint8)
    line_color = (160, 160, 160) if faded else (25, 25, 25)
    thickness = 2

    for r in range(rows + 1):
        if missing_internal_row is not None and r == missing_internal_row:
            continue
        y = margin + r * cell_px
        cv2.line(img, (margin, y), (margin + grid_w, y), line_color, thickness)

    for c in range(cols + 1):
        x = margin + c * cell_px
        cv2.line(img, (x, margin), (x, margin + grid_h), line_color, thickness)

    if draw_numbers:
        for r in range(rows):
            for c in range(cols):
                val = str(((r * cols + c) % 64) + 1)
                x = margin + c * cell_px + cell_px // 4
                y = margin + r * cell_px + int(cell_px * 0.65)
                cv2.putText(
                    img,
                    val,
                    (x, y),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    max(0.45, cell_px / 95.0),
                    (20, 20, 20) if not faded else (140, 140, 140),
                    2,
                    cv2.LINE_AA,
                )

    if uneven_lighting:
        grad = np.linspace(0.55, 1.0, w, dtype=np.float32)[None, :, None]
        img = np.clip(img.astype(np.float32) * grad, 0, 255).astype(np.uint8)

    if rotate_deg != 0.0:
        cx, cy = w / 2.0, h / 2.0
        m = cv2.getRotationMatrix2D((cx, cy), rotate_deg, 1.0)
        img = cv2.warpAffine(
            img, m, (w, h), borderMode=cv2.BORDER_CONSTANT, borderValue=(255, 255, 255)
        )

    if perspective_shift > 0.0:
        shift = int(w * perspective_shift)
        src = np.array([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]], dtype=np.float32)
        dst = np.array(
            [[shift, shift], [w - 1 - shift, 0], [w - 1, h - 1 - shift], [0, h - 1]],
            dtype=np.float32,
        )
        hmat = cv2.getPerspectiveTransform(src, dst)
        img = cv2.warpPerspective(
            img, hmat, (w, h), borderMode=cv2.BORDER_CONSTANT, borderValue=(255, 255, 255)
        )

    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


def generate_prose_page_png() -> bytes:
    """Create a synthetic non-matrix prose page fixture."""
    img = Image.new("RGB", (800, 1000), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    for line_idx in range(18):
        y = 140 + line_idx * 38
        draw.rectangle([100, y, 700, y + 12], fill=(40, 40, 40))
    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()


def wrap_pngs_into_pdf(png_list: list[bytes]) -> bytes:
    """Embed one or more PNG images into a valid multi-page PDF for testing."""
    doc = fitz.open()
    for png_bytes in png_list:
        with Image.open(io.BytesIO(png_bytes)) as im:
            w, h = im.size
        page = doc.new_page(width=w, height=h)
        page.insert_image(fitz.Rect(0, 0, w, h), stream=png_bytes)
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes
