"""Unit tests for file validation, PDF rendering, image pipeline, coordinate mapping, matrix detection, spatial engine, validator, and OCR."""

import pytest
import numpy as np

from siri_bhoovalaya.services.image_pipeline import (
    CoordinateMapper,
    analyze_image_quality,
    decode_image,
    rotate_image_with_matrix,
    run_preprocessing_pipeline,
)
from siri_bhoovalaya.services.matrix_detector import reconstruct_matrix_from_region
from siri_bhoovalaya.services.matrix_validator import validate_matrix_structure
from siri_bhoovalaya.services.ocr.tesseract_adapter import TesseractOCRAdapter
from siri_bhoovalaya.services.page_classifier import classify_page_and_detect_regions
from siri_bhoovalaya.services.pdf_renderer import inspect_pdf_metadata, render_pdf_pages
from siri_bhoovalaya.services.spatial import (
    compute_cell_neighbors,
    compute_position_features,
    compute_submatrix_membership,
)
from siri_bhoovalaya.services.validation import (
    FileValidationError,
    sanitize_filename,
    validate_upload_bytes,
)
from tests.fixtures.synthetic_generators import (
    generate_grid_image_png,
    generate_prose_page_png,
    wrap_pngs_into_pdf,
)


@pytest.mark.unit
def test_file_signature_validation_and_sanitization():
    png = generate_grid_image_png(rows=3, cols=3, cell_px=40)
    res = validate_upload_bytes(png, "../../evil name/scan 01.png")
    assert res.detected_mime == "image/png"
    assert res.canonical_extension == ".png"
    assert len(res.sha256) == 64
    assert "/" not in res.safe_filename
    assert ".." not in res.safe_filename
    assert sanitize_filename("../../../etc/passwd") == "passwd"


@pytest.mark.unit
def test_file_validation_rejects_spoofed_extension():
    with pytest.raises(FileValidationError):
        validate_upload_bytes(b"#!/bin/sh\necho pwned", "manuscript.pdf")


@pytest.mark.unit
def test_pdf_metadata_and_rendering():
    p1 = generate_grid_image_png(rows=4, cols=4, cell_px=50)
    p2 = generate_prose_page_png()
    pdf = wrap_pngs_into_pdf([p1, p2])

    meta = inspect_pdf_metadata(pdf)
    assert meta["page_count"] == 2
    rendered = render_pdf_pages(pdf, dpi=150)
    assert len(rendered) == 2
    assert rendered[0].page_number == 1
    assert rendered[1].page_number == 2
    assert rendered[0].render_dpi == 150
    assert len(rendered[0].thumbnail_bytes) > 100


@pytest.mark.unit
def test_coordinate_mapper_reversibility():
    png = generate_grid_image_png(rows=4, cols=4, cell_px=60)
    img = decode_image(png)
    _, m33 = rotate_image_with_matrix(img, 3.5)
    mapper = CoordinateMapper().compose(m33)
    pts = [(100.0, 100.0), (250.0, 180.0), (50.0, 300.0)]
    assert mapper.check_reversibility(pts, tol_px=0.05)


@pytest.mark.unit
def test_preprocessing_and_matrix_reconstruction_dynamic_dimensions():
    png = generate_grid_image_png(rows=5, cols=6, cell_px=64, margin=70)
    img = decode_image(png)
    prep = run_preprocessing_pipeline(img, "s3://test/page1.png")
    cls = classify_page_and_detect_regions(prep["enhanced_bgr"], prep["thresholded"])
    grid_regs = [r for r in cls.regions if r.region_type in ("CAKRA_MATRIX", "NUMERICAL_SYMBOL_TABLE")]
    assert len(grid_regs) >= 1

    reconstructed = reconstruct_matrix_from_region(
        original_page_bgr=img,
        preprocessed_bgr=prep["orientation_corrected_bgr"],
        thresholded_inv=prep["thresholded"],
        region_bbox=grid_regs[0].bbox,
        page_mapper=prep["coordinate_mapper"],
    )
    assert reconstructed is not None
    assert reconstructed.rows == 5
    assert reconstructed.columns == 6
    assert len(reconstructed.cells) == 30
    assert reconstructed.reversibility_ok is True


@pytest.mark.unit
def test_standard_27x27_cakra_spatial_and_submatrix_support():
    # Verify 729 addressable positions and nine 9x9 submatrices
    sub_tl = compute_submatrix_membership(0, 0, 27, 27)
    assert sub_tl is not None
    assert sub_tl["scheme"] == "standard_cakra_9x9"
    assert sub_tl["submatrix_index"] == 1

    sub_center = compute_submatrix_membership(13, 13, 27, 27)
    assert sub_center is not None
    assert sub_center["submatrix_index"] == 5

    sub_br = compute_submatrix_membership(26, 26, 27, 27)
    assert sub_br is not None
    assert sub_br["submatrix_index"] == 9

    feats = compute_position_features(13, 13, 27, 27)
    assert feats["distance_from_center"] == 0.0
    assert feats["on_main_diagonal"] is True
    assert feats["on_secondary_diagonal"] is True
    assert feats["is_edge"] is False
    assert feats["one_based"] == {"row": 14, "col": 14}

    corner_nb = compute_cell_neighbors(0, 0, 27, 27)
    assert corner_nb["up"] is None
    assert corner_nb["left"] is None
    assert corner_nb["right"]["column_number"] == 2
    assert corner_nb["down"]["row_number"] == 2


@pytest.mark.unit
def test_matrix_validator_detects_missing_and_duplicate_coords():
    cells = [
        {"row_number": 1, "column_number": 1, "bbox_json": {"x": 0, "y": 0, "w": 20, "h": 20}, "crop_uri": "s3://b/1"},
        {"row_number": 1, "column_number": 2, "bbox_json": {"x": 20, "y": 0, "w": 20, "h": 20}, "crop_uri": "s3://b/2"},
        {"row_number": 2, "column_number": 1, "bbox_json": {"x": 0, "y": 20, "w": 20, "h": 20}, "crop_uri": "s3://b/3"},
    ]
    report_incomplete = validate_matrix_structure(2, 2, cells)
    assert report_incomplete.status == "INCOMPLETE"
    assert [2, 2] in report_incomplete.missing_coordinates

    cells_dup = cells + [
        {"row_number": 1, "column_number": 1, "bbox_json": {"x": 0, "y": 0, "w": 20, "h": 20}, "crop_uri": "s3://b/dup"},
        {"row_number": 2, "column_number": 2, "bbox_json": {"x": 20, "y": 20, "w": 20, "h": 20}, "crop_uri": "s3://b/4"},
    ]
    report_invalid = validate_matrix_structure(2, 2, cells_dup)
    assert report_invalid.status == "INVALID"
    assert [1, 1] in report_invalid.duplicate_coordinates


@pytest.mark.unit
def test_ocr_adapter_verifies_languages_and_handles_blank_cell():
    adapter = TesseractOCRAdapter()
    langs = adapter.available_languages()
    assert isinstance(langs, list)
    # Blank white image should remain unknown (raw_text=None)
    blank = np.full((60, 60, 3), 255, dtype=np.uint8)
    import cv2
    ok, buf = cv2.imencode(".png", blank)
    assert ok
    res = adapter.recognize_cell(buf.tobytes(), mode="numeric")
    assert res.raw_text is None


@pytest.mark.unit
def test_quality_analysis_detects_uneven_lighting_and_skew():
    png = generate_grid_image_png(rows=4, cols=4, cell_px=60, rotate_deg=4.0, uneven_lighting=True)
    img = decode_image(png)
    q = analyze_image_quality(img)
    assert q["uneven_illumination"] is True
    assert abs(q["skew_angle_deg"]) > 1.0
