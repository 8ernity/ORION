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


@pytest.mark.asyncio
async def test_workspace_files_diff_and_terminal(auth_client: AsyncClient) -> None:
    client = auth_client

    # Create a session to anchor the workspace
    create_resp = await client.post(
        "/api/v1/sessions",
        json={"title": "Sandbox Test Workspace"},
    )
    assert create_resp.status_code == 201
    session_id = create_resp.json()["id"]

    # 1. Fetch file tree
    files_resp = await client.get(f"/api/v1/workspaces/{session_id}/files")
    assert files_resp.status_code == 200
    files = files_resp.json()
    assert isinstance(files, list)

    # 2. Write a new file to the workspace
    write_resp = await client.put(
        f"/api/v1/workspaces/{session_id}/files/content",
        json={"path": "src/sample.py", "content": "def hello():\n    return 'world'\n"},
    )
    assert write_resp.status_code == 200
    assert write_resp.json()["success"] is True

    # 3. Read back the file
    read_resp = await client.get(
        f"/api/v1/workspaces/{session_id}/files/content",
        params={"path": "src/sample.py"},
    )
    assert read_resp.status_code == 200
    assert "def hello():" in read_resp.json()["content"]

    # 4. Check git diff
    diff_resp = await client.get(f"/api/v1/workspaces/{session_id}/git/diff")
    assert diff_resp.status_code == 200
    assert "diff" in diff_resp.json()

    # 5. Execute command in terminal runner
    exec_resp = await client.post(
        f"/api/v1/workspaces/{session_id}/terminal/exec",
        json={"command": "python -c \"print('Hello from sandbox')\""},
    )
    assert exec_resp.status_code == 200
    cmd_result = exec_resp.json()
    assert cmd_result["exit_code"] == 0
    assert "Hello from sandbox" in cmd_result["stdout"]
    assert cmd_result["duration_ms"] >= 0

    # Clean up session
    await client.delete(f"/api/v1/sessions/{session_id}")
