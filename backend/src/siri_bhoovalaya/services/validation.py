"""File signature validation, safe filename sanitization, and SHA-256 hashing."""

from dataclasses import dataclass
import hashlib
import io
import os
import re
from PIL import Image

from siri_bhoovalaya.config import get_settings

# Guard against decompression bombs (100 megapixels max)
Image.MAX_IMAGE_PIXELS = 100_000_000

SUPPORTED_SIGNATURES: list[tuple[bytes, str, str]] = [
    (b"%PDF-", "application/pdf", ".pdf"),
    (b"\x89PNG\r\n\x1a\n", "image/png", ".png"),
    (b"\xff\xd8\xff", "image/jpeg", ".jpg"),
    (b"II*\x00", "image/tiff", ".tif"),
    (b"MM\x00*", "image/tiff", ".tif"),
]

_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


class FileValidationError(ValueError):
    """Raised when an uploaded file fails signature, size, or integrity validation."""


@dataclass(frozen=True)
class ValidatedFile:
    safe_filename: str
    detected_mime: str
    canonical_extension: str
    sha256: str
    size_bytes: int


def sanitize_filename(filename: str | None) -> str:
    if not filename:
        return "unnamed_artifact"
    base = os.path.basename(filename.replace("\\", "/")).strip()
    cleaned = _SAFE_FILENAME_RE.sub("_", base).strip("._")
    if not cleaned:
        cleaned = "unnamed_artifact"
    return cleaned[:200]


def detect_mime_from_signature(data: bytes) -> tuple[str, str]:
    """Identify true file format from magic bytes, ignoring filename and declared MIME."""
    if not data or len(data) < 4:
        raise FileValidationError("File is empty or too short to contain a valid signature.")
    header = data[:16]
    for magic, mime, ext in SUPPORTED_SIGNATURES:
        if header.startswith(magic):
            return mime, ext
    raise FileValidationError(
        "Unsupported or unrecognized file signature. Allowed formats: PDF, JPG, JPEG, PNG, TIFF, TIF."
    )


def compute_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def validate_upload_bytes(data: bytes, original_filename: str | None) -> ValidatedFile:
    settings = get_settings()
    size_bytes = len(data)
    if size_bytes == 0:
        raise FileValidationError("Uploaded file is empty.")
    if size_bytes > settings.max_upload_size_bytes:
        raise FileValidationError(
            f"File size ({size_bytes} bytes) exceeds configured limit ({settings.max_upload_size_bytes} bytes)."
        )

    detected_mime, canonical_ext = detect_mime_from_signature(data)

    # Verify image files are actually decodable and not corrupted/truncated
    if detected_mime.startswith("image/"):
        try:
            with Image.open(io.BytesIO(data)) as img:
                img.verify()
        except Exception as exc:  # noqa: BLE001
            raise FileValidationError(f"Corrupted or unreadable image file: {exc}") from exc

    safe_name = sanitize_filename(original_filename)
    digest = compute_sha256(data)
    return ValidatedFile(
        safe_filename=safe_name,
        detected_mime=detected_mime,
        canonical_extension=canonical_ext,
        sha256=digest,
        size_bytes=size_bytes,
    )
