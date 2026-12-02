"""Integration tests for IDE Explorer CRUD, conflict protection, runtime persistence, and PTY terminal sessions."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
from httpx import AsyncClient
from orion_api.db.models import Base, SandboxRuntime
from orion_api.db.session import get_db
from orion_api.main import create_app
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect


@pytest.mark.asyncio
async def test_ide_explorer_crud_conflict_and_runtime_persistence(
    auth_client: AsyncClient,
    test_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ENABLE_SANDBOX_EXECUTION", "true")
    monkeypatch.setenv("SANDBOX_ALLOW_LOCAL", "true")
    from orion_api.config import get_settings

    get_settings.cache_clear()

    sess_res = await auth_client.post(
        "/api/v1/sessions",
        json={"title": "IDE Workspace Session", "mode": "autonomous"},
    )
    assert sess_res.status_code == 201
    sid = sess_res.json()["id"]

    # Runtime status check and explicit init
    rt_res = await auth_client.get(f"/api/v1/workspaces/{sid}/runtime")
    assert rt_res.status_code == 200
    rt_data = rt_res.json()
    assert rt_data["terminal_available"] is True

    init_res = await auth_client.post(f"/api/v1/workspaces/{sid}/runtime/init")
    assert init_res.status_code == 200
    assert init_res.json()["status"] == "ready"

    # Verify DB persisted SandboxRuntime
    runtime_row = await test_session.scalar(
        select(SandboxRuntime).where(SandboxRuntime.session_id == sid)
    )
    assert runtime_row is not None
    assert runtime_row.status == "ready"

    # Explorer create folder & file
    assert (
        await auth_client.post(
            f"/api/v1/workspaces/{sid}/files/create",
            json={"path": "src", "type": "directory"},
        )
    ).status_code == 200

    create_file_res = await auth_client.post(
        f"/api/v1/workspaces/{sid}/files/create",
        json={"path": "src/app.py", "type": "file", "content": "print('v1')\n"},
    )
    assert create_file_res.status_code == 200
    v1_sha = create_file_res.json()["sha256"]

    # Conflict check with stale sha256 -> 409 FILE_CONFLICT
    stale_save = await auth_client.put(
        f"/api/v1/workspaces/{sid}/files/content",
        json={"path": "src/app.py", "content": "print('v2')\n", "expected_sha256": "0" * 64},
    )
    assert stale_save.status_code == 409
    assert stale_save.json()["detail"]["code"] == "FILE_CONFLICT"

    # Save with valid sha256 succeeds
    ok_save = await auth_client.put(
        f"/api/v1/workspaces/{sid}/files/content",
        json={"path": "src/app.py", "content": "print('v2')\n", "expected_sha256": v1_sha},
    )
    assert ok_save.status_code == 200

    # Git status reflects untracked/modified file
    git_status = (await auth_client.get(f"/api/v1/workspaces/{sid}/git/status")).json()
    assert "src/app.py" in git_status

    # Duplicate, search, rename, delete
    assert (
        await auth_client.post(
            f"/api/v1/workspaces/{sid}/files/duplicate",
            json={"source_path": "src/app.py", "target_path": "src/app_copy.py"},
        )
    ).status_code == 200
    hits = (await auth_client.get(f"/api/v1/workspaces/{sid}/files/search?q=print")).json()
    assert any(h["path"] == "src/app_copy.py" for h in hits)

    assert (
        await auth_client.post(
            f"/api/v1/workspaces/{sid}/files/rename",
            json={"old_path": "src/app_copy.py", "new_path": "src/app_renamed.py"},
        )
    ).status_code == 200
    assert (
        await auth_client.delete(f"/api/v1/workspaces/{sid}/files?path=src/app_renamed.py")
    ).status_code == 200

    # Traversal and .git modification refused
    assert (
        await auth_client.post(
            f"/api/v1/workspaces/{sid}/files/create",
            json={"path": "../escape.txt", "type": "file", "content": "bad"},
        )
    ).status_code == 403
    assert (
        await auth_client.put(
            f"/api/v1/workspaces/{sid}/files/content",
            json={"path": ".git/config", "content": "tamper"},
        )
    ).status_code == 403


@pytest.mark.asyncio
async def test_read_only_session_blocks_ide_mutations_and_terminal(
    auth_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ENABLE_SANDBOX_EXECUTION", "true")
    from orion_api.config import get_settings

    get_settings.cache_clear()

    sess_res = await auth_client.post(
        "/api/v1/sessions",
        json={"title": "Read-Only Audit", "mode": "read_only"},
    )
    assert sess_res.status_code == 201
    sid = sess_res.json()["id"]

    assert (
        await auth_client.post(
            f"/api/v1/workspaces/{sid}/files/create",
            json={"path": "new.txt", "type": "file", "content": "x"},
        )
    ).status_code == 403
    assert (
        await auth_client.post(
            f"/api/v1/workspaces/{sid}/terminal/sessions",
            json={"cols": 80, "rows": 24},
        )
    ).status_code == 403


@pytest.mark.asyncio
async def test_terminal_fails_closed_when_execution_disabled(
    auth_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ENABLE_SANDBOX_EXECUTION", "false")
    from orion_api.config import get_settings

    get_settings.cache_clear()

    sess_res = await auth_client.post(
        "/api/v1/sessions",
        json={"title": "Disabled Exec Session", "mode": "autonomous"},
    )
    sid = sess_res.json()["id"]

    rt_res = await auth_client.get(f"/api/v1/workspaces/{sid}/runtime")
    assert rt_res.status_code == 200
    assert rt_res.json()["terminal_available"] is False

    create_term = await auth_client.post(
        f"/api/v1/workspaces/{sid}/terminal/sessions",
        json={"cols": 100, "rows": 30},
    )
    assert create_term.status_code == 503
    assert create_term.json()["detail"]["code"] == "EXECUTION_UNAVAILABLE"


def test_pty_session_ticket_replay_blocked_and_cross_tenant_denied(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ENABLE_SANDBOX_EXECUTION", "true")
    monkeypatch.setenv("SANDBOX_ALLOW_LOCAL", "true")
    from orion_api.config import get_settings

    get_settings.cache_clear()

    db_url = f"sqlite+aiosqlite:///{(tmp_path / 'pty_test.db').as_posix()}"
    portal_engine: list[tuple[AsyncEngine, async_sessionmaker[AsyncSession]]] = []

    app = create_app()

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        if not portal_engine:
            eng = create_async_engine(db_url, poolclass=NullPool)
            async with eng.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            portal_engine.append((eng, async_sessionmaker(eng, expire_on_commit=False)))
        _, session_maker = portal_engine[0]
        async with session_maker() as s:
            yield s

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            login_a = client.post(
                "/auth/login/dev",
                json={
                    "github_user_id": 9101,
                    "display_name": "IDE Owner",
                    "workspace_name": "IDE WS A",
                    "role": "admin",
                },
            )
            assert login_a.status_code == 200
            csrf_a = login_a.json()["csrf_token"]
            ws_a = login_a.json()["user"]["workspaces"][0]["workspace_id"]
            headers_a = {"X-CSRF-Token": csrf_a}

            sess_res = client.post(
                "/api/v1/sessions",
                json={"title": "PTY Isolation Session", "workspace_id": ws_a, "mode": "autonomous"},
                headers=headers_a,
            )
            assert sess_res.status_code == 201
            sid = sess_res.json()["id"]

            client.post(
                f"/api/v1/workspaces/{sid}/files/create",
                json={"path": "sub/marker.txt", "type": "file", "content": "marker\n"},
                headers=headers_a,
            )

            term_res = client.post(
                f"/api/v1/workspaces/{sid}/terminal/sessions",
                json={"cols": 100, "rows": 30},
                headers=headers_a,
            )
            assert term_res.status_code == 200, term_res.text
            tid = term_res.json()["terminal_id"]

            ticket_res = client.post(
                f"/api/v1/workspaces/{sid}/terminal/sessions/{tid}/ticket",
                headers=headers_a,
            )
            assert ticket_res.status_code == 200
            ticket = ticket_res.json()["ticket"]

            # Single-use ticket handshake & persistent interactive state (cd + pwd)
            with client.websocket_connect(f"/api/v1/workspaces/{sid}/terminal/ws?ticket={ticket}") as ws:
                first_frame = ws.receive_json()
                assert first_frame["type"] == "status"
                ws.send_json({"type": "resize", "cols": 132, "rows": 40})
                ws.send_json({"type": "input", "data": "cd sub\n"})
                ws.send_json({"type": "input", "data": "pwd\n"})
                collected = ""
                for _ in range(15):
                    msg = ws.receive_json()
                    if msg.get("type") == "output":
                        collected += str(msg.get("data", ""))
                    if "sub" in collected:
                        break
                assert "sub" in collected

            # Replaying the single-use ticket fails immediately
            with pytest.raises((WebSocketDisconnect, Exception)) as exc_info, client.websocket_connect(
                f"/api/v1/workspaces/{sid}/terminal/ws?ticket={ticket}"
            ):
                pass
            assert exc_info.value is not None

            # Separate client for tenant B so tenant A session cookie stays intact
            with TestClient(app) as client_b:
                login_b = client_b.post(
                    "/auth/login/dev",
                    json={
                        "github_user_id": 9102,
                        "display_name": "Other Tenant",
                        "workspace_name": "IDE WS B",
                        "role": "admin",
                    },
                )
                headers_b = {"X-CSRF-Token": login_b.json()["csrf_token"]}
                assert (
                    client_b.post(f"/api/v1/workspaces/{sid}/terminal/sessions/{tid}/ticket", headers=headers_b).status_code
                    in (403, 404)
                )
                assert (
                    client_b.delete(f"/api/v1/workspaces/{sid}/terminal/sessions/{tid}", headers=headers_b).status_code
                    in (403, 404)
                )
            assert (
                client.delete(f"/api/v1/workspaces/{sid}/terminal/sessions/{tid}", headers=headers_a).status_code
                == 200
            )
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_pty_cleanup_after_close(
    auth_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ENABLE_SANDBOX_EXECUTION", "true")
    monkeypatch.setenv("SANDBOX_ALLOW_LOCAL", "true")
    from orion_api.config import get_settings

    get_settings.cache_clear()
    sess_res = await auth_client.post("/api/v1/sessions", json={"title": "Cleanup Check", "mode": "autonomous"})
    sid = sess_res.json()["id"]
    term_res = await auth_client.post(f"/api/v1/workspaces/{sid}/terminal/sessions", json={"cols": 80, "rows": 24})
    assert term_res.status_code == 200
    tid = term_res.json()["terminal_id"]
    del_res = await auth_client.delete(f"/api/v1/workspaces/{sid}/terminal/sessions/{tid}")
    assert del_res.status_code == 200
    assert del_res.json()["closed"] is True
    await asyncio.sleep(0.05)


@pytest.mark.asyncio
async def test_sandbox_runtime_rehydration_after_restart_and_path_confinement(
    auth_client: AsyncClient,
    test_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ENABLE_SANDBOX_EXECUTION", "true")
    monkeypatch.setenv("SANDBOX_ALLOW_LOCAL", "true")
    from orion_api.config import get_settings
    from orion_api.services.sandbox_service import SandboxService, get_sandbox_service

    get_settings.cache_clear()

    sess_res = await auth_client.post(
        "/api/v1/sessions",
        json={"title": "Restart Rehydration Check", "mode": "autonomous"},
    )
    assert sess_res.status_code == 201
    sid = sess_res.json()["id"]

    init_res = await auth_client.post(f"/api/v1/workspaces/{sid}/runtime/init")
    assert init_res.status_code == 200
    assert (
        await auth_client.post(
            f"/api/v1/workspaces/{sid}/files/create",
            json={"path": "persisted.txt", "type": "file", "content": "survives-restart"},
        )
    ).status_code == 200

    # Simulate process restart by resetting in-memory SandboxService state
    svc = get_sandbox_service()
    svc._sessions.clear()
    svc._source_bindings.clear()
    svc.adapter.active_sandboxes.clear()

    tree_res = await auth_client.get(f"/api/v1/workspaces/{sid}/files")
    assert tree_res.status_code == 200
    assert any(node["path"] == "persisted.txt" for node in tree_res.json())

    content_res = await auth_client.get(f"/api/v1/workspaces/{sid}/files/content?path=persisted.txt")
    assert content_res.status_code == 200
    assert content_res.json()["content"] == "survives-restart"

    # Rehydration must reject paths escaping adapter base_dir
    fresh_svc = SandboxService(adapter=svc.adapter)
    outside = Path(svc.adapter.base_dir).parent / "sbx-escape"
    assert fresh_svc.rehydrate_runtime("s-escape", "sbx-escape", str(outside)) is False
    runtime_row = await test_session.scalar(
        select(SandboxRuntime).where(SandboxRuntime.session_id == sid)
    )
    assert runtime_row is not None
    assert runtime_row.runtime_type == "local_isolated"
