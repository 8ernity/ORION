"""Integration tests for Interactive Workspace & Session APIs."""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_session_lifecycle_and_messaging(auth_client: AsyncClient) -> None:
    client = auth_client

    # 1. Create a session with an initial prompt
    create_resp = await client.post(
        "/api/v1/sessions",
        json={
            "title": "Fix Broken Test in Fixture",
            "model": "claude-3-5-sonnet-latest",
            "mode": "autonomous",
            "initial_prompt": "Diagnose the test suite and report findings.",
        },
    )
    assert create_resp.status_code == 201
    session_data = create_resp.json()
    session_id = session_data["id"]
    assert session_data["title"] == "Fix Broken Test in Fixture"
    assert session_data["status"] == "active"
    assert session_data["sandbox_id"] is not None

    # 2. List sessions and verify our session is present
    list_resp = await client.get("/api/v1/sessions")
    assert list_resp.status_code == 200
    sessions = list_resp.json()
    assert any(s["id"] == session_id for s in sessions)

    # 3. Verify messages (should contain initial user prompt and agent plan)
    msg_resp = await client.get(f"/api/v1/sessions/{session_id}/messages")
    assert msg_resp.status_code == 200
    messages = msg_resp.json()
    assert len(messages) >= 2
    assert messages[0]["role"] == "user"
    assert "Diagnose the test suite" in messages[0]["content"]
    assert messages[1]["role"] == "assistant"

    # 4. Post an actionable user message requesting a test run
    post_msg_resp = await client.post(
        f"/api/v1/sessions/{session_id}/messages",
        json={"role": "user", "content": "Run pytest to verify current state."},
    )
    assert post_msg_resp.status_code == 201
    agent_reply = post_msg_resp.json()
    assert agent_reply["role"] == "assistant"
    assert agent_reply["tool_call_json"] is not None
    assert agent_reply["tool_call_json"]["tool"] in ("sandbox.exec", "run_verification")

    # 5. Update session title
    patch_resp = await client.patch(
        f"/api/v1/sessions/{session_id}",
        json={"title": "Updated Session Title"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["title"] == "Updated Session Title"

    # 6. Delete session
    del_resp = await client.delete(f"/api/v1/sessions/{session_id}")
    assert del_resp.status_code == 204

    # 7. Verify deletion
    get_resp = await client.get(f"/api/v1/sessions/{session_id}")
    assert get_resp.status_code == 404
