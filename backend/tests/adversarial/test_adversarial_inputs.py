"""Adversarial tests: corrupted PDFs, spoofed extensions, rotated/perspective/uneven/faded/missing-line/non-matrix inputs."""

import pytest

from siri_bhoovalaya.services.image_pipeline import decode_image, run_preprocessing_pipeline
from siri_bhoovalaya.services.matrix_detector import reconstruct_matrix_from_region
from siri_bhoovalaya.services.page_classifier import classify_page_and_detect_regions
from siri_bhoovalaya.services.pdf_renderer import PDFProcessingError, render_pdf_pages
from siri_bhoovalaya.services.validation import FileValidationError, validate_upload_bytes
from tests.fixtures.synthetic_generators import (
    generate_grid_image_png,
    generate_prose_page_png,
)


@pytest.mark.adversarial
def test_corrupted_pdf_fails_safely():
    with pytest.raises(PDFProcessingError):
        render_pdf_pages(b"%PDF-1.7\nthis is corrupted garbage bytes without xref")


@pytest.mark.adversarial
def test_misleading_extension_rejected():
    with pytest.raises(FileValidationError):
        validate_upload_bytes(b"plain text disguised as pdf", "cakra.pdf")


@pytest.mark.adversarial
def test_empty_file_rejected():
    with pytest.raises(FileValidationError):
        validate_upload_bytes(b"", "empty.png")


@pytest.mark.adversarial
def test_rotated_and_perspective_distorted_grid_handled():
    png = generate_grid_image_png(
        rows=4, cols=4, cell_px=64, margin=90, rotate_deg=5.0, perspective_shift=0.04
    )
    img = decode_image(png)
    prep = run_preprocessing_pipeline(img, "s3://adv/rotated_persp.png")
    cls = classify_page_and_detect_regions(prep["enhanced_bgr"], prep["thresholded"])
    assert cls.category in ("CAKRA_MATRIX", "NUMERICAL_SYMBOL_TABLE", "UNCERTAIN_DEFERRED")


@pytest.mark.adversarial
def test_faded_and_uneven_lighting_grid_records_quality_warnings():
    png = generate_grid_image_png(
        rows=4, cols=4, cell_px=60, margin=70, uneven_lighting=True, faded=True
    )
    img = decode_image(png)
    prep = run_preprocessing_pipeline(img, "s3://adv/faded_uneven.png")
    assert len(prep["quality"]["warnings"]) >= 1


@pytest.mark.adversarial
def test_missing_internal_grid_line_not_forcibly_normalized():
    png = generate_grid_image_png(
        rows=5, cols=5, cell_px=60, margin=70, missing_internal_row=2
    )
    img = decode_image(png)
    prep = run_preprocessing_pipeline(img, "s3://adv/missing_line.png")
    cls = classify_page_and_detect_regions(prep["enhanced_bgr"], prep["thresholded"])
    grid_regs = [r for r in cls.regions if r.region_type in ("CAKRA_MATRIX", "NUMERICAL_SYMBOL_TABLE")]
    assert len(grid_regs) >= 1
    rec = reconstruct_matrix_from_region(
        img, prep["orientation_corrected_bgr"], prep["thresholded"], grid_regs[0].bbox, prep["coordinate_mapper"]
    )
    assert rec is not None
    # Missing internal row means 4 detected rows rather than forcing 5 or 27!
    assert rec.rows == 4
    assert rec.rows != 27
    assert any("missing" in w.lower() or "irregular" in w.lower() for w in rec.warnings)


@pytest.mark.adversarial
def test_non_matrix_prose_page_does_not_fabricate_matrix():
    png = generate_prose_page_png()
    img = decode_image(png)
    prep = run_preprocessing_pipeline(img, "s3://adv/prose.png")
    cls = classify_page_and_detect_regions(prep["enhanced_bgr"], prep["thresholded"])
    assert cls.category in ("KANNADA_PROSE", "MARGINAL_METADATA", "UNCERTAIN_DEFERRED")
    assert not any(r.region_type == "CAKRA_MATRIX" for r in cls.regions)
