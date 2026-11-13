"""Negative multi-user and multi-tenant authorization boundary tests."""

from collections.abc import AsyncGenerator

import pytest
from httpx import ASGITransport, AsyncClient
from orion_api.db.session import get_db
from orion_api.main import create_app
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession


@pytest.mark.asyncio
async def test_cross_tenant_session_isolation(
    test_db_engine: AsyncEngine,
    test_session: AsyncSession,
) -> None:
    """Verifies that User B cannot read, message, or delete User A's sessions."""
    app = create_app()

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        yield test_session

    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)

    async with (
        AsyncClient(transport=transport, base_url="http://testserver") as client_a,
        AsyncClient(transport=transport, base_url="http://testserver") as client_b,
    ):
        # 1. User A logs in
        res_a = await client_a.post(
            "/auth/login/dev",
            json={"github_user_id": 11111, "display_name": "User Alpha", "workspace_name": "Workspace Alpha"},
        )
        assert res_a.status_code == 200
        client_a.cookies.update(res_a.cookies)
        client_a.headers["X-CSRF-Token"] = res_a.json()["csrf_token"]
        ws_a_id = res_a.json()["user"]["workspaces"][0]["workspace_id"]

        # 2. User B logs in
        res_b = await client_b.post(
            "/auth/login/dev",
            json={"github_user_id": 22222, "display_name": "User Beta", "workspace_name": "Workspace Beta"},
        )
        assert res_b.status_code == 200
        client_b.cookies.update(res_b.cookies)
        client_b.headers["X-CSRF-Token"] = res_b.json()["csrf_token"]
        ws_b_id = res_b.json()["user"]["workspaces"][0]["workspace_id"]
        assert ws_a_id != ws_b_id

        # 3. User A creates a session
        create_sess = await client_a.post(
            "/api/v1/sessions",
            json={"title": "Alpha Confidential Session", "workspace_id": ws_a_id},
        )
        assert create_sess.status_code in (200, 201)
        sess_a_id = create_sess.json()["id"]

        # 4. User B attempts to read User A's session -> MUST BE 403 or 404
        get_sess = await client_b.get(f"/api/v1/sessions/{sess_a_id}")
        assert get_sess.status_code in (403, 404), f"Expected 403/404, got {get_sess.status_code}"

        # 5. User B attempts to send a message to User A's session -> MUST BE 403 or 404
        send_msg = await client_b.post(
            f"/api/v1/sessions/{sess_a_id}/messages",
            json={"content": "Malicious injected instruction", "model": "gemini:gemini-flash-latest"},
        )
        assert send_msg.status_code in (403, 404), f"Expected 403/404, got {send_msg.status_code}"

        # 6. User B attempts to delete User A's session -> MUST BE 403 or 404
        del_sess = await client_b.delete(f"/api/v1/sessions/{sess_a_id}")
        assert del_sess.status_code in (403, 404), f"Expected 403/404, got {del_sess.status_code}"

        # 7. User B lists sessions -> MUST NOT contain User A's session
        list_b = await client_b.get("/api/v1/sessions")
        assert list_b.status_code == 200
        b_session_ids = [s["id"] for s in list_b.json()]
        assert sess_a_id not in b_session_ids


@pytest.mark.asyncio
async def test_cross_tenant_workspace_sandbox_isolation(
    test_db_engine: AsyncEngine,
    test_session: AsyncSession,
) -> None:
    """Verifies that User B cannot execute commands or write files in User A's workspace or sandbox."""
    app = create_app()

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        yield test_session

    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)

    async with (
        AsyncClient(transport=transport, base_url="http://testserver") as client_a,
        AsyncClient(transport=transport, base_url="http://testserver") as client_b,
    ):
        res_a = await client_a.post(
            "/auth/login/dev",
            json={"github_user_id": 33333, "display_name": "User Alpha", "workspace_name": "Workspace Alpha"},
        )
        client_a.cookies.update(res_a.cookies)
        client_a.headers["X-CSRF-Token"] = res_a.json()["csrf_token"]
        ws_a_id = res_a.json()["user"]["workspaces"][0]["workspace_id"]

        res_b = await client_b.post(
            "/auth/login/dev",
            json={"github_user_id": 44444, "display_name": "User Beta", "workspace_name": "Workspace Beta"},
        )
        client_b.cookies.update(res_b.cookies)
        client_b.headers["X-CSRF-Token"] = res_b.json()["csrf_token"]

        # User A creates a session
        create_sess = await client_a.post(
            "/api/v1/sessions",
            json={"title": "Alpha Session", "workspace_id": ws_a_id},
        )
        assert create_sess.status_code in (200, 201)
        sess_a_id = create_sess.json()["id"]

        # User B attempts to write a file targeting User A's session -> MUST BE 403 or 404
        write_res = await client_b.post(
            "/api/v1/workspaces/fs/write",
            json={
                "session_id": sess_a_id,
                "path": "secret.txt",
                "content": "hacked",
            },
        )
        assert write_res.status_code in (403, 404)

        # User B attempts to execute a terminal command targeting User A's session -> MUST BE 403 or 404
        exec_res = await client_b.post(
            "/api/v1/workspaces/terminal/exec",
            json={
                "session_id": sess_a_id,
                "command": "whoami",
            },
        )
        assert exec_res.status_code in (403, 404)

        # User B attempts to access arbitrary non-existent sandbox string -> MUST BE 403/404 Forbidden
        arbitrary_res = await client_b.post(
            "/api/v1/workspaces/terminal/exec",
            json={
                "sandbox_id": "unverified-arbitrary-sandbox-1234",
                "command": "ls -la",
            },
        )
        assert arbitrary_res.status_code in (403, 404)
