"""Evidence-based archival page classification and multi-cue artifact region detection.

STRICT SCIENTIFIC INVARIANTS:
- NEVER depends on page number / PDF page index to determine page type.
- Combines measurable visual cues (yellow boundary frames, chromatic cells, diagonal strokes,
  printed grid lines, borderless glyph-alignment hulls) with sampled header/body OCR evidence.
- Explicitly surfaces `classification_evidence` and `unresolved_questions` when uncertainty exists.
- Preserves Stage 1 `classify_page_and_detect_regions` compatibility alongside the unified
  `classify_page_from_evidence` entrypoint used across Stages 1–5.
"""

from dataclasses import asdict, dataclass, field
import re
from typing import Any

import cv2
import numpy as np
from PIL import Image
import pytesseract

from siri_bhoovalaya.services.annotation_detector import detect_visual_annotations
from siri_bhoovalaya.services.matrix_detector import detect_matrix_candidate_regions

_COORD_PAIR_RE = re.compile(r"\b\d{1,2}\s*,\s*\d{1,2}\b")
_VERSE_MARKER_RE = re.compile(r"(?:\|\||॥|\|)\s*[\d೦-೯]{1,3}\s*(?:\|\||॥|\|)")
_SEQ_NUM_RE = re.compile(r"\b(\d{1,2})\b")


@dataclass
class DetectedRegion:
    region_type: str  # CAKRA_MATRIX, NUMERICAL_SYMBOL_TABLE, COLUMNAR_ARRANGEMENT, KANNADA_TEXT_BLOCK, DIAGRAM_BANDHA, ...
    bbox: dict[str, int]
    polygon: list[list[float]]
    confidence: float
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class PageClassificationResult:
    page_category: str  # Authoritative detailed page type (e.g. NUMERICAL_MATRIX_PAGE, BANDHA_DIAGRAM_PAGE, POEM_PAGE, CAKRA_MATRIX)
    stage1_category: str  # Coarse Stage-1 compatibility bucket (CAKRA_MATRIX, NUMERICAL_SYMBOL_TABLE, KANNADA_PROSE, MIXED_PAGE, UNCERTAIN_DEFERRED)
    layout_classification: str | None  # Matrix layout class when a matrix/table exists
    ocr_mode_recommendation: str  # numeric | kannada | coord_and_kannada | mixed
    confidence: float
    regions: list[DetectedRegion]
    evidence: dict[str, Any] = field(default_factory=dict)
    unresolved_questions: list[str] = field(default_factory=list)

    @property
    def category(self) -> str:
        return self.stage1_category


def _bbox_to_polygon(bbox: dict[str, int]) -> list[list[float]]:
    x, y, w, h = bbox["x"], bbox["y"], bbox["w"], bbox["h"]
    return [
        [float(x), float(y)],
        [float(x + w), float(y)],
        [float(x + w), float(y + h)],
        [float(x), float(y + h)],
    ]


def _sample_body_ocr(upright_bgr: np.ndarray, header_bars: list[dict[str, Any]] | None = None) -> tuple[str, str, int]:
    """Run lightweight OCR on a central body sample + any detected yellow header bar to distinguish
    numeric, Kannada, coordinate-pair, and verse/prose content purely from visual/textual evidence.
    Returns (body_text, header_bar_text, eng_digit_count).
    """
    h, w = upright_bgr.shape[:2]
    crop = upright_bgr[int(h * 0.14) : int(h * 0.72), int(w * 0.12) : int(w * 0.88)]
    body_text = ""
    eng_digits = 0
    if crop.size > 0:
        scale = min(1.0, 900.0 / float(max(crop.shape[:2], default=1)))
        sc = cv2.resize(
            crop,
            (max(1, int(round(crop.shape[1] * scale))), max(1, int(round(crop.shape[0] * scale)))),
            interpolation=cv2.INTER_AREA,
        )
        rgb = cv2.cvtColor(sc, cv2.COLOR_BGR2RGB)
        try:
            body_text = pytesseract.image_to_string(
                Image.fromarray(rgb), lang="kan+eng", config="--psm 6", timeout=6
            ).strip()
        except Exception:  # noqa: BLE001
            pass
        # Also sample pure ASCII digit count on central sub-crop so numerical grids aren't misread as Kannada!
        try:
            sub = sc[int(sc.shape[0] * 0.15) : int(sc.shape[0] * 0.65), int(sc.shape[1] * 0.15) : int(sc.shape[1] * 0.65)]
            if sub.size > 0:
                eng_txt = pytesseract.image_to_string(
                    Image.fromarray(cv2.cvtColor(sub, cv2.COLOR_BGR2RGB)),
                    lang="eng",
                    config="--psm 6 -c tessedit_char_whitelist=0123456789, ",
                    timeout=5,
                )
                eng_digits = sum(1 for ch in eng_txt if ch.isdigit())
        except Exception:  # noqa: BLE001
            pass

    header_bar_text = ""
    for hb in (header_bars or [])[:2]:
        b = hb["bbox"]
        x1, y1 = max(0, b["x"] - 4), max(0, b["y"] - 4)
        x2, y2 = min(w, b["x"] + b["w"] + 4), min(h, b["y"] + b["h"] + 4)
        hcrop = upright_bgr[y1:y2, x1:x2]
        if hcrop.size > 0:
            try:
                up = cv2.resize(hcrop, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)
                ht = pytesseract.image_to_string(
                    Image.fromarray(cv2.cvtColor(up, cv2.COLOR_BGR2RGB)),
                    lang="kan+eng",
                    config="--psm 7",
                    timeout=4,
                ).strip()
                if ht:
                    header_bar_text = f"{header_bar_text} {ht}".strip()
            except Exception:  # noqa: BLE001
                pass
    return body_text, header_bar_text, eng_digits


def _detect_prose_blocks(
    thresholded_inv: np.ndarray,
    exclude_bboxes: list[dict[str, int]],
) -> list[DetectedRegion]:
    """Detect non-matrix text / Kannada verse blocks cleanly outside matrix bounding boxes."""
    h, w = thresholded_inv.shape[:2]
    mask = thresholded_inv.copy()
    # Ignore outer 6% decorative page border ring
    my, mx = int(h * 0.06), int(w * 0.06)
    mask[:my, :] = 0
    mask[h - my :, :] = 0
    mask[:, :mx] = 0
    mask[:, w - mx :] = 0
    for eb in exclude_bboxes:
        mask[
            max(0, eb["y"]) : min(h, eb["y"] + eb["h"]),
            max(0, eb["x"]) : min(w, eb["x"] + eb["w"]),
        ] = 0

    dil = cv2.dilate(
        mask,
        cv2.getStructuringElement(cv2.MORPH_RECT, (max(12, w // 55), max(4, h // 160))),
        iterations=2,
    )
    contours, _ = cv2.findContours(dil, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    regions: list[DetectedRegion] = []
    for cnt in contours:
        x, y, bw, bh = cv2.boundingRect(cnt)
        if bw * bh < (w * h) * 0.015 or bw < 60 or bh < 18:
            continue
        density = float(np.mean(mask[y : y + bh, x : x + bw] > 0))
        if density < 0.01 or density > 0.65:
            continue
        bbox = {"x": int(x), "y": int(y), "w": int(bw), "h": int(bh)}
        regions.append(
            DetectedRegion(
                region_type="KANNADA_TEXT_BLOCK",
                bbox=bbox,
                polygon=_bbox_to_polygon(bbox),
                confidence=round(min(0.88, 0.52 + density * 2.0), 3),
                metadata={"ink_density": round(density, 4)},
            )
        )
    regions.sort(key=lambda r: (r.bbox["y"], r.bbox["x"]))
    return regions[:20]


def classify_page_from_evidence(
    geometrically_corrected_bgr: np.ndarray,
    color_analysis_bgr: np.ndarray,
    thresholded_inv: np.ndarray,
    *,
    annotations: dict[str, Any] | None = None,
    matrix_candidates: list[dict[str, Any]] | None = None,
    reconstructed_stats: dict[str, Any] | None = None,
    header_text: str = "",
    run_body_ocr: bool = True,
) -> PageClassificationResult:
    """Authoritative, evidence-only page classifier (ZERO dependence on page index).

    Combines visual annotation cues, hybrid matrix structure evidence, and sampled OCR evidence
    to classify the page, assign matrix layout type, recommend OCR mode, and record unresolved questions.
    """
    ann = annotations if annotations is not None else detect_visual_annotations(
        color_analysis_bgr, run_external_label_ocr=False
    )
    cands = (
        matrix_candidates
        if matrix_candidates is not None
        else detect_matrix_candidate_regions(
            geometrically_corrected_bgr, color_analysis_bgr, thresholded_inv, annotations=ann
        )
    )

    sample_text, header_bar_text, eng_digits = (
        _sample_body_ocr(geometrically_corrected_bgr, ann.get("header_bars"))
        if run_body_ocr
        else ("", "", 0)
    )
    effective_header = f"{header_text}\n{header_bar_text}".strip()
    combined = f"{effective_header}\n{sample_text}"
    kannada_chars = sum(1 for ch in combined if "\u0C80" <= ch <= "\u0CFF")
    ascii_digits = max(sum(1 for ch in combined if ch.isdigit()), eng_digits)
    coord_pairs = len(_COORD_PAIR_RE.findall(combined))
    verse_markers = len(_VERSE_MARKER_RE.findall(combined))
    distinct_1_64 = {
        int(m) for m in _SEQ_NUM_RE.findall(sample_text) if 1 <= int(m) <= 64
    }

    yellow_band_count = len(ann.get("yellow_bands", []))
    has_yellow_frame = ann.get("yellow_frame_inner_bbox") is not None
    highlighted_count = len(ann.get("highlighted_cells", []))
    yellow_strip_count = len(ann.get("yellow_strips", []))
    chromatic_count = int(ann.get("total_chromatic_regions", 0))
    diagonal_count = len(ann.get("diagonal_markings", []))
    traversal_ind_count = len(ann.get("numbered_traversal_indicators", []))
    yellow_ratio = float(ann.get("yellow_pixel_ratio", 0.0))

    printed_h = int((reconstructed_stats or {}).get("printed_h_lines_detected", 0))
    printed_v = int((reconstructed_stats or {}).get("printed_v_lines_detected", 0))
    det_rows = (reconstructed_stats or {}).get("row_stats", {}).get("band_count")
    det_cols = (reconstructed_stats or {}).get("col_stats", {}).get("band_count")
    glyph_count = int((reconstructed_stats or {}).get("glyph_count", 0))

    primary_cand = cands[0] if cands else None
    cue = primary_cand.get("detection_cue") if primary_cand else None
    layout_hint = primary_cand.get("layout_hint") if primary_cand else None

    evidence: dict[str, Any] = {
        "detection_cue": cue,
        "header_snippet": header_text[:200],
        "kannada_char_count": kannada_chars,
        "digit_count": ascii_digits,
        "coord_pair_count": coord_pairs,
        "verse_marker_count": verse_markers,
        "distinct_1_64_numbers": len(distinct_1_64),
        "yellow_band_count": yellow_band_count,
        "has_yellow_frame": has_yellow_frame,
        "highlighted_cell_count": highlighted_count,
        "yellow_strip_count": yellow_strip_count,
        "chromatic_region_count": chromatic_count,
        "diagonal_line_count": diagonal_count,
        "traversal_indicator_count": traversal_ind_count,
        "printed_h_lines": printed_h,
        "printed_v_lines": printed_v,
        "detected_rows": det_rows,
        "detected_cols": det_cols,
        "glyph_count": glyph_count,
    }

    unresolved: list[str] = []
    if highlighted_count > 0:
        unresolved.append(
            f"{highlighted_count} interior yellow highlighted cell(s) detected; semantic role remains UNRESOLVED pending review."
        )
    if chromatic_count > 0:
        unresolved.append(
            f"{chromatic_count} non-yellow coloured cell/region(s) detected; semantic role remains UNRESOLVED pending review."
        )
    if diagonal_count > 0:
        unresolved.append(
            f"{diagonal_count} diagonal stroke(s) detected; Bandha path interpretation requires human verification."
        )

    # Build artifact regions list
    regions: list[DetectedRegion] = []
    matrix_bboxes: list[dict[str, int]] = []
    for mc in cands:
        bbox = mc["bbox"]
        matrix_bboxes.append(bbox)
        quad = mc.get("quad")
        poly = quad if quad and len(quad) == 4 else _bbox_to_polygon(bbox)
        r_type = (
            "NUMERICAL_SYMBOL_TABLE"
            if mc.get("layout_hint") == "SYMBOL_REFERENCE_TABLE"
            else "COLUMNAR_ARRANGEMENT"
            if mc.get("layout_hint") == "COLUMNAR_ARRANGEMENT"
            else "CAKRA_MATRIX"
        )
        regions.append(
            DetectedRegion(
                region_type=r_type,
                bbox=bbox,
                polygon=poly,
                confidence=float(mc.get("confidence", 0.85)),
                metadata={
                    "detection_cue": mc.get("detection_cue"),
                    "is_yellow_framed": bool(mc.get("is_yellow_framed")),
                    "layout_hint": mc.get("layout_hint"),
                    "quad": quad,
                },
            )
        )

    text_regions = _detect_prose_blocks(thresholded_inv, matrix_bboxes)
    regions.extend(text_regions)

    # --- EVIDENCE-BASED CLASSIFICATION TREE (ZERO PAGE-INDEX HARDCODING!) ---

    # 1. Symbol-to-number reference table (e.g. 64 ಸಂಖ್ಯೆಗಳಲ್ಲಿ ಅಕ್ಷರಗಳು: borderless multi-column numbered table, NO yellow frame!)
    is_64_header = ("64" in combined and ("ಸಂಖ್ಯೆ" in combined or "ಅಕ್ಷರ" in combined))
    if not has_yellow_frame and (
        is_64_header
        or (
            layout_hint == "SYMBOL_REFERENCE_TABLE"
            and (len(distinct_1_64) >= 6 or ascii_digits >= 12)
        )
    ):
        return PageClassificationResult(
            page_category="SYMBOL_TABLE_PAGE",
            stage1_category="NUMERICAL_SYMBOL_TABLE",
            layout_classification="SYMBOL_REFERENCE_TABLE",
            ocr_mode_recommendation="mixed",
            confidence=0.92 if is_64_header else 0.85,
            regions=regions,
            evidence=evidence,
            unresolved_questions=unresolved,
        )

    # 2. Multi-column dense columnar character arrangement (e.g. p.66: NO yellow frame, tiny dense multi-column array!)
    if not has_yellow_frame and layout_hint == "COLUMNAR_ARRANGEMENT":
        return PageClassificationResult(
            page_category="COLUMNAR_ARRANGEMENT_PAGE",
            stage1_category="CAKRA_MATRIX",
            layout_classification="COLUMNAR_ARRANGEMENT",
            ocr_mode_recommendation="kannada",
            confidence=0.88,
            regions=regions,
            evidence=evidence,
            unresolved_questions=unresolved,
        )

    # 3. Yellow-framed Siri Bhoovalaya Matrix / Diagram pages
    if has_yellow_frame or (primary_cand is not None and cue == "yellow_boundary_frame"):
        # 3a. Coloured Bandha Diagram (coloured edge/interior cells + diagonal strokes or header 'ಬಂಧ')
        if (
            "ಬಂಧ" in effective_header
            or (chromatic_count >= 6 and (diagonal_count >= 2 or chromatic_count >= 12))
            or (diagonal_count >= 4 and chromatic_count >= 3)
        ):
            for r in regions:
                if r.region_type == "CAKRA_MATRIX":
                    r.metadata["matrix_subtype"] = "COLOURED_BANDHA_GRID"
            return PageClassificationResult(
                page_category="BANDHA_DIAGRAM_PAGE",
                stage1_category="CAKRA_MATRIX",
                layout_classification="COLOURED_BANDHA_GRID",
                ocr_mode_recommendation="kannada",
                confidence=0.93,
                regions=regions,
                evidence=evidence,
                unresolved_questions=unresolved,
            )

        # 3b. Reordered coordinate & composition mapping spread (borderless coord+letter spread with interior highlights or header cues)
        is_reordered_header = any(
            k in combined for k in ("ಕ್ರಮಪಲ್ಲಟ", "ಕ್ರಮಬದ್ಧತೆ", "ಸಂಯೋಜನೆ", "Mapping", "HEADLINE")
        )
        is_borderless_3side_coord = (
            yellow_band_count == 3
            and printed_h < 6
            and (coord_pairs >= 4 or highlighted_count >= 2)
        )
        if is_reordered_header or is_borderless_3side_coord or (
            printed_h < 6 and coord_pairs >= 6 and highlighted_count >= 2
        ):
            return PageClassificationResult(
                page_category="REORDERED_MAPPING_PAGE",
                stage1_category="CAKRA_MATRIX",
                layout_classification="REORDERED_MAPPING_GRID",
                ocr_mode_recommendation="coord_and_kannada",
                confidence=0.90 if is_reordered_header else 0.86,
                regions=regions,
                evidence=evidence,
                unresolved_questions=unresolved,
            )

        # 3c. Coordinate + Character matrix spread (bordered alternating coordinate + letter rows, or header 'ಮ್ಯಾಟ್ರಿಕ್ಸ್')
        is_coord_header = "ಮ್ಯಾಟ್ರಿಕ್ಸ್" in effective_header or "ಮ್ಯಾಟ್ರಿ" in effective_header
        if (
            is_coord_header
            or (printed_h >= 6 and coord_pairs >= 4)
            or (yellow_band_count == 3 and printed_h >= 6)
            or (yellow_band_count <= 3 and coord_pairs >= 3)
            or coord_pairs >= 8
        ):
            return PageClassificationResult(
                page_category="COORDINATE_MATRIX_PAGE",
                stage1_category="CAKRA_MATRIX",
                layout_classification="COORDINATE_LETTER_GRID",
                ocr_mode_recommendation="coord_and_kannada",
                confidence=0.91 if is_coord_header else 0.86,
                regions=regions,
                evidence=evidence,
                unresolved_questions=unresolved,
            )

        # 3d. Borderless Numerical 27x27 Cakra Matrix
        if (
            "ಸಂಖ್ಯೆ" in effective_header
            or (eng_digits >= 45 and eng_digits > kannada_chars * 1.1 and coord_pairs < 4)
            or (ascii_digits > max(kannada_chars * 1.35, 25) and coord_pairs < 4)
        ):
            return PageClassificationResult(
                page_category="NUMERICAL_MATRIX_PAGE",
                stage1_category="CAKRA_MATRIX",
                layout_classification="STANDARD_NUMERICAL_GRID",
                ocr_mode_recommendation="numeric",
                confidence=0.93,
                regions=regions,
                evidence=evidence,
                unresolved_questions=unresolved,
            )

        # 3e. Borderless Kannada Character 27x27 Cakra Matrix
        if "ಅಕ್ಷರ" in effective_header or kannada_chars >= 12 or (det_rows == 27 and det_cols in (25, 26, 27)):
            return PageClassificationResult(
                page_category="CHARACTER_MATRIX_PAGE",
                stage1_category="CAKRA_MATRIX",
                layout_classification="STANDARD_CHARACTER_GRID",
                ocr_mode_recommendation="kannada",
                confidence=0.88,
                regions=regions,
                evidence=evidence,
                unresolved_questions=unresolved,
            )

        unresolved.append("Yellow-framed matrix content type could not be unambiguously separated; human confirmation required.")
        return PageClassificationResult(
            page_category="MIXED_CONTENT_PAGE",
            stage1_category="CAKRA_MATRIX",
            layout_classification="MIXED_OR_AMBIGUOUS",
            ocr_mode_recommendation="mixed",
            confidence=0.65,
            regions=regions,
            evidence=evidence,
            unresolved_questions=unresolved,
        )

    # 4. Non-yellow printed-grid matrix (e.g. scanned tables, archival plates, unit test gridded matrices)
    if primary_cand is not None and cue == "printed_grid_lines":
        ocr_mode = (
            "numeric"
            if (ascii_digits >= kannada_chars or not run_body_ocr)
            else "kannada"
        )
        return PageClassificationResult(
            page_category="CAKRA_MATRIX",
            stage1_category="CAKRA_MATRIX",
            layout_classification="STANDARD_NUMERICAL_GRID" if ocr_mode == "numeric" else "STANDARD_CHARACTER_GRID",
            ocr_mode_recommendation=ocr_mode,
            confidence=float(primary_cand.get("confidence", 0.85)),
            regions=regions,
            evidence=evidence,
            unresolved_questions=unresolved,
        )

    # 5. Kannada Verse / Poem & Explanatory Text Pages (no matrix, no yellow frame)
    if (
        not cands
        and yellow_ratio < 0.015
        and (
            verse_markers >= 1
            or kannada_chars >= 150
            or any(kw in combined for kw in ("ಪಾಹುಡ", "ಶ್ಲೋಕ", "ಕಾವ್ಯ", "ಭೂವಲಯ"))
        )
    ):
        is_poem = bool(
            verse_markers >= 1
            or kannada_chars >= 260
            or any(kw in combined for kw in ("ಪಾಹುಡ", "ಶ್ಲೋಕ", "ಕಾವ್ಯ", "ಪ್ರಾಕೃತ", "ಸಂಸ್ಕೃತ"))
        )
        return PageClassificationResult(
            page_category="POEM_PAGE" if is_poem else "EXPLANATORY_TEXT_PAGE",
            stage1_category="KANNADA_PROSE",
            layout_classification=None,
            ocr_mode_recommendation="kannada",
            confidence=0.90 if is_poem else 0.80,
            regions=regions,
            evidence=evidence,
            unresolved_questions=unresolved,
        )

    if text_regions or kannada_chars >= 15:
        return PageClassificationResult(
            page_category="EXPLANATORY_TEXT_PAGE",
            stage1_category="KANNADA_PROSE",
            layout_classification=None,
            ocr_mode_recommendation="kannada",
            confidence=0.72,
            regions=regions,
            evidence=evidence,
            unresolved_questions=unresolved,
        )

    unresolved.append("Insufficient structural or textual evidence to classify page reliably.")
    return PageClassificationResult(
        page_category="UNCERTAIN_DEFERRED",
        stage1_category="UNCERTAIN_DEFERRED",
        layout_classification=None,
        ocr_mode_recommendation="mixed",
        confidence=0.35,
        regions=regions,
        evidence=evidence,
        unresolved_questions=unresolved,
    )


def classify_page_and_detect_regions(
    bgr_image: np.ndarray,
    thresholded_inv: np.ndarray,
    *,
    color_analysis_bgr: np.ndarray | None = None,
    annotations: dict[str, Any] | None = None,
    header_text: str = "",
    run_body_ocr: bool = False,
) -> PageClassificationResult:
    """Backward-compatible Stage 1 entrypoint delegating directly to `classify_page_from_evidence`."""
    return classify_page_from_evidence(
        geometrically_corrected_bgr=bgr_image,
        color_analysis_bgr=color_analysis_bgr if color_analysis_bgr is not None else bgr_image,
        thresholded_inv=thresholded_inv,
        annotations=annotations,
        header_text=header_text,
        run_body_ocr=run_body_ocr,
    )
