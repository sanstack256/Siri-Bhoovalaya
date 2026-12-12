"""Health and dependency status schemas."""

from typing import Literal
from pydantic import BaseModel


class DependencyStatus(BaseModel):
    name: str
    status: Literal["healthy", "unhealthy"]
    latency_ms: float
    details: dict | None = None
    error: str | None = None


class HealthResponse(BaseModel):
    status: Literal["healthy", "degraded", "unhealthy"]
    service: str
    version: str
    dependencies: list[DependencyStatus]
