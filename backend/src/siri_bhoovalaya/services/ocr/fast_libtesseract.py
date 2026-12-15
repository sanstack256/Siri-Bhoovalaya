"""Fast, thread-safe libtesseract C-API cell recognition engine with automatic pytesseract fallback.

Eliminates per-cell subprocess startup overhead (~40ms/cell -> ~1ms/cell) while preserving
exact Tesseract 5.x single-cell recognition, LAB-lightness binarization, chromatic diagonal
stroke suppression (for coloured Bandha diagrams), blank-cell CV guarding, and multi-PSM fallback.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import threading
from typing import Any

import cv2
import numpy as np
from PIL import Image
import pytesseract

from siri_bhoovalaya.logging_config import get_logger
from siri_bhoovalaya.services.ocr.tesseract_adapter import _analyze_cell_cv

logger = get_logger(__name__)

_PSM_SINGLE_LINE = 7
_PSM_SINGLE_WORD = 8
_PSM_SINGLE_CHAR = 10
_PSM_SINGLE_BLOCK = 6


class _LibTesseractBindings:
    """Lazy ctypes bindings for libtesseract.so.5 / libtesseract.dylib."""

    def __init__(self) -> None:
        self.lib: ctypes.CDLL | None = None
        self.available = False
        lib_name = ctypes.util.find_library("tesseract") or "libtesseract.so.5"
        try:
            lib = ctypes.CDLL(lib_name)
            lib.TessBaseAPICreate.restype = ctypes.c_void_p
            lib.TessBaseAPIInit3.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p]
            lib.TessBaseAPIInit3.restype = ctypes.c_int
            lib.TessBaseAPISetVariable.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p]
            lib.TessBaseAPISetVariable.restype = ctypes.c_int
            lib.TessBaseAPISetPageSegMode.argtypes = [ctypes.c_void_p, ctypes.c_int]
            lib.TessBaseAPISetImage.argtypes = [
                ctypes.c_void_p,
                ctypes.c_void_p,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
            ]
            lib.TessBaseAPISetSourceResolution.argtypes = [ctypes.c_void_p, ctypes.c_int]
            lib.TessBaseAPIGetUTF8Text.argtypes = [ctypes.c_void_p]
            lib.TessBaseAPIGetUTF8Text.restype = ctypes.c_void_p
            lib.TessBaseAPIMeanTextConf.argtypes = [ctypes.c_void_p]
            lib.TessBaseAPIMeanTextConf.restype = ctypes.c_int
            lib.TessDeleteText.argtypes = [ctypes.c_void_p]
            lib.TessBaseAPIDelete.argtypes = [ctypes.c_void_p]
            self.lib = lib
            self.available = True
        except Exception as exc:  # noqa: BLE001
            logger.warning("fast_libtesseract_unavailable_fallback_pytesseract", error=str(exc))
            self.lib = None
            self.available = False


_BINDINGS: _LibTesseractBindings | None = None
_BINDINGS_LOCK = threading.Lock()


def _get_bindings() -> _LibTesseractBindings:
    global _BINDINGS
    if _BINDINGS is None:
        with _BINDINGS_LOCK:
            if _BINDINGS is None:
                _BINDINGS = _LibTesseractBindings()
    return _BINDINGS


class ThreadLocalTesseractSession:
    """Thread-local pool of initialized TessBaseAPI handles keyed by (lang, whitelist)."""

    def __init__(self) -> None:
        self._tls = threading.local()

    def _get_handle(self, lang: str, whitelist: str | None) -> ctypes.c_void_p | None:
        b = _get_bindings()
        if not b.available or b.lib is None:
            return None
        handles: dict[tuple[str, str | None], ctypes.c_void_p] = getattr(self._tls, "handles", None)
        if handles is None:
            handles = {}
            self._tls.handles = handles
        key = (lang, whitelist)
        if key not in handles:
            api = b.lib.TessBaseAPICreate()
            rc = b.lib.TessBaseAPIInit3(api, None, lang.encode("utf-8"))
            if rc != 0:
                b.lib.TessBaseAPIDelete(api)
                return None
            # Silence verbose Tesseract stdout/stderr diagnostics during batch recognition
            b.lib.TessBaseAPISetVariable(api, b"debug_file", b"/dev/null")
            if whitelist is not None:
                b.lib.TessBaseAPISetVariable(api, b"tessedit_char_whitelist", whitelist.encode("utf-8"))
            handles[key] = api
        return handles[key]

    def _preprocess_cell_variants(self, bgr: np.ndarray, is_coloured_bg: bool) -> list[tuple[np.ndarray, str]]:
        """Build 1 or 2 crisp binarized grayscale cell images (preserving dark ink over coloured strokes)."""
        h, w = bgr.shape[:2]
        my, mx = max(0, int(h * 0.06)), max(0, int(w * 0.06))
        inner = bgr[my : max(my + 2, h - my), mx : max(mx + 2, w - mx)]
        if inner.size == 0:
            return []
        lab = cv2.cvtColor(inner, cv2.COLOR_BGR2LAB)
        l_ch = lab[:, :, 0]
        scale = 3 if min(l_ch.shape[:2]) < 55 else 2

        up1 = cv2.resize(l_ch, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        _, otsu1 = cv2.threshold(up1, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        pad1 = np.ascontiguousarray(cv2.copyMakeBorder(otsu1, 14, 14, 14, 14, cv2.BORDER_CONSTANT, value=255))
        variants: list[tuple[np.ndarray, str]] = [(pad1, f"lab_otsu_{scale}x")]

        if is_coloured_bg:
            hsv = cv2.cvtColor(inner, cv2.COLOR_BGR2HSV)
            l_clean = l_ch.copy()
            coloured_stroke = (hsv[:, :, 1] >= 95) & (hsv[:, :, 2] >= 85)
            l_clean[coloured_stroke] = 250
            up2 = cv2.resize(l_clean, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
            _, otsu2 = cv2.threshold(up2, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
            pad2 = np.ascontiguousarray(cv2.copyMakeBorder(otsu2, 14, 14, 14, 14, cv2.BORDER_CONSTANT, value=255))
            variants.append((pad2, f"lab_chroma_suppressed_{scale}x"))
        return variants

    def _run_capi(self, api: ctypes.c_void_p, gray_img: np.ndarray, psm: int) -> tuple[str, float]:
        b = _get_bindings()
        assert b.lib is not None
        b.lib.TessBaseAPISetPageSegMode(api, psm)
        b.lib.TessBaseAPISetImage(
            api,
            gray_img.ctypes.data,
            gray_img.shape[1],
            gray_img.shape[0],
            1,
            gray_img.strides[0],
        )
        b.lib.TessBaseAPISetSourceResolution(api, 300)
        ptr = b.lib.TessBaseAPIGetUTF8Text(api)
        txt = ctypes.string_at(ptr).decode("utf-8", errors="ignore").strip() if ptr else ""
        if ptr:
            b.lib.TessDeleteText(ptr)
        raw_conf = int(b.lib.TessBaseAPIMeanTextConf(api))
        conf = max(0.0, min(1.0, raw_conf / 100.0)) if raw_conf >= 0 else 0.0
        return txt, conf

    def recognize_cell_bgr(self, bgr: np.ndarray, mode: str = "numeric") -> dict[str, Any]:
        """Recognize one cell BGR image, returning raw_text, confidence, candidates, and CV diagnostics."""
        if bgr is None or bgr.size == 0:
            return {
                "raw_text": None,
                "confidence": 0.0,
                "candidates": [],
                "cv": {"is_visually_blank": True},
                "engine": "libtesseract-capi",
            }
        cv_diag = _analyze_cell_cv(bgr)
        if cv_diag.get("is_visually_blank"):
            return {
                "raw_text": None,
                "confidence": 0.0,
                "candidates": [],
                "cv": cv_diag,
                "engine": "libtesseract-capi",
            }

        m = (mode or "mixed").lower()
        if m == "numeric":
            lang, whitelist, psms = "eng", "0123456789-", (_PSM_SINGLE_LINE, _PSM_SINGLE_WORD)
        elif m == "kannada":
            lang, whitelist, psms = "kan", None, (_PSM_SINGLE_WORD, _PSM_SINGLE_LINE)
        elif m == "coord_and_kannada":
            lang, whitelist, psms = "kan+eng", None, (_PSM_SINGLE_BLOCK, _PSM_SINGLE_LINE)
        else:
            lang, whitelist, psms = "kan+eng", None, (_PSM_SINGLE_LINE, _PSM_SINGLE_WORD)

        variants = self._preprocess_cell_variants(bgr, bool(cv_diag.get("is_coloured_background")))
        api = self._get_handle(lang, whitelist)

        candidates: list[dict[str, Any]] = []
        seen_texts: set[str] = set()

        for v_img, recipe_name in variants:
            for psm in psms:
                if api is not None:
                    txt, conf = self._run_capi(api, v_img, psm)
                else:
                    cfg = f"--psm {psm}" + (f" -c tessedit_char_whitelist={whitelist}" if whitelist else "")
                    try:
                        txt = pytesseract.image_to_string(Image.fromarray(v_img), lang=lang, config=cfg, timeout=4).strip()
                        conf = 0.65 if txt else 0.0
                    except Exception:  # noqa: BLE001
                        txt, conf = "", 0.0
                # Collapse stray internal newlines
                txt = " ".join(txt.split()).strip()
                if not txt:
                    continue
                if txt not in seen_texts:
                    seen_texts.add(txt)
                    candidates.append(
                        {
                            "text": txt,
                            "confidence": round(conf, 4),
                            "recipe": recipe_name,
                            "psm": psm,
                            "lang": lang,
                        }
                    )
                if conf >= 0.72:
                    break
            if candidates and candidates[0]["confidence"] >= 0.72:
                break

        candidates.sort(key=lambda c: c["confidence"], reverse=True)
        best = candidates[0] if candidates else None
        return {
            "raw_text": best["text"] if best else None,
            "confidence": best["confidence"] if best else 0.0,
            "candidates": candidates[:4],
            "cv": cv_diag,
            "engine": "libtesseract-capi-5" if api is not None else "pytesseract-fallback",
        }


_SESSION_SINGLETON = ThreadLocalTesseractSession()


def get_fast_ocr_session() -> ThreadLocalTesseractSession:
    return _SESSION_SINGLETON
