"""Real-source rectification & accuracy regression tests for curved yellow-frame dewarping,
global printed grid-line removal, cardinal orientation repair, and 3-pass smooth-grayscale OCR.

Runs directly against the supplied 69-page Siri Bhoovalaya PDF (`data/reference/WhatsApp Image 2026-12-13 at 19.49.pdf`)
and compares real OCR output on PDF p.2 against the source-verified 729-cell ground truth (`chakra_1_numerical_p39.json`).
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import os

import cv2
import fitz
import numpy as np
import pytest

from siri_bhoovalaya.decoder.specifications.traversal_registry import get_chakra_1_numerical_p39
from siri_bhoovalaya.services.annotation_detector import detect_visual_annotations
from siri_bhoovalaya.services.image_pipeline import run_preprocessing_pipeline
from siri_bhoovalaya.services.matrix_detector import (
    detect_matrix_candidate_regions,
    reconstruct_matrix_from_region,
)
from siri_bhoovalaya.services.ocr.fast_libtesseract import get_fast_ocr_session
from siri_bhoovalaya.services.yellow_frame_dewarper import (
    classify_4sided_dewarped_chakra,
    deskew_partial_yellow_table,
    dewarp_4sided_yellow_chakra,
)


def _find_supplied_pdf() -> str:
    for path in (
        "/app/data/reference/WhatsApp Image 2026-12-13 at 19.49.pdf",
        os.path.abspath("data/reference/WhatsApp Image 2026-12-13 at 19.49.pdf"),
        os.path.abspath("../data/reference/WhatsApp Image 2026-12-13 at 19.49.pdf"),
    ):
        if os.path.exists(path):
            return path
    pytest.skip("Supplied 69-page reference PDF is not mounted in this environment.")


def _render_pdf_page(doc: fitz.Document, page_idx_1based: int, dpi: int = 220) -> np.ndarray:
    page = doc[page_idx_1based - 1]
    zoom = dpi / 72.0
    pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
    rgb = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)


def test_curved_dewarper_and_3pass_ocr_matches_chakra1_ground_truth() -> None:
    """Verify curved yellow-frame dewarping + global line removal + 3-pass OCR achieves >= 95% exact
    cell-for-cell agreement with verified 729-cell Chakra 1 ground truth on real PDF p.2.
    """
    pdf_path = _find_supplied_pdf()
    doc = fitz.open(pdf_path)
    orig = _render_pdf_page(doc, 2, dpi=220)
    prep = run_preprocessing_pipeline(orig, parent_uri="test://p02")
    dew = dewarp_4sided_yellow_chakra(prep["geometrically_corrected_bgr"])
    assert dew is not None
    assert dew.rows == 27 and dew.columns == 27

    ocr = get_fast_ocr_session()
    ann = detect_visual_annotations(dew.oriented_bgr, run_external_label_ocr=False)
    page_cat, _, ocr_mode, conf, _ = classify_4sided_dewarped_chakra(
        dew,
        chromatic_count=int(ann.get("total_chromatic_regions", 0)),
        diagonal_count=len(ann.get("diagonal_markings", []) or []),
        ocr_session=ocr,
    )
    assert page_cat == "NUMERICAL_MATRIX_PAGE"
    assert ocr_mode == "numeric"
    assert conf >= 0.9

    gt = get_chakra_1_numerical_p39()
    gt_grid = gt["grid"]  # 27 x 27 list of verified strings

    dh, dw = dew.clean_gray.shape[:2]
    tasks = []
    coords = []
    for r in range(27):
        y0, y1 = dew.row_separators[r], dew.row_separators[r + 1]
        for c in range(27):
            x0, x1 = dew.col_separators[c], dew.col_separators[c + 1]
            crop = dew.clean_gray[y0:y1, x0:x1]
            exp = dew.clean_gray[max(0, y0 - 7) : min(dh, y1 + 7), max(0, x0 - 7) : min(dw, x1 + 7)]
            tasks.append((crop, exp))
            coords.append((r, c))

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(
            pool.map(lambda p: ocr.recognize_clean_cell_gray(p[0], mode="numeric", expanded_clean_gray=p[1]), tasks)
        )

    populated = 0
    exact_matches = 0
    ood = 0
    for (r, c), res in zip(coords, results, strict=True):
        val = res.get("raw_text")
        if val:
            populated += 1
            if val.isdigit() and not (1 <= int(val) <= 64):
                ood += 1
        expected_val = str(gt_grid[r][c]).strip()
        if val == expected_val:
            exact_matches += 1

    assert populated >= 720, f"Expected >= 720 populated cells on p02, got {populated}/729"
    assert exact_matches >= 695, f"Expected >= 695/729 (>=95.3%) exact GT matches on p02, got {exact_matches}/729"
    assert ood <= 3, f"Expected <= 3 out-of-domain readings on p02, got {ood}"


def test_hard_non_reference_pages_rectified_dimensions_and_classification() -> None:
    """Verify previously broken pages (p09 grid-lined, p17 misclassified, p38 collapsed 4x22,
    p49 rotated 90° portrait, p52 curved, p57 tilted & skipped) now reconstruct cleanly.
    """
    pdf_path = _find_supplied_pdf()
    doc = fitz.open(pdf_path)
    ocr = get_fast_ocr_session()

    expected_4sided = [
        (9, "NUMERICAL_MATRIX_PAGE", "numeric"),
        (17, "NUMERICAL_MATRIX_PAGE", "numeric"),
        (38, "NUMERICAL_MATRIX_PAGE", "numeric"),
        (49, "BANDHA_DIAGRAM_PAGE", "kannada"),
        (52, "NUMERICAL_MATRIX_PAGE", "numeric"),
    ]
    for page_idx, exp_cat, exp_mode in expected_4sided:
        orig = _render_pdf_page(doc, page_idx, dpi=200)
        prep = run_preprocessing_pipeline(orig, parent_uri=f"test://p{page_idx:02d}")
        dew = dewarp_4sided_yellow_chakra(prep["geometrically_corrected_bgr"])
        assert dew is not None, f"p{page_idx:02d} failed 4-sided yellow-frame dewarping"
        assert dew.rows == 27 and dew.columns == 27, (
            f"p{page_idx:02d} got {dew.rows}x{dew.columns} instead of 27x27"
        )
        ann = detect_visual_annotations(dew.oriented_bgr, run_external_label_ocr=False)
        cat, _, mode, _, ev = classify_4sided_dewarped_chakra(
            dew,
            chromatic_count=int(ann.get("total_chromatic_regions", 0)),
            diagonal_count=len(ann.get("diagonal_markings", []) or []),
            ocr_session=ocr,
        )
        assert cat == exp_cat, f"p{page_idx:02d} classified as {cat}, expected {exp_cat}; ev={ev}"
        assert mode == exp_mode

    # p57: tilted & portrait 3-sided Reordered Mapping table previously missed completely
    orig57 = _render_pdf_page(doc, 57, dpi=180)
    prep57 = run_preprocessing_pipeline(orig57, parent_uri="test://p57")
    deskew57, _, _, _ = deskew_partial_yellow_table(prep57["geometrically_corrected_bgr"])
    assert deskew57.shape[1] > deskew57.shape[0], "Expected p57 oriented upright landscape"
    gray57 = cv2.cvtColor(deskew57, cv2.COLOR_BGR2GRAY)
    th57 = cv2.adaptiveThreshold(gray57, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 25, 9)
    ann57 = detect_visual_annotations(deskew57, run_external_label_ocr=False)
    cands57 = detect_matrix_candidate_regions(deskew57, deskew57, th57, annotations=ann57)
    assert len(cands57) >= 1, "p57 still failed matrix region detection after deskew!"
    recon57 = reconstruct_matrix_from_region(
        orig57,
        deskew57,
        th57,
        cands57[0]["bbox"],
        prep57["coordinate_mapper"],
        region_quad=cands57[0].get("quad"),
        color_analysis_bgr=deskew57,
        is_yellow_framed=bool(cands57[0].get("is_yellow_framed")),
        extract_crops=False,
    )
    assert recon57 is not None and recon57.rows >= 15 and recon57.columns >= 20
