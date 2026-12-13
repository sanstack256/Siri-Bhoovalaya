"""Real-source evaluation tests for the rebuilt Stage 1 spatial perception and digitization pipeline.

Tests run directly against the actual supplied 69-page Siri Bhoovalaya PDF
(`data/reference/WhatsApp Image 2026-12-13 at 19.49.pdf`) — NEVER relying on synthetic
fixtures to claim real-source accuracy.
"""

import hashlib
import os

import cv2
import fitz
import numpy as np
import pytest

from siri_bhoovalaya.services.annotation_detector import detect_visual_annotations
from siri_bhoovalaya.services.image_pipeline import (
    extract_printed_page_number_and_header,
    run_preprocessing_pipeline,
)
from siri_bhoovalaya.services.matrix_detector import (
    detect_matrix_candidate_regions,
    reconstruct_matrix_from_region,
)
from siri_bhoovalaya.services.page_classifier import classify_page_from_evidence

EXPECTED_PDF_SHA256 = "44f67b073094d200678dae1df4dd93eadfd7bead0524fb6bca7faddea6fdf023"


def _find_supplied_pdf() -> str:
    for path in (
        "/app/data/reference/WhatsApp Image 2026-12-13 at 19.49.pdf",
        os.path.abspath("data/reference/WhatsApp Image 2026-12-13 at 19.49.pdf"),
        os.path.abspath("../data/reference/WhatsApp Image 2026-12-13 at 19.49.pdf"),
    ):
        if os.path.exists(path):
            return path
    pytest.skip("Supplied 69-page reference PDF is not mounted in this environment.")


def _render_pdf_page(pdf_path: str, page_index_1based: int, dpi: int = 160) -> np.ndarray:
    doc = fitz.open(pdf_path)
    page = doc[page_index_1based - 1]
    zoom = dpi / 72.0
    pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
    rgb = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)


def test_supplied_pdf_bytes_integrity_and_page_count() -> None:
    pdf_path = _find_supplied_pdf()
    with open(pdf_path, "rb") as f:
        data = f.read()
    assert hashlib.sha256(data).hexdigest() == EXPECTED_PDF_SHA256
    doc = fitz.open(stream=data, filetype="pdf")
    assert len(doc) == 69


def test_reversible_preprocessing_and_evidence_based_classification() -> None:
    """Verify page types are determined purely from visual/textual evidence (zero page-index inputs)
    and that 3x3 coordinate mappings are reversible within < 0.5 px tolerance.
    """
    pdf_path = _find_supplied_pdf()
    checks = [
        (1, {"SYMBOL_TABLE_PAGE", "NUMERICAL_SYMBOL_TABLE"}),
        (2, {"NUMERICAL_MATRIX_PAGE", "CHARACTER_MATRIX_PAGE", "CAKRA_MATRIX"}),
        (3, {"CHARACTER_MATRIX_PAGE", "NUMERICAL_MATRIX_PAGE", "CAKRA_MATRIX"}),
        (4, {"COORDINATE_MATRIX_PAGE"}),
        (6, {"BANDHA_DIAGRAM_PAGE"}),
        (13, {"BANDHA_DIAGRAM_PAGE"}),
        (22, {"REORDERED_MAPPING_PAGE", "CHARACTER_MATRIX_PAGE", "COORDINATE_MATRIX_PAGE"}),
        (66, {"COLUMNAR_ARRANGEMENT_PAGE", "SYMBOL_TABLE_PAGE", "MIXED_PAGE"}),
        (67, {"POEM_PAGE", "EXPLANATORY_TEXT_PAGE"}),
        (68, {"POEM_PAGE", "EXPLANATORY_TEXT_PAGE"}),
        (69, {"POEM_PAGE", "EXPLANATORY_TEXT_PAGE"}),
    ]

    for page_idx, acceptable_types in checks:
        orig = _render_pdf_page(pdf_path, page_idx, dpi=150)
        prep = run_preprocessing_pipeline(orig, parent_uri=f"test://page_{page_idx}")

        # Verify all pipeline image representations exist & original is untouched
        assert prep["original_bgr"].shape == orig.shape
        assert prep["geometrically_corrected_bgr"] is not None
        assert prep["grayscale"] is not None
        assert prep["enhanced_bgr"] is not None
        assert prep["color_analysis_bgr"] is not None
        assert prep["thresholded"] is not None
        assert len(prep["transforms"]) >= 1

        # Verify reversible coordinate transform (< 0.5 px round-trip error)
        assert prep["reversibility_ok"] is True
        assert prep["reversibility_max_error_px"] < 0.5

        # Detect visual annotations & classify WITHOUT passing page_idx!
        ann = detect_visual_annotations(prep["color_analysis_bgr"], run_external_label_ocr=False)
        for a in ann.get("annotations", []):
            assert a["interpretation_status"] == "UNRESOLVED"

        printed_no, _, header = extract_printed_page_number_and_header(
            orig, prep["geometrically_corrected_bgr"], prep["cardinal_rotation_cw"]
        )
        regions = detect_matrix_candidate_regions(
            prep["geometrically_corrected_bgr"],
            prep["color_analysis_bgr"],
            prep["thresholded"],
            annotations=ann,
        )
        cls = classify_page_from_evidence(
            prep["geometrically_corrected_bgr"],
            prep["color_analysis_bgr"],
            prep["thresholded"],
            annotations=ann,
            matrix_candidates=regions,
            header_text=header,
        )
        assert cls.page_category in acceptable_types, (
            f"PDF p.{page_idx} (printed {printed_no}) classified as {cls.page_category}, "
            f"expected one of {acceptable_types}; evidence={cls.evidence}"
        )

        # Poem pages (67-69) must NOT emit false matrix regions from ornate page borders
        if page_idx in (67, 68, 69):
            assert len(regions) == 0, f"Poem page {page_idx} produced {len(regions)} false matrix regions"


def test_borderless_27x27_cakra_reconstruction_on_real_pdf_pages() -> None:
    """Verify borderless matrix reconstruction recovers 27x27 Cakra structure from glyph alignment
    without printed internal cell lines and preserves non-clipping adaptive boundaries.
    """
    pdf_path = _find_supplied_pdf()
    for page_idx in (2, 3):
        orig = _render_pdf_page(pdf_path, page_idx, dpi=160)
        prep = run_preprocessing_pipeline(orig, parent_uri=f"test://page_{page_idx}")
        ann = detect_visual_annotations(prep["color_analysis_bgr"], run_external_label_ocr=False)
        regions = detect_matrix_candidate_regions(
            prep["geometrically_corrected_bgr"],
            prep["color_analysis_bgr"],
            prep["thresholded"],
            annotations=ann,
        )
        assert len(regions) >= 1, f"No matrix region detected on real PDF page {page_idx}"
        cand = regions[0]

        recon = reconstruct_matrix_from_region(
            orig,
            prep["geometrically_corrected_bgr"],
            prep["thresholded"],
            cand["bbox"],
            prep["coordinate_mapper"],
            region_quad=cand.get("quad"),
            color_analysis_bgr=prep["color_analysis_bgr"],
            is_yellow_framed=bool(cand.get("is_yellow_framed")),
            extract_crops=False,
        )
        assert recon is not None
        assert recon.rows == 27 and recon.columns == 27, (
            f"PDF p.{page_idx} reconstructed {recon.rows}x{recon.columns} instead of 27x27 "
            f"(method={recon.reconstruction_method})"
        )
        assert len(recon.cells) == 729
        coords = {(c.row_number, c.column_number) for c in recon.cells}
        assert len(coords) == 729
        assert (1, 1) in coords and (27, 27) in coords
        assert recon.reversibility_ok is True
        assert recon.glyph_clipping_rate < 0.05
