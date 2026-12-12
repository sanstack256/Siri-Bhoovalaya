"""PDF inspection, page-wise rendering via PyMuPDF, and image thumbnail generation."""

from dataclasses import dataclass
import io
import fitz  # PyMuPDF
from PIL import Image

from siri_bhoovalaya.config import get_settings


class PDFProcessingError(ValueError):
    """Raised when a PDF cannot be parsed or exceeds configured page limits."""


@dataclass(frozen=True)
class RenderedPage:
    page_number: int  # 1-based original page numbering
    width: int
    height: int
    render_dpi: int | None
    png_bytes: bytes
    thumbnail_bytes: bytes


def generate_thumbnail(image_bytes: bytes, max_dim: int = 360) -> bytes:
    with Image.open(io.BytesIO(image_bytes)) as img:
        rgb = img.convert("RGB")
        rgb.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
        out = io.BytesIO()
        rgb.save(out, format="JPEG", quality=82, optimize=True)
        return out.getvalue()


def inspect_pdf_metadata(pdf_bytes: bytes) -> dict:
    settings = get_settings()
    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    except Exception as exc:  # noqa: BLE001
        raise PDFProcessingError(f"Corrupted or invalid PDF document: {exc}") from exc

    try:
        page_count = doc.page_count
        if page_count <= 0:
            raise PDFProcessingError("PDF document contains zero pages.")
        if page_count > settings.max_pdf_pages:
            raise PDFProcessingError(
                f"PDF page count ({page_count}) exceeds limit ({settings.max_pdf_pages})."
            )
        pages_info = []
        for idx in range(page_count):
            page = doc.load_page(idx)
            rect = page.rect
            pages_info.append(
                {
                    "page_number": idx + 1,
                    "width_pt": round(float(rect.width), 2),
                    "height_pt": round(float(rect.height), 2),
                }
            )
        return {"page_count": page_count, "pages": pages_info}
    finally:
        doc.close()


def render_pdf_pages(pdf_bytes: bytes, dpi: int | None = None) -> list[RenderedPage]:
    """Render every page of a PDF at the requested DPI (default 300 DPI)."""
    settings = get_settings()
    target_dpi = dpi or settings.default_render_dpi
    target_dpi = max(72, min(target_dpi, settings.max_render_dpi))
    zoom = target_dpi / 72.0
    matrix = fitz.Matrix(zoom, zoom)

    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    except Exception as exc:  # noqa: BLE001
        raise PDFProcessingError(f"Corrupted or invalid PDF document: {exc}") from exc

    rendered: list[RenderedPage] = []
    try:
        if doc.page_count <= 0:
            raise PDFProcessingError("PDF document contains zero pages.")
        if doc.page_count > settings.max_pdf_pages:
            raise PDFProcessingError(
                f"PDF page count ({doc.page_count}) exceeds limit ({settings.max_pdf_pages})."
            )
        for idx in range(doc.page_count):
            page = doc.load_page(idx)
            pix = page.get_pixmap(matrix=matrix, alpha=False)
            png_bytes = pix.tobytes("png")
            thumb = generate_thumbnail(png_bytes)
            rendered.append(
                RenderedPage(
                    page_number=idx + 1,
                    width=pix.width,
                    height=pix.height,
                    render_dpi=target_dpi,
                    png_bytes=png_bytes,
                    thumbnail_bytes=thumb,
                )
            )
    finally:
        doc.close()

    return rendered


def render_image_as_pages(image_bytes: bytes) -> list[RenderedPage]:
    """Convert single or multi-frame image (JPEG/PNG/TIFF) into normalized page PNGs."""
    rendered: list[RenderedPage] = []
    with Image.open(io.BytesIO(image_bytes)) as img:
        n_frames = getattr(img, "n_frames", 1)
        for frame_idx in range(n_frames):
            if n_frames > 1:
                img.seek(frame_idx)
            rgb = img.convert("RGB")
            buf = io.BytesIO()
            rgb.save(buf, format="PNG")
            png_bytes = buf.getvalue()
            thumb = generate_thumbnail(png_bytes)
            rendered.append(
                RenderedPage(
                    page_number=frame_idx + 1,
                    width=rgb.width,
                    height=rgb.height,
                    render_dpi=None,
                    png_bytes=png_bytes,
                    thumbnail_bytes=thumb,
                )
            )
    return rendered
