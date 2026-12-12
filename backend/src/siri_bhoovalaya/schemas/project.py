"""Project schemas."""

from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=2000)
    owner_id: str = Field(default="default-researcher", min_length=1, max_length=128)


class ProjectResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    owner_id: str
    name: str
    description: str | None = None
    created_at: datetime
    artifact_count: int = 0


class ProjectListResponse(BaseModel):
    items: list[ProjectResponse]
    total: int
