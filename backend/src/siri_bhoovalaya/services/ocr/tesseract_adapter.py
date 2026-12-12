"""Baseline Tesseract OCR adapter with installed-language verification and Redis memoization."""

import hashlib
import io
import cv2
import numpy as np
from PIL import Image
import pytesseract

from siri_bhoovalaya.logging_config import get_logger
from siri_bhoovalaya.services.ocr.base import OCRAdapter, OCRCandidate, OCRResult
from siri_bhoovalaya.workers.celery_app import cache_get_json, cache_set_json

logger = get_logger(__name__)


class TesseractOCRAdapter(OCRAdapter):
    def __init__(self) -> None:
        self._installed_langs: list[str] | None = None
        self._version: str | None = None

    def _get_version(self) -> str:
        if self._version is None:
            try:
                self._version = str(pytesseract.get_tesseract_version())
            except Exception:  # noqa: BLE001
                self._version = "unavailable"
        return self._version

    def available_languages(self) -> list[str]:
        if self._installed_langs is None:
            try:
                self._installed_langs = sorted(pytesseract.get_languages(config=""))
            except Exception as exc:  # noqa: BLE001
                logger.warning("tesseract_list_languages_failed", error=str(exc))
                self._installed_langs = []
        return list(self._installed_langs)

    def _resolve_lang(self, requested: str | None) -> str | None:
        installed = set(self.available_languages())
        if not installed:
            return None
        if requested:
            parts = [p.strip() for p in requested.split("+") if p.strip()]
            valid = [p for p in parts if p in installed]
            if valid:
                return "+".join(valid)
            logger.warning(
                "ocr_requested_language_unavailable",
                requested=requested,
                installed=sorted(installed),
            )
        if "eng" in installed:
            return "eng"
        return sorted(installed)[0]

    def _prepare_cell_for_ocr(self, image_bytes: bytes) -> tuple[Image.Image, str]:
        arr = np.frombuffer(image_bytes, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None:
            raise ValueError("Unable to decode cell image bytes.")
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        # Trim outer 10% border to reduce grid line interference without erasing interior glyph
        h, w = gray.shape[:2]
        my, mx = max(1, int(h * 0.10)), max(1, int(w * 0.10))
        inner = gray[my : max(my + 1, h - my), mx : max(mx + 1, w - mx)]
        # Upscale small crops for Tesseract readability (note: does not create missing source info)
        scale = 3 if min(inner.shape[:2]) < 45 else 2
        resized = cv2.resize(inner, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        _, otsu = cv2.threshold(resized, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        # Add clean white border
        bordered = cv2.copyMakeBorder(otsu, 12, 12, 12, 12, cv2.BORDER_CONSTANT, value=255)
        recipe = f"trim10pct_resize{scale}x_otsu_pad12"
        return Image.fromarray(bordered), recipe

    def recognize_cell(
        self,
        image_bytes: bytes,
        mode: str = "numeric",
        lang: str | None = None,
    ) -> OCRResult:
        resolved_lang = self._resolve_lang(lang or ("eng" if mode == "numeric" else "kan+eng"))
        version = self._get_version()
        if not resolved_lang or version == "unavailable":
            return OCRResult(
                engine_name="tesseract",
                model_version=version,
                preprocessing_recipe="skipped_engine_unavailable",
                raw_text=None,
                confidence=None,
                candidates=[],
            )

        digest = hashlib.sha256(image_bytes).hexdigest()
        cache_key = f"sb:ocr:v1:{version}:{resolved_lang}:{mode}:{digest}"
        cached = cache_get_json(cache_key)
        if isinstance(cached, dict):
            return OCRResult(
                engine_name=cached["engine_name"],
                model_version=cached["model_version"],
                preprocessing_recipe=cached["preprocessing_recipe"],
                raw_text=cached["raw_text"],
                confidence=cached["confidence"],
                candidates=[OCRCandidate(**c) for c in cached.get("candidates", [])],
                memoized=True,
            )

        pil_img, recipe = self._prepare_cell_for_ocr(image_bytes)
        config = "--psm 7"
        if mode == "numeric":
            config = "--psm 7 -c tessedit_char_whitelist=0123456789"

        try:
            data = pytesseract.image_to_data(
                pil_img, lang=resolved_lang, config=config, output_type=pytesseract.Output.DICT
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("tesseract_cell_ocr_error", error=str(exc))
            return OCRResult(
                engine_name="tesseract",
                model_version=version,
                preprocessing_recipe=recipe,
                raw_text=None,
                confidence=None,
                candidates=[],
            )

        tokens: list[tuple[str, float]] = []
        for txt, conf in zip(data.get("text", []), data.get("conf", [])):
            cleaned = (txt or "").strip()
            if not cleaned:
                continue
            try:
                score = max(0.0, min(1.0, float(conf) / 100.0))
            except (TypeError, ValueError):
                score = 0.0
            tokens.append((cleaned, score))

        if not tokens:
            # Unknown cells must remain unknown
            result = OCRResult(
                engine_name="tesseract",
                model_version=version,
                preprocessing_recipe=recipe,
                raw_text=None,
                confidence=None,
                candidates=[],
            )
        else:
            joined = " ".join(t[0] for t in tokens)
            avg_score = round(sum(t[1] for t in tokens) / len(tokens), 4)
            candidates = [OCRCandidate(text=joined, score=avg_score)]
            # Also retain distinct individual token candidates if multi-token
            if len(tokens) > 1:
                for tok, sc in tokens[:3]:
                    if tok != joined:
                        candidates.append(OCRCandidate(text=tok, score=round(sc, 4)))
            result = OCRResult(
                engine_name="tesseract",
                model_version=version,
                preprocessing_recipe=recipe,
                raw_text=joined,
                confidence=avg_score,
                candidates=candidates,
            )

        cache_set_json(
            cache_key,
            {
                "engine_name": result.engine_name,
                "model_version": result.model_version,
                "preprocessing_recipe": result.preprocessing_recipe,
                "raw_text": result.raw_text,
                "confidence": result.confidence,
                "candidates": result.to_candidate_dicts(),
            },
            ttl_seconds=86400 * 7,
        )
        return result

    def recognize_region(
        self,
        image_bytes: bytes,
        lang: str | None = None,
    ) -> OCRResult:
        resolved_lang = self._resolve_lang(lang or "kan+eng")
        version = self._get_version()
        if not resolved_lang or version == "unavailable":
            return OCRResult(
                engine_name="tesseract",
                model_version=version,
                preprocessing_recipe="skipped_engine_unavailable",
                raw_text=None,
                confidence=None,
                candidates=[],
            )

        with Image.open(io.BytesIO(image_bytes)) as img:
            rgb = img.convert("RGB")
            text = pytesseract.image_to_string(rgb, lang=resolved_lang, config="--psm 6").strip()
        return OCRResult(
            engine_name="tesseract",
            model_version=version,
            preprocessing_recipe="rgb_psm6",
            raw_text=text or None,
            confidence=None,
            candidates=[OCRCandidate(text=text, score=0.0)] if text else [],
        )


_ocr_adapter: TesseractOCRAdapter | None = None


def get_ocr_adapter() -> TesseractOCRAdapter:
    global _ocr_adapter
    if _ocr_adapter is None:
        _ocr_adapter = TesseractOCRAdapter()
    return _ocr_adapter
