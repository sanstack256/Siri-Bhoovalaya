"""Multi-candidate Tesseract + Computer Vision complementary glyph/number recognition adapter.

Features:
- Verifies installed language packs (Kannada, Sanskrit, Tamil, Telugu, English, etc.).
- Runs computer-vision foreground diagnostics first so blank/empty cells remain unresolved (raw_text=None)
  with an explicit explanation rather than hallucinating symbols.
- Supports mode-specific recognition ('numeric', 'kannada', 'coord_pair', 'coord_and_kannada', 'mixed').
- Runs multiple complementary preprocessing recipes (Otsu, LAB-lightness adaptive for coloured/yellow
  cells, gentle denoised single-char PSM 10/7) on uncertain or low-confidence cells and merges ranked
  candidates without forcing ambiguity into a single invented answer!
- Optionally fuses results from `ConfigurableVisualModelAdapter` when configured via env vars.
- Memoizes results in Redis keyed by image SHA-256 + engine version + language + mode.
"""

import hashlib
import io
import re
from typing import Any

import cv2
import numpy as np
from PIL import Image
import pytesseract

from siri_bhoovalaya.logging_config import get_logger
from siri_bhoovalaya.services.ocr.base import OCRAdapter, OCRCandidate, OCRResult
from siri_bhoovalaya.services.ocr.visual_adapter import get_visual_model_adapter
from siri_bhoovalaya.workers.celery_app import cache_get_json, cache_set_json

logger = get_logger(__name__)

_COORD_RE = re.compile(r"^\d{1,2}\s*,\s*\d{1,2}$")
_NUM_DASH_RE = re.compile(r"^\d{1,3}(?:-\d{1,2})?$")


def _classify_token(text: str) -> tuple[str, int | None, str | None]:
    cleaned = text.strip()
    if not cleaned:
        return "unknown", None, None
    if cleaned.isdigit():
        return "numeric", int(cleaned), "ASCII_DIGITS"
    if _NUM_DASH_RE.match(cleaned):
        return "numeric", None, "COMPOUND_NUMERAL"
    if _COORD_RE.match(cleaned):
        return "coordinate_pair", None, "COORDINATE_PAIR"
    has_kan = any("\u0C80" <= ch <= "\u0CFF" for ch in cleaned)
    has_dev = any("\u0900" <= ch <= "\u097F" for ch in cleaned)
    has_tam = any("\u0B80" <= ch <= "\u0BFF" for ch in cleaned)
    has_tel = any("\u0C00" <= ch <= "\u0C7F" for ch in cleaned)
    has_dig = any(ch.isdigit() for ch in cleaned)
    if has_kan and not has_dig:
        return "kannada_script", None, "KANNADA"
    if has_dev and not has_dig:
        return "indic_script", None, "DEVANAGARI"
    if has_tam and not has_dig:
        return "indic_script", None, "TAMIL"
    if has_tel and not has_dig:
        return "indic_script", None, "TELUGU"
    return "mixed", None, ("KANNADA+ASCII" if has_kan else "LATIN_MIXED")


def _analyze_cell_cv(bgr: np.ndarray) -> dict[str, Any]:
    """Complementary CV diagnostics on a cell crop: ink density, colour-cell detection,
    connected component count, and blur check.
    """
    h, w = bgr.shape[:2]
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)
    l_ch = lab[:, :, 0]

    # Measure if cell background is strongly coloured (e.g. yellow highlight or Bandha green/blue/red cell)
    med_sat = float(np.median(hsv[:, :, 1]))
    med_val = float(np.median(hsv[:, :, 2]))
    is_coloured_bg = med_sat >= 50.0

    # Local foreground mask on LAB lightness (works cleanly on both white and coloured cells!)
    my, mx = max(1, int(h * 0.08)), max(1, int(w * 0.08))
    inner_l = l_ch[my : max(my + 1, h - my), mx : max(mx + 1, w - mx)]
    bg_p85 = float(np.percentile(inner_l, 85)) if inner_l.size > 0 else 255.0
    contrast = float(np.std(inner_l)) if inner_l.size > 0 else 0.0
    dark_mask = inner_l < max(25.0, bg_p85 - max(22.0, contrast * 1.1))
    ink_ratio = float(np.mean(dark_mask)) if dark_mask.size > 0 else 0.0

    n_cc = 0
    if dark_mask.size > 0:
        n_labels, _, stats, _ = cv2.connectedComponentsWithStats(
            dark_mask.astype(np.uint8) * 255, connectivity=8
        )
        for i in range(1, n_labels):
            if int(stats[i, cv2.CC_STAT_AREA]) >= 4:
                n_cc += 1

    lap_var = float(cv2.Laplacian(l_ch, cv2.CV_64F).var()) if l_ch.size > 0 else 0.0
    return {
        "width": w,
        "height": h,
        "ink_ratio": round(ink_ratio, 4),
        "contrast_std": round(contrast, 2),
        "component_count": n_cc,
        "is_coloured_background": is_coloured_bg,
        "median_saturation": round(med_sat, 1),
        "median_value": round(med_val, 1),
        "laplacian_variance": round(lap_var, 1),
        "is_visually_blank": bool(ink_ratio < 0.008 or contrast < 6.0 or n_cc == 0),
    }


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

    def _build_cell_recipes(
        self, bgr: np.ndarray, is_coloured_bg: bool
    ) -> list[tuple[Image.Image, str]]:
        """Build ordered complementary preprocessing recipes for a cell crop.
        Recipe 1: clean border trim + 3x cubic upscale + Otsu on LAB lightness (works well on normal & yellow cells).
        Recipe 2: gentle adaptive threshold + coloured diagonal suppression (handles Bandha red/blue diagonals & low contrast).
        """
        h, w = bgr.shape[:2]
        lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)
        l_ch = lab[:, :, 0]
        hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)

        # Tight border trim (6% instead of 10% so wide Kannada glyphs/coords near cell edges are NEVER clipped!)
        my, mx = max(0, int(h * 0.06)), max(0, int(w * 0.06))
        inner_l = l_ch[my : max(my + 2, h - my), mx : max(mx + 2, w - mx)]
        scale = 3 if min(inner_l.shape[:2]) < 55 else 2

        # Recipe 1: Upscaled Otsu on Lightness channel
        up1 = cv2.resize(inner_l, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        _, otsu1 = cv2.threshold(up1, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        pad1 = cv2.copyMakeBorder(otsu1, 14, 14, 14, 14, cv2.BORDER_CONSTANT, value=255)
        recipes: list[tuple[Image.Image, str]] = [
            (Image.fromarray(pad1), f"lab_trim6pct_resize{scale}x_otsu_pad14")
        ]

        # Recipe 2: Chromatic-stroke-suppressed adaptive threshold (critical on Bandha diagrams & coloured cells!)
        inner_hsv = hsv[my : max(my + 2, h - my), mx : max(mx + 2, w - mx)]
        l_clean = inner_l.copy()
        if is_coloured_bg or np.any((inner_hsv[:, :, 1] >= 100) & (inner_hsv[:, :, 2] >= 95)):
            # Whiten pure saturated strokes (red/blue diagonals) while preserving dark printed ink!
            coloured_stroke = (inner_hsv[:, :, 1] >= 100) & (inner_hsv[:, :, 2] >= 90)
            l_clean[coloured_stroke] = 250
        up2 = cv2.resize(l_clean, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        blur2 = cv2.GaussianBlur(up2, (3, 3), 0)
        blk = max(15, (min(blur2.shape[:2]) // 3) | 1)
        blk = min(blk, 41)
        adap2 = cv2.adaptiveThreshold(
            blur2, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, blk, 10
        )
        pad2 = cv2.copyMakeBorder(adap2, 14, 14, 14, 14, cv2.BORDER_CONSTANT, value=255)
        recipes.append((Image.fromarray(pad2), f"chroma_clean_resize{scale}x_adaptive_pad14"))
        return recipes

    def _run_tesseract_once(
        self, pil_img: Image.Image, lang: str, config: str
    ) -> tuple[str | None, float | None, list[tuple[str, float]]]:
        try:
            data = pytesseract.image_to_data(
                pil_img, lang=lang, config=config, output_type=pytesseract.Output.DICT
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("tesseract_cell_ocr_error", error=str(exc))
            return None, None, []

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
            return None, None, []
        joined = "".join(t[0] for t in tokens) if len(tokens) <= 3 and all(len(t[0]) <= 3 for t in tokens) else " ".join(t[0] for t in tokens)
        avg_score = round(sum(t[1] for t in tokens) / len(tokens), 4)
        return joined, avg_score, tokens

    def recognize_cell(
        self,
        image_bytes: bytes,
        mode: str = "numeric",
        lang: str | None = None,
    ) -> OCRResult:
        version = self._get_version()
        default_lang = (
            "eng"
            if mode in ("numeric", "coord_pair")
            else "kan"
            if mode == "kannada"
            else "kan+eng"
        )
        resolved_lang = self._resolve_lang(lang or default_lang)
        if not resolved_lang or version == "unavailable":
            return OCRResult(
                engine_name="tesseract",
                model_version=version,
                preprocessing_recipe="skipped_engine_unavailable",
                raw_text=None,
                confidence=None,
                candidates=[],
                is_uncertain=True,
                uncertainty_explanation="OCR engine or requested language pack unavailable.",
            )

        digest = hashlib.sha256(image_bytes).hexdigest()
        cache_key = f"sb:ocr:v2:{version}:{resolved_lang}:{mode}:{digest}"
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
                numerical_candidates=cached.get("numerical_candidates", []),
                script_candidates=cached.get("script_candidates", []),
                is_uncertain=bool(cached.get("is_uncertain", True)),
                uncertainty_explanation=cached.get("uncertainty_explanation"),
                cv_diagnostics=cached.get("cv_diagnostics", {}),
            )

        arr = np.frombuffer(image_bytes, dtype=np.uint8)
        bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if bgr is None:
            raise ValueError("Unable to decode cell image bytes.")

        cv_diag = _analyze_cell_cv(bgr)
        if cv_diag["is_visually_blank"]:
            result = OCRResult(
                engine_name="tesseract+cv",
                model_version=version,
                preprocessing_recipe="cv_blank_cell_guard",
                raw_text=None,
                confidence=None,
                candidates=[],
                is_uncertain=True,
                uncertainty_explanation="No foreground glyph ink detected in cell crop (visually blank or faint).",
                cv_diagnostics=cv_diag,
            )
            self._cache_result(cache_key, result)
            return result

        # Choose mode-appropriate Tesseract pass configs
        pass_configs: list[tuple[str, str]] = []
        if mode == "numeric":
            pass_configs.append((resolved_lang, "--psm 7 -c tessedit_char_whitelist=0123456789-"))
            pass_configs.append((resolved_lang, "--psm 8 -c tessedit_char_whitelist=0123456789-"))
        elif mode == "coord_pair":
            pass_configs.append((resolved_lang, "--psm 7 -c tessedit_char_whitelist=0123456789,"))
        elif mode == "kannada":
            pass_configs.append((resolved_lang, "--psm 10"))
            pass_configs.append((resolved_lang, "--psm 7"))
        elif mode == "coord_and_kannada":
            eng_lang = self._resolve_lang("eng") or resolved_lang
            kan_lang = self._resolve_lang("kan") or resolved_lang
            pass_configs.append((eng_lang, "--psm 7 -c tessedit_char_whitelist=0123456789,"))
            pass_configs.append((kan_lang, "--psm 10"))
        else:
            pass_configs.append((resolved_lang, "--psm 7"))
            pass_configs.append((resolved_lang, "--psm 10"))

        recipes = self._build_cell_recipes(bgr, bool(cv_diag["is_coloured_background"]))

        # Aggregate ranked distinct candidates across complementary recipes & passes
        cand_map: dict[str, OCRCandidate] = {}
        winning_recipe = recipes[0][1]
        best_score = -1.0

        for r_idx, (pil_img, recipe_name) in enumerate(recipes):
            for p_lang, cfg in pass_configs:
                txt, sc, _ = self._run_tesseract_once(pil_img, p_lang, cfg)
                if not txt or sc is None:
                    continue
                # In coord_and_kannada mode, ignore pure-digit garbage from Kannada pass and vice versa
                itype, nval, shint = _classify_token(txt)
                if mode == "coord_and_kannada" and "whitelist" in cfg and "," not in txt and not txt.isdigit():
                    continue
                if txt not in cand_map or sc > cand_map[txt].score:
                    cand_map[txt] = OCRCandidate(
                        text=txt,
                        score=round(sc, 4),
                        interpretation_type=itype,
                        numeric_value=nval,
                        script_hint=shint,
                        recipe=f"{recipe_name}|{cfg.split()[1]}",
                        engine="tesseract",
                    )
                if sc > best_score:
                    best_score = sc
                    winning_recipe = f"{recipe_name}|{cfg.split()[1]}"
            # Fast-path on crisp, high-confidence single-recipe cells (keeps 729-cell matrices fast!)
            if r_idx == 0 and best_score >= 0.86 and mode in ("numeric", "kannada", "coord_pair"):
                break

        # Optional complementary visual model adapter (only if explicitly configured via env vars!)
        vis = get_visual_model_adapter()
        if vis.is_configured() and (best_score < 0.72 or len(cand_map) != 1):
            vres = vis.recognize_cell(image_bytes, mode=mode)
            if vres:
                for vc in vres.candidates:
                    if vc.text not in cand_map or vc.score > cand_map[vc.text].score:
                        cand_map[vc.text] = vc

        candidates = sorted(cand_map.values(), key=lambda c: c.score, reverse=True)[:5]
        numerical_cands = list(
            dict.fromkeys(c.numeric_value for c in candidates if c.numeric_value is not None)
        )
        script_cands = list(
            dict.fromkeys(
                c.text for c in candidates if c.interpretation_type in ("kannada_script", "indic_script")
            )
        )

        # Build explicit, honest uncertainty explanation (NEVER invent a reading or claim false certainty!)
        reasons: list[str] = []
        if not candidates:
            raw_text = None
            top_conf = None
            is_uncertain = True
            reasons.append("No confident symbol match produced across multi-recipe OCR passes; cell remains unresolved.")
        else:
            top = candidates[0]
            raw_text = top.text
            top_conf = top.score
            is_uncertain = False
            if top_conf < 0.72:
                is_uncertain = True
                reasons.append(f"Low OCR confidence ({round(top_conf * 100, 1)}% < 72%); manual review required.")
            if len(candidates) >= 2 and (top.score - candidates[1].score) <= 0.18:
                is_uncertain = True
                reasons.append(
                    f"Competing candidates across recipes: '{top.text}' ({round(top.score * 100)}%) vs '{candidates[1].text}' ({round(candidates[1].score * 100)}%)."
                )
            if cv_diag["is_coloured_background"]:
                is_uncertain = True
                reasons.append("Cell sits on a coloured/highlighted background; verify glyph against original crop.")
            if cv_diag["laplacian_variance"] < 55.0:
                is_uncertain = True
                reasons.append(f"Low crop sharpness (Laplacian={cv_diag['laplacian_variance']}).")

        result = OCRResult(
            engine_name="tesseract+cv" if not vis.is_configured() else f"tesseract+cv+{vis.model_name}",
            model_version=version,
            preprocessing_recipe=winning_recipe,
            raw_text=raw_text,
            confidence=top_conf,
            candidates=candidates,
            numerical_candidates=numerical_cands,
            script_candidates=script_cands,
            is_uncertain=is_uncertain,
            uncertainty_explanation=" ".join(reasons) if reasons else None,
            cv_diagnostics=cv_diag,
        )
        self._cache_result(cache_key, result)
        return result

    def _cache_result(self, cache_key: str, result: OCRResult) -> None:
        cache_set_json(
            cache_key,
            {
                "engine_name": result.engine_name,
                "model_version": result.model_version,
                "preprocessing_recipe": result.preprocessing_recipe,
                "raw_text": result.raw_text,
                "confidence": result.confidence,
                "candidates": result.to_candidate_dicts(),
                "numerical_candidates": result.numerical_candidates,
                "script_candidates": result.script_candidates,
                "is_uncertain": result.is_uncertain,
                "uncertainty_explanation": result.uncertainty_explanation,
                "cv_diagnostics": result.cv_diagnostics,
            },
            ttl_seconds=86400 * 7,
        )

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
                is_uncertain=True,
                uncertainty_explanation="OCR engine unavailable.",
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
            candidates=[
                OCRCandidate(text=text, score=0.0, interpretation_type="region_text", recipe="rgb_psm6")
            ]
            if text
            else [],
            is_uncertain=True,
            uncertainty_explanation="Region OCR output requires human verification.",
        )


_ocr_adapter: TesseractOCRAdapter | None = None


def get_ocr_adapter() -> TesseractOCRAdapter:
    global _ocr_adapter
    if _ocr_adapter is None:
        _ocr_adapter = TesseractOCRAdapter()
    return _ocr_adapter
