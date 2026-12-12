"""Artifact and Page schemas."""

from datetime import datetime
from pydantic import BaseModel, ConfigDict


class ArtifactResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    project_id: str
    filename: str
    sha256: str
    mime_type: str
    file_size: int
    storage_uri: str
    source_edition: str | None = None
    source_notes: str | None = None
    page_count: int
    status: str
    created_at: datetime


class ArtifactListResponse(BaseModel):
    items: list[ArtifactResponse]
    total: int
    limit: int
    offset: int


class RegionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    page_id: str
    region_type: str
    polygon_json: list
    bbox_json: dict | None = None
    confidence: float
    crop_uri: str | None = None
    metadata_json: dict | None = None
    created_at: datetime


class PageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    artifact_id: str
    page_number: int
    original_uri: str
    processed_uri: str | None = None
    thumbnail_uri: str | None = None
    derived_uris_json: dict | None = None
    width: int
    height: int
    render_dpi: int | None = None
    page_category: str
    category_confidence: float | None = None
    quality_json: dict | None = None
    transforms_json: list | None = None
    status: str
    created_at: datetime
    regions: list[RegionResponse] = []
    matrix_ids: list[str] = []


class PageListResponse(BaseModel):
    items: list[PageResponse]
    total: int
