"""Health and readiness contract schemas."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    """Liveness probe response (publicly safe, no secrets)."""

    status: str = "ok"
    version: str = "0.2.0"
    service: str = "orion"
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class DependencyStatus(BaseModel):
    """Status of an individual backend dependency."""

    name: str
    status: str  # ok, degraded, down, unknown
    latency_ms: float | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class ReadinessResponse(BaseModel):
    """Readiness probe response (authenticated or internal)."""

    status: str  # ready, not_ready
    version: str = "0.2.0"
    dependencies: list[DependencyStatus] = Field(default_factory=list)
    timestamp: datetime = Field(default_factory=datetime.utcnow)
