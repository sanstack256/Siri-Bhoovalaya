"""Matrix, Cell, Observation, Validation, and Review schemas."""

from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class CellObservationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    matrix_cell_id: str
    model_name: str
    model_version: str | None = None
    preprocessing_recipe: str | None = None
    candidate_json: list
    raw_text: str | None = None
    confidence: float | None = None
    crop_uri: str | None = None
    review_status: str
    created_at: datetime


class MatrixCellResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    matrix_version_id: str
    row_number: int
    column_number: int
    row_index: int
    column_index: int
    bbox_json: dict | None = None
    polygon_json: list | None = None
    original_coords_json: dict | None = None
    rectified_coords_json: dict | None = None
    raw_ocr: str | None = None
    accepted_value: str | None = None
    confidence: float | None = None
    segmentation_confidence: float | None = None
    crop_uri: str | None = None
    enhanced_crop_uri: str | None = None
    context_crop_uri: str | None = None
    review_status: str
    created_at: datetime
    observations: list[CellObservationResponse] = []
    spatial_features: dict | None = None


class MatrixVersionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    matrix_id: str
    version_number: int
    transform_json: dict | None = None
    recognition_model_version: str | None = None
    created_by: str
    approved_at: datetime | None = None
    created_at: datetime


class MatrixSummaryStats(BaseModel):
    expected_cells: int
    detected_cells: int
    reviewed_cells: int
    accepted_cells: int
    corrected_cells: int
    illegible_cells: int
    flagged_boundary_cells: int
    unresolved_cells: int


class MatrixResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    page_id: str
    region_id: str | None = None
    matrix_type: str
    rows: int
    columns: int
    active_version: int
    status: str
    validation_status: str
    validation_json: dict | None = None
    rectified_uri: str | None = None
    source_quad_json: list | None = None
    created_at: datetime
    stats: MatrixSummaryStats | None = None


class MatrixListResponse(BaseModel):
    items: list[MatrixResponse]
    total: int


class MatrixCellsResponse(BaseModel):
    matrix_id: str
    version_number: int
    rows: int
    columns: int
    cells: list[MatrixCellResponse]
    total: int


class MatrixValidationResponse(BaseModel):
    matrix_id: str
    version_number: int
    status: Literal["VALID", "VALID_WITH_WARNINGS", "INCOMPLETE", "INVALID", "PENDING_REVIEW"]
    rows: int
    columns: int
    expected_cells: int
    detected_cells: int
    missing_coordinates: list[list[int]]
    duplicate_coordinates: list[list[int]]
    out_of_bounds_coordinates: list[list[int]]
    overlapping_cells: list[dict]
    missing_crops: int
    reversibility_ok: bool
    warnings: list[str]
    errors: list[str]


class CellCorrectionItem(BaseModel):
    cell_id: str | None = None
    row_number: int | None = Field(default=None, ge=1)
    column_number: int | None = Field(default=None, ge=1)
    accepted_value: str | None = Field(default=None, max_length=255)
    review_status: Literal[
        "UNREVIEWED",
        "ACCEPTED",
        "CORRECTED",
        "ILLEGIBLE",
        "BOUNDARY_FLAGGED",
    ]
    bbox_json: dict | None = None
    reason: str | None = Field(default=None, max_length=1000)


class BatchCellCorrectionRequest(BaseModel):
    reviewer_id: str = Field(default="researcher", min_length=1, max_length=128)
    reason: str | None = Field(default=None, max_length=1000)
    corrections: list[CellCorrectionItem] = Field(min_length=1)


class MatrixApproveRequest(BaseModel):
    reviewer_id: str = Field(default="researcher", min_length=1, max_length=128)
    reason: str | None = Field(default=None, max_length=1000)


class MatrixRejectRequest(BaseModel):
    reviewer_id: str = Field(default="researcher", min_length=1, max_length=128)
    reason: str = Field(min_length=3, max_length=1000)


class MatrixDimensionAdjustRequest(BaseModel):
    rows: int = Field(ge=1, le=200)
    columns: int = Field(ge=1, le=200)
    reviewer_id: str = Field(default="researcher", min_length=1, max_length=128)
    reason: str | None = Field(default=None, max_length=1000)


class MatrixReprocessRequest(BaseModel):
    cell_ids: list[str] | None = None
    dpi: int | None = Field(default=None, ge=150, le=600)
    reviewer_id: str = Field(default="researcher", min_length=1, max_length=128)
