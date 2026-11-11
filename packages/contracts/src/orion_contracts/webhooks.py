"""GitHub webhook payload schemas and intake contracts."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class WebhookDelivery(BaseModel):
    """Normalized webhook delivery metadata."""

    delivery_id: str
    event_type: str
    action: str | None = None
    installation_id: int
    repository_id: int
    repository_full_name: str
    payload_digest: str
    received_at: datetime = Field(default_factory=datetime.utcnow)


class WebhookIntakeResult(BaseModel):
    """Result returned after webhook verification and intake."""

    accepted: bool
    status_code: int
    reason: str
    delivery_id: str
    task_id: UUID | None = None
    duplicate: bool = False
