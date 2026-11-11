"""Unit tests for GitHub webhook intake, HMAC signature verification, and deduplication."""

import hashlib
import hmac
import json
from uuid import uuid4

import pytest
from httpx import AsyncClient

SECRET = "test-secret-123456"


def generate_signature(body: bytes, secret: str = SECRET) -> str:
    """Generates a valid sha256 HMAC header string."""
    mac = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return f"sha256={mac}"


@pytest.mark.asyncio
async def test_webhook_valid_signature_accepted(client: AsyncClient) -> None:
    """Webhook with valid signature and delivery ID is accepted with 202."""
    payload = {
        "action": "completed",
        "workflow_run": {"id": 112233, "conclusion": "failure"},
        "repository": {"id": 998877, "full_name": "org/repo"},
        "installation": {"id": 554433},
    }
    raw_body = json.dumps(payload).encode("utf-8")
    sig = generate_signature(raw_body)
    delivery_id = str(uuid4())

    response = await client.post(
        "/webhooks/github",
        content=raw_body,
        headers={
            "Content-Type": "application/json",
            "X-Hub-Signature-256": sig,
            "X-GitHub-Delivery": delivery_id,
            "X-GitHub-Event": "workflow_run",
        },
    )

    assert response.status_code == 202
    data = response.json()
    assert data["accepted"] is True
    assert data["duplicate"] is False
    assert data["delivery_id"] == delivery_id


@pytest.mark.asyncio
async def test_webhook_tampered_payload_rejected(client: AsyncClient) -> None:
    """Webhook with signature for a different body returns 401 Unauthorized."""
    payload = {"action": "opened"}
    raw_body = json.dumps(payload).encode("utf-8")
    tampered_sig = generate_signature(b"different_tampered_payload")

    response = await client.post(
        "/webhooks/github",
        content=raw_body,
        headers={
            "Content-Type": "application/json",
            "X-Hub-Signature-256": tampered_sig,
            "X-GitHub-Delivery": str(uuid4()),
            "X-GitHub-Event": "issues",
        },
    )

    assert response.status_code == 401
    assert "Invalid or missing" in response.json()["detail"]


@pytest.mark.asyncio
async def test_webhook_missing_signature_rejected(client: AsyncClient) -> None:
    """Webhook without X-Hub-Signature-256 header returns 401."""
    response = await client.post(
        "/webhooks/github",
        json={"action": "opened"},
        headers={
            "X-GitHub-Delivery": str(uuid4()),
            "X-GitHub-Event": "issues",
        },
    )
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_webhook_duplicate_delivery_acknowledged_safely(client: AsyncClient) -> None:
    """Duplicate X-GitHub-Delivery header returns duplicate=True and does not fail."""
    payload = {
        "action": "completed",
        "workflow_run": {"id": 12345},
        "repository": {"id": 111, "full_name": "org/repo"},
        "installation": {"id": 222},
    }
    raw_body = json.dumps(payload).encode("utf-8")
    sig = generate_signature(raw_body)
    delivery_id = str(uuid4())

    headers = {
        "Content-Type": "application/json",
        "X-Hub-Signature-256": sig,
        "X-GitHub-Delivery": delivery_id,
        "X-GitHub-Event": "workflow_run",
    }

    # First delivery
    res1 = await client.post("/webhooks/github", content=raw_body, headers=headers)
    assert res1.status_code == 202
    assert res1.json()["duplicate"] is False

    # Second delivery with identical delivery ID
    res2 = await client.post("/webhooks/github", content=raw_body, headers=headers)
    assert res2.status_code == 202
    assert res2.json()["duplicate"] is True
    assert "Duplicate webhook delivery acknowledged" in res2.json()["reason"]
