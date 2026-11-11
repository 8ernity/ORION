"""Integration tests for API health probes and correlation ID middleware."""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_liveness_probe_returns_200(client: AsyncClient) -> None:
    """GET /health/live returns 200 OK and no secrets."""
    response = await client.get("/health/live")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["service"] == "orion"
    assert data["version"] == "0.2.0"
    assert "password" not in response.text
    assert "secret" not in response.text


@pytest.mark.asyncio
async def test_readiness_probe_returns_dependencies(client: AsyncClient) -> None:
    """GET /health/ready returns status and dependency list."""
    response = await client.get("/health/ready")
    assert response.status_code in (200, 503)
    data = response.json()
    assert "status" in data
    assert "dependencies" in data
    dep_names = [d["name"] for d in data["dependencies"]]
    assert "database" in dep_names


@pytest.mark.asyncio
async def test_correlation_id_middleware(client: AsyncClient) -> None:
    """Verifies that X-Request-ID and X-Trace-ID are echoed in response headers."""
    custom_req_id = "test-req-12345"
    response = await client.get("/health/live", headers={"X-Request-ID": custom_req_id})
    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == custom_req_id
    assert response.headers["X-Trace-ID"] == custom_req_id
