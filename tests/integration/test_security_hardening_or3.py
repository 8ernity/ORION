"""Security regression tests for the ORION v3 trust-boundary fixes (OR3-01..OR3-22).

These tests exercise the boundaries that previously trusted request data or
process-global state: installation ownership, tenant-scoped provider credentials,
durable run leases, outbox compare-and-set delivery, archive limits, sandbox image
pinning, webhook consent, exact-SHA repair, and retrievable evidence.
"""

from __future__ import annotations

import hashlib
import io
import tarfile
from datetime import datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from httpx import AsyncClient
from orion_api.auth.crypto import encrypt_token
from orion_api.db.models import (
    Artifact,
    GitHubAccountConnection,
    Installation,
    InstallationSetupState,
    OutboxEvent,
    ProviderCredential,
    Repository,
    Run,
    RunLease,
    Task,
    User,
    Workspace,
    WorkspaceMember,
)
from orion_api.leases import acquire_run_lease, release_run_lease
from orion_api.outbox import dispatch_pending_outbox_events
from orion_api.services.provider_credentials import load_workspace_provider_credentials
from orion_contracts.models import RunStatus, UserRole, WorkflowType
from orion_worker.repo_checkout import RepositoryCheckoutError, _safe_extract
from orion_worker.sandbox import SandboxExecutionError, validate_runner_image_digest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


async def _current_user(session: AsyncSession) -> User:
    return (await session.execute(select(User).where(User.github_user_id == 12345678))).scalar_one()


async def _first_workspace(session: AsyncSession, user: User) -> Workspace:
    stmt = (
        select(Workspace)
        .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
        .where(WorkspaceMember.user_id == user.id)
    )
    workspace = (await session.execute(stmt)).scalars().first()
    assert workspace is not None
    return workspace


async def _seed_repo(
    session: AsyncSession,
    *,
    workspace_id: str,
    installation_id: str,
    enable_monitoring: bool = True,
    enable_repair: bool = True,
    allowed_workflows: list[str] | None = None,
) -> Repository:
    repo = Repository(
        id=str(uuid4()),
        workspace_id=workspace_id,
        installation_id=installation_id,
        github_repo_id=int(uuid4().int % 10**9),
        full_name=f"tenant/{uuid4().hex[:8]}",
        enabled=True,
        enable_monitoring=enable_monitoring,
        enable_diagnosis=True,
        enable_repair=enable_repair,
        allowed_workflows_json=allowed_workflows,
    )
    session.add(repo)
    await session.commit()
    return repo


# ---------------------------------------------------------------------------
# OR3-01/02: installation ownership and single-use setup state
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_installation_bind_requires_github_proof_and_is_single_use(
    auth_client: AsyncClient,
    test_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = await _current_user(test_session)
    workspace = Workspace(id=str(uuid4()), name="Bind Workspace")
    test_session.add(workspace)
    test_session.add(WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role=UserRole.ADMIN.value))
    test_session.add(
        GitHubAccountConnection(
            id=str(uuid4()),
            user_id=user.id,
            github_user_id=user.github_user_id,
            github_username="test-engineer",
            access_token_encrypted=encrypt_token("ghu_test_user_token"),
            scope="repo",
        )
    )
    setup = InstallationSetupState(
        id=str(uuid4()),
        state="setup-state-single-use",
        user_id=user.id,
        workspace_id=workspace.id,
        expires_at=datetime.utcnow() + timedelta(minutes=10),
    )
    test_session.add(setup)
    await test_session.commit()

    async def fake_fetch(user_token: str, installation_id: int) -> dict[str, Any]:
        assert user_token == "ghu_test_user_token"
        return {
            "user_login": "test-engineer",
            "github_user_id": user.github_user_id,
            "installation": {
                "id": installation_id,
                "account": {"login": "acme", "type": "Organization"},
                "permissions": {"contents": "write"},
            },
            "repositories": [],
        }

    monkeypatch.setattr("orion_api.routes.github_auth._fetch_installation_with_user_token", fake_fetch)

    res = await auth_client.post(
        "/api/v1/github/installations/424242/bind",
        json={"setup_state": "setup-state-single-use"},
    )
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "bound"

    inst = (
        await test_session.execute(select(Installation).where(Installation.github_installation_id == 424242))
    ).scalar_one()
    assert inst.workspace_id == workspace.id
    assert inst.verified_at is not None
    assert inst.verified_by_user_id == user.id
    assert inst.installation_owner == "acme"

    # Replaying the same setup state must never bind a second installation.
    replay = await auth_client.post(
        "/api/v1/github/installations/424242/bind",
        json={"setup_state": "setup-state-single-use"},
    )
    assert replay.status_code == 409
    assert "REPLAYED" in replay.json()["detail"]


@pytest.mark.asyncio
async def test_installation_bind_rejects_installation_the_user_cannot_access(
    auth_client: AsyncClient,
    test_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from fastapi import HTTPException

    user = await _current_user(test_session)
    workspace = Workspace(id=str(uuid4()), name="Foreign Installation Workspace")
    test_session.add(workspace)
    test_session.add(WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role=UserRole.ADMIN.value))
    test_session.add(
        GitHubAccountConnection(
            id=str(uuid4()),
            user_id=user.id,
            github_user_id=user.github_user_id,
            github_username="test-engineer",
            access_token_encrypted=encrypt_token("ghu_test_user_token"),
            scope="repo",
        )
    )
    test_session.add(
        InstallationSetupState(
            id=str(uuid4()),
            state="setup-state-unowned",
            user_id=user.id,
            workspace_id=workspace.id,
            expires_at=datetime.utcnow() + timedelta(minutes=10),
        )
    )
    await test_session.commit()

    async def deny(user_token: str, installation_id: int) -> dict[str, Any]:
        raise HTTPException(status_code=403, detail="INSTALLATION_NOT_OWNED")

    monkeypatch.setattr("orion_api.routes.github_auth._fetch_installation_with_user_token", deny)

    res = await auth_client.post(
        "/api/v1/github/installations/999001/bind",
        json={"setup_state": "setup-state-unowned"},
    )
    assert res.status_code == 403
    assert (
        await test_session.execute(select(Installation).where(Installation.github_installation_id == 999001))
    ).scalar_one_or_none() is None


@pytest.mark.asyncio
async def test_desktop_installation_callback_binds_without_browser_auth_and_non_desktop_requires_auth(
    auth_client: AsyncClient,
    client: AsyncClient,
    test_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = await _current_user(test_session)
    workspace = Workspace(id=str(uuid4()), name="Desktop Install Workspace")
    test_session.add(workspace)
    test_session.add(WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role=UserRole.ADMIN.value))
    test_session.add(
        GitHubAccountConnection(
            id=str(uuid4()),
            user_id=user.id,
            github_user_id=user.github_user_id,
            github_username="test-engineer",
            access_token_encrypted=encrypt_token("ghu_test_user_token"),
            scope="repo",
        )
    )
    await test_session.commit()

    started = await auth_client.post(
        "/api/v1/github/installations/start",
        json={"workspace_id": workspace.id, "desktop": True},
    )
    assert started.status_code == 200, started.text
    desktop_state = started.json()["state"]
    assert desktop_state.startswith("desktop_")

    # Simulate external browser callbacks without desktop cookies/auth headers.
    client.cookies.clear()
    client.headers.pop("X-CSRF-Token", None)
    client.headers.pop("Authorization", None)

    # Non-desktop states must still reject unauthenticated callbacks with 401.
    unauth_web = await client.get(
        "/api/v1/github/installations/callback",
        params={"installation_id": 515151, "state": "regular-web-state", "setup_action": "install"},
    )
    assert unauth_web.status_code == 401

    async def fake_fetch(user_token: str, installation_id: int) -> dict[str, Any]:
        assert user_token == "ghu_test_user_token"
        return {
            "user_login": "test-engineer",
            "github_user_id": user.github_user_id,
            "installation": {
                "id": installation_id,
                "account": {"login": "test-engineer", "type": "User"},
                "permissions": {"contents": "write"},
            },
            "repositories": [],
        }

    async def fake_auth_install(self: Any, inst_id: int) -> str:
        return "ghs_test"

    async def fake_list_repos(self: Any) -> list[dict[str, Any]]:
        return []

    monkeypatch.setattr("orion_api.routes.github_auth._fetch_installation_with_user_token", fake_fetch)
    monkeypatch.setattr("orion_worker.github_broker.RealGitHubBroker.authenticate_as_installation", fake_auth_install)
    monkeypatch.setattr("orion_worker.github_broker.RealGitHubBroker.list_repositories", fake_list_repos)

    # Desktop callback runs in external browser without ORION cookies/Bearer token.
    res = await client.get(
        "/api/v1/github/installations/callback",
        params={"installation_id": 515151, "state": desktop_state, "setup_action": "install", "redirect": "true"},
        headers={"Accept": "text/html"},
    )
    assert res.status_code == 200, res.text
    assert "GitHub App Installed" in res.text
    inst = (
        await test_session.execute(select(Installation).where(Installation.github_installation_id == 515151))
    ).scalar_one_or_none()
    assert inst is not None
    assert inst.workspace_id == workspace.id


@pytest.mark.asyncio
async def test_sync_owned_installations_binds_existing_and_skips_foreign_workspace(
    auth_client: AsyncClient,
    test_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = await _current_user(test_session)
    my_ws = Workspace(id=str(uuid4()), name="My Sync Workspace")
    other_ws = Workspace(id=str(uuid4()), name="Foreign Workspace")
    test_session.add_all([my_ws, other_ws])
    test_session.add(WorkspaceMember(workspace_id=my_ws.id, user_id=user.id, role=UserRole.ADMIN.value))
    test_session.add(
        GitHubAccountConnection(
            id=str(uuid4()),
            user_id=user.id,
            github_user_id=user.github_user_id,
            github_username="test-engineer",
            access_token_encrypted=encrypt_token("ghu_test_user_token"),
            scope="repo",
        )
    )
    foreign_inst = Installation(
        id=str(uuid4()),
        workspace_id=other_ws.id,
        github_installation_id=777001,
        active=True,
        verified_at=datetime.utcnow(),
    )
    test_session.add(foreign_inst)
    await test_session.commit()

    async def fake_user_and_list(client: Any, headers: dict[str, str]) -> list[dict[str, Any]]:
        return [
            {"id": 777001, "account": {"login": "other", "type": "User"}},
            {"id": 777002, "account": {"login": "test-engineer", "type": "User"}},
        ]

    class FakeResp:
        def __init__(self, status_code: int, payload: dict[str, Any]) -> None:
            self.status_code = status_code
            self._payload = payload

        def json(self) -> dict[str, Any]:
            return self._payload

    async def fake_httpx_get(self: Any, url: str, **kwargs: Any) -> FakeResp:
        return FakeResp(200, {"id": user.github_user_id, "login": "test-engineer"})

    async def fake_fetch(user_token: str, installation_id: int) -> dict[str, Any]:
        assert installation_id == 777002
        return {
            "user_login": "test-engineer",
            "github_user_id": user.github_user_id,
            "installation": {
                "id": installation_id,
                "account": {"login": "test-engineer", "type": "User"},
                "permissions": {"contents": "write"},
            },
            "repositories": [],
        }

    async def fake_auth_install(self: Any, inst_id: int) -> str:
        return "ghs_test"

    async def fake_list_repos(self: Any) -> list[dict[str, Any]]:
        return []

    monkeypatch.setattr("orion_api.routes.github_auth._list_accessible_app_installations", fake_user_and_list)
    monkeypatch.setattr("httpx.AsyncClient.get", fake_httpx_get)
    monkeypatch.setattr("orion_api.routes.github_auth._fetch_installation_with_user_token", fake_fetch)
    monkeypatch.setattr("orion_worker.github_broker.RealGitHubBroker.authenticate_as_installation", fake_auth_install)
    monkeypatch.setattr("orion_worker.github_broker.RealGitHubBroker.list_repositories", fake_list_repos)

    res = await auth_client.post(
        "/api/v1/github/installations/sync-owned",
        json={"workspace_id": my_ws.id},
    )
    assert res.status_code == 200, res.text
    assert res.json()["bound_installations"] == 1
    bound = (
        await test_session.execute(select(Installation).where(Installation.github_installation_id == 777002))
    ).scalar_one_or_none()
    assert bound is not None
    assert bound.workspace_id == my_ws.id
    # Foreign installation remains isolated in its original workspace.
    await test_session.refresh(foreign_inst)
    assert foreign_inst.workspace_id == other_ws.id


# ---------------------------------------------------------------------------
# OR3-03/04: webhook consent, allowlists, verified installations, exact SHA
# ---------------------------------------------------------------------------


def _sig(secret: str, body: bytes) -> str:
    import hmac

    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


async def _post_webhook(
    client: AsyncClient,
    payload: dict[str, Any],
    event: str,
) -> Any:
    import json

    from orion_api.config import get_settings

    raw = json.dumps(payload).encode()
    return await client.post(
        "/webhooks/github",
        content=raw,
        headers={
            "Content-Type": "application/json",
            "X-Hub-Signature-256": _sig(get_settings().github_webhook_secret, raw),
            "X-GitHub-Delivery": str(uuid4()),
            "X-GitHub-Event": event,
        },
    )


async def _seed_installation(
    session: AsyncSession,
    workspace_id: str,
    *,
    verified: bool = True,
    active: bool = True,
) -> Installation:
    inst = Installation(
        id=str(uuid4()),
        workspace_id=workspace_id,
        github_installation_id=int(uuid4().int % 10**9),
        active=active,
        verified_at=datetime.utcnow() if verified else None,
    )
    session.add(inst)
    await session.commit()
    return inst


@pytest.mark.asyncio
async def test_webhook_ignores_unverified_installation(
    client: AsyncClient, test_session: AsyncSession
) -> None:
    workspace = Workspace(id=str(uuid4()), name="Unverified Installation WS")
    test_session.add(workspace)
    await test_session.flush()
    inst = await _seed_installation(test_session, workspace.id, verified=False)
    repo = await _seed_repo(test_session, workspace_id=workspace.id, installation_id=inst.id)

    res = await _post_webhook(
        client,
        {
            "action": "completed",
            "installation": {"id": inst.github_installation_id},
            "repository": {"id": repo.github_repo_id, "full_name": repo.full_name},
            "workflow_run": {
                "id": 101,
                "name": "CI",
                "head_sha": "a" * 40,
                "head_branch": "main",
                "conclusion": "failure",
            },
        },
        "workflow_run",
    )
    assert res.status_code == 202
    assert res.json()["task_id"] is None
    assert "ownership-verified" in res.json()["reason"]


@pytest.mark.asyncio
async def test_webhook_issue_workflow_requires_explicit_opt_in(
    client: AsyncClient, test_session: AsyncSession
) -> None:
    workspace = Workspace(id=str(uuid4()), name="No Opt-In WS")
    test_session.add(workspace)
    await test_session.flush()
    inst = await _seed_installation(test_session, workspace.id)
    repo = await _seed_repo(
        test_session, workspace_id=workspace.id, installation_id=inst.id, allowed_workflows=[]
    )

    res = await _post_webhook(
        client,
        {
            "action": "opened",
            "installation": {"id": inst.github_installation_id},
            "repository": {"id": repo.github_repo_id, "full_name": repo.full_name},
            "issue": {"number": 7, "title": "Bug"},
        },
        "issues",
    )
    assert res.status_code == 202
    assert res.json()["task_id"] is None
    assert "explicit repository opt-in" in res.json()["reason"]


@pytest.mark.asyncio
async def test_webhook_issue_workflow_creates_task_when_opted_in(
    client: AsyncClient, test_session: AsyncSession
) -> None:
    workspace = Workspace(id=str(uuid4()), name="Opt-In WS")
    test_session.add(workspace)
    await test_session.flush()
    inst = await _seed_installation(test_session, workspace.id)
    repo = await _seed_repo(
        test_session,
        workspace_id=workspace.id,
        installation_id=inst.id,
        allowed_workflows=["ISSUE_TO_PR"],
    )

    res = await _post_webhook(
        client,
        {
            "action": "opened",
            "installation": {"id": inst.github_installation_id},
            "repository": {"id": repo.github_repo_id, "full_name": repo.full_name},
            "issue": {"number": 8, "title": "Fix build"},
        },
        "issues",
    )
    assert res.status_code == 202
    assert res.json()["task_id"] is not None


@pytest.mark.asyncio
async def test_webhook_rejects_invalid_ci_sha(client: AsyncClient, test_session: AsyncSession) -> None:
    workspace = Workspace(id=str(uuid4()), name="Invalid SHA WS")
    test_session.add(workspace)
    await test_session.flush()
    inst = await _seed_installation(test_session, workspace.id)
    repo = await _seed_repo(test_session, workspace_id=workspace.id, installation_id=inst.id)

    res = await _post_webhook(
        client,
        {
            "action": "completed",
            "installation": {"id": inst.github_installation_id},
            "repository": {"id": repo.github_repo_id, "full_name": repo.full_name},
            "workflow_run": {
                "id": 102,
                "name": "CI",
                "head_sha": "0" * 40,
                "head_branch": "main",
                "conclusion": "failure",
            },
        },
        "workflow_run",
    )
    assert res.status_code == 202
    assert res.json()["task_id"] is None


# ---------------------------------------------------------------------------
# OR3-05/06: outbox compare-and-set claims
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_outbox_unknown_event_is_not_acknowledged(
    test_session: AsyncSession,
) -> None:
    event = OutboxEvent(
        id=str(uuid4()),
        event_type="unknown.event",
        aggregate_type="task",
        aggregate_id="x",
        payload_json={},
        status="PENDING",
    )
    test_session.add(event)
    await test_session.commit()

    async def ack(event_type: str, payload: dict[str, Any]) -> None:
        return None

    dispatched = await dispatch_pending_outbox_events(test_session, broker_callable=ack)
    assert dispatched == 0
    await test_session.refresh(event)
    assert event.status == "PENDING"
    assert "UNKNOWN_OUTBOX_EVENT" in (event.error or "")


@pytest.mark.asyncio
async def test_outbox_does_not_ack_after_losing_claim(
    test_session: AsyncSession,
) -> None:
    event = OutboxEvent(
        id=str(uuid4()),
        event_type="task.dispatched",
        aggregate_type="task",
        aggregate_id="x",
        payload_json={},
        status="PENDING",
    )
    test_session.add(event)
    await test_session.commit()

    async def stealing_broker(event_type: str, payload: dict[str, Any]) -> None:
        from sqlalchemy import update

        await test_session.execute(
            update(OutboxEvent).where(OutboxEvent.id == event.id).values(locked_by="intruder")
        )
        await test_session.commit()

    dispatched = await dispatch_pending_outbox_events(test_session, broker_callable=stealing_broker)
    assert dispatched == 0
    await test_session.refresh(event)
    assert event.status == "PROCESSING"
    assert event.locked_by == "intruder"


# ---------------------------------------------------------------------------
# OR3-07/08: durable run leases
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_run_lease_prevents_duplicate_execution(test_session: AsyncSession) -> None:
    workspace = Workspace(id=str(uuid4()), name="Lease WS")
    test_session.add(workspace)
    await test_session.flush()
    inst = await _seed_installation(test_session, workspace.id)
    repo = await _seed_repo(test_session, workspace_id=workspace.id, installation_id=inst.id)
    task_id = str(uuid4())
    run_id = str(uuid4())
    task = Task(
        id=task_id,
        workspace_id=workspace.id,
        repo_id=repo.id,
        workflow_type=WorkflowType.CI_REPAIR.value,
        source_kind="workflow_run",
        semantic_key=str(uuid4()),
        objective="lease test",
        status=RunStatus.QUEUED.value,
    )
    test_session.add(task)
    await test_session.flush()
    run = Run(
        id=run_id,
        task_id=task_id,
        attempt=1,
        status=RunStatus.PLANNING.value,
        base_commit_sha="a" * 40,
    )
    test_session.add(run)
    await test_session.commit()

    assert (
        await acquire_run_lease(test_session, task_id=task_id, run_id=run_id, attempt=1, owner="worker-a")
        is True
    )
    assert (
        await acquire_run_lease(test_session, task_id=task_id, run_id=run_id, attempt=1, owner="worker-b")
        is False
    )
    assert (
        await release_run_lease(test_session, task_id=task_id, run_id=run_id, attempt=1, owner="worker-a")
        is True
    )
    assert (
        await acquire_run_lease(test_session, task_id=task_id, run_id=run_id, attempt=1, owner="worker-b")
        is True
    )
    leases = (await test_session.execute(select(RunLease))).scalars().all()
    assert len(leases) == 1


# ---------------------------------------------------------------------------
# OR3-09/10: archive limits and sandbox image pinning
# ---------------------------------------------------------------------------


def test_safe_extract_rejects_link_members(tmp_path: Any) -> None:
    archive_path = tmp_path / "links.tar"
    with tarfile.open(archive_path, "w") as archive:
        info = tarfile.TarInfo("escape")
        info.type = tarfile.SYMTYPE
        info.linkname = "/etc/passwd"
        archive.addfile(info)

    with tarfile.open(archive_path) as archive, pytest.raises(RepositoryCheckoutError, match="link member"):
        _safe_extract(archive, tmp_path / "out")


def test_safe_extract_rejects_excessive_member_count(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    archive_path = tmp_path / "many.tar"
    with tarfile.open(archive_path, "w") as archive:
        for index in range(3):
            data = b"x"
            info = tarfile.TarInfo(f"file-{index}.txt")
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))

    monkeypatch.setattr("orion_worker.repo_checkout.MAX_ARCHIVE_MEMBERS", 1)
    with tarfile.open(archive_path) as archive, pytest.raises(RepositoryCheckoutError, match="limit"):
        _safe_extract(archive, tmp_path / "out")


def test_runner_image_digest_must_be_content_addressed() -> None:
    with pytest.raises(SandboxExecutionError, match="SANDBOX_IMAGE_NOT_PINNED"):
        validate_runner_image_digest("sha256:dummy")
    with pytest.raises(SandboxExecutionError, match="SANDBOX_IMAGE_NOT_PINNED"):
        validate_runner_image_digest("ghcr.io/orion/runner:latest")
    pinned = "ghcr.io/orion/runner@sha256:" + "a" * 64
    assert validate_runner_image_digest(pinned) == pinned


# ---------------------------------------------------------------------------
# OR3-11: provider credentials are tenant-scoped
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_provider_credentials_are_workspace_scoped(
    test_session: AsyncSession,
) -> None:
    workspace_a = Workspace(id=str(uuid4()), name="Tenant A")
    workspace_b = Workspace(id=str(uuid4()), name="Tenant B")
    test_session.add_all([workspace_a, workspace_b])
    await test_session.flush()
    test_session.add_all(
        [
            ProviderCredential(
                id=str(uuid4()),
                workspace_id=workspace_a.id,
                provider="openai",
                encrypted_key=encrypt_token("sk-tenant-a"),
            ),
            ProviderCredential(
                id=str(uuid4()),
                workspace_id=workspace_b.id,
                provider="openai",
                encrypted_key=encrypt_token("sk-tenant-b"),
            ),
        ]
    )
    await test_session.commit()

    creds_a = await load_workspace_provider_credentials(test_session, workspace_a.id)
    creds_b = await load_workspace_provider_credentials(test_session, workspace_b.id)
    assert [c.api_key for c in creds_a] == ["sk-tenant-a"]
    assert [c.api_key for c in creds_b] == ["sk-tenant-b"]


# ---------------------------------------------------------------------------
# OR3-12/13: manual repair consent and exact-SHA enforcement
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_manual_repair_rejects_non_numeric_run_id(
    auth_client: AsyncClient,
    test_session: AsyncSession,
) -> None:
    user = await _current_user(test_session)
    workspace = await _first_workspace(test_session, user)
    inst = await _seed_installation(test_session, workspace.id)
    repo = await _seed_repo(test_session, workspace_id=workspace.id, installation_id=inst.id)

    res = await auth_client.post(f"/api/v1/repos/{repo.id}/ci-runs/not-a-number/repair", json={})
    assert res.status_code == 400
    assert "INVALID_RUN_ID" in res.json()["detail"]


@pytest.mark.asyncio
async def test_manual_repair_rejects_client_supplied_sha_mismatch(
    auth_client: AsyncClient,
    test_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = await _current_user(test_session)
    workspace = await _first_workspace(test_session, user)
    inst = await _seed_installation(test_session, workspace.id)
    repo = await _seed_repo(test_session, workspace_id=workspace.id, installation_id=inst.id)

    class FakeBroker:
        async def get_workflow_run(self, repo_full_name: str, run_id: int) -> dict[str, Any]:
            return {
                "id": run_id,
                "name": "CI",
                "conclusion": "failure",
                "head_sha": "a" * 40,
                "head_branch": "main",
                "repository": {"full_name": repo_full_name},
            }

    async def fake_broker(db: AsyncSession, repository: Repository) -> Any:
        return FakeBroker()

    monkeypatch.setattr("orion_api.routes.ci_runs._authorized_installation_broker", fake_broker)

    res = await auth_client.post(
        f"/api/v1/repos/{repo.id}/ci-runs/12345/repair",
        json={"head_sha": "b" * 40},
    )
    assert res.status_code == 400
    assert "SHA_MISMATCH" in res.json()["detail"]


# ---------------------------------------------------------------------------
# OR3-14: evidence is retrievable and integrity-checked
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_evidence_artifact_content_is_retrievable_and_verified(
    auth_client: AsyncClient,
    test_session: AsyncSession,
) -> None:
    user = await _current_user(test_session)
    workspace = await _first_workspace(test_session, user)
    inst = await _seed_installation(test_session, workspace.id)
    repo = await _seed_repo(test_session, workspace_id=workspace.id, installation_id=inst.id)
    task = Task(
        id=str(uuid4()),
        workspace_id=workspace.id,
        repo_id=repo.id,
        workflow_type=WorkflowType.CI_REPAIR.value,
        source_kind="workflow_run",
        semantic_key=str(uuid4()),
        objective="evidence test",
        status=RunStatus.SUCCEEDED.value,
    )
    test_session.add(task)
    await test_session.flush()
    run = Run(
        id=str(uuid4()),
        task_id=task.id,
        attempt=1,
        status=RunStatus.SUCCEEDED.value,
        base_commit_sha="a" * 40,
    )
    test_session.add(run)
    await test_session.flush()
    content = "pytest output: 12 passed"
    artifact = Artifact(
        id=str(uuid4()),
        workspace_id=workspace.id,
        repo_id=repo.id,
        run_id=run.id,
        kind="CHECK_LOG",
        storage_key="evidence/test.log",
        sha256=hashlib.sha256(content.encode()).hexdigest(),
        content_encrypted=encrypt_token(content),
    )
    test_session.add(artifact)
    await test_session.commit()

    res = await auth_client.get(f"/api/v1/tasks/{task.id}/artifacts/{artifact.id}")
    assert res.status_code == 200, res.text
    assert res.json()["content"] == content

    # A tampered hash must not be presented as authentic evidence.
    artifact.sha256 = "f" * 64
    await test_session.commit()
    tampered = await auth_client.get(f"/api/v1/tasks/{task.id}/artifacts/{artifact.id}")
    assert tampered.status_code == 409
    assert "ARTIFACT_INTEGRITY_FAILURE" in tampered.json()["detail"]


@pytest.mark.asyncio
async def test_list_repo_ci_runs_preserves_iso_timestamp(
    auth_client: AsyncClient,
    test_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verifies that CI runs monitoring parses and returns exact ISO timestamps from GitHub."""
    user = await _current_user(test_session)
    workspace = await _first_workspace(test_session, user)
    inst = await _seed_installation(test_session, workspace.id)
    repo = await _seed_repo(test_session, workspace_id=workspace.id, installation_id=inst.id)

    expected_iso = "2026-05-15T10:30:00Z"

    class FakeBroker:
        async def get_workflow_runs(self, repo_full_name: str) -> list[dict[str, Any]]:
            return [
                {
                    "id": 889911,
                    "name": "CI / Test Suite",
                    "status": "completed",
                    "conclusion": "success",
                    "head_sha": "c" * 40,
                    "created_at": expected_iso,
                    "html_url": "https://github.com/example/repo/actions/runs/889911",
                }
            ]

    async def fake_broker(db: AsyncSession, repository: Repository) -> Any:
        return FakeBroker()

    monkeypatch.setattr("orion_api.routes.ci_runs._authorized_installation_broker", fake_broker)

    res = await auth_client.get(f"/api/v1/repos/{repo.id}/ci-runs")
    assert res.status_code == 200, res.text
    runs = res.json()
    assert len(runs) == 1
    assert runs[0]["github_run_id"] == 889911
    assert "2026-05-15" in runs[0]["created_at"]


@pytest.mark.asyncio
async def test_list_repo_ci_runs_raises_502_on_broker_failure(
    auth_client: AsyncClient,
    test_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verifies that broker failures are not masked as empty lists, raising 502 Bad Gateway."""
    user = await _current_user(test_session)
    workspace = await _first_workspace(test_session, user)
    inst = await _seed_installation(test_session, workspace.id)
    repo = await _seed_repo(test_session, workspace_id=workspace.id, installation_id=inst.id)

    class FailingBroker:
        async def get_workflow_runs(self, repo_full_name: str) -> list[dict[str, Any]]:
            raise RuntimeError("GitHub API rate limit exceeded (HTTP 429)")

    async def fake_broker(db: AsyncSession, repository: Repository) -> Any:
        return FailingBroker()

    monkeypatch.setattr("orion_api.routes.ci_runs._authorized_installation_broker", fake_broker)

    res = await auth_client.get(f"/api/v1/repos/{repo.id}/ci-runs")
    assert res.status_code == 502
    assert "GITHUB_ACTIONS_UNAVAILABLE" in res.json()["detail"]
