"""Integration tests for Chat-driven vulnerability fixing, workflow/lockfile fixes, and inline Draft PR approval."""

from __future__ import annotations

import base64
import hashlib
import io
import tarfile
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import pytest
import pytest_asyncio
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from orion_api.config import get_settings
from orion_api.db.models import (
    AuditEvent,
    Installation,
    Repository,
    User,
    Workspace,
    WorkspaceMember,
    WorkspacePreference,
)
from orion_api.services import sandbox_service
from orion_api.services.sandbox_service import SandboxService
from orion_orchestrator.agent_runtime import AgentExecutionRuntime
from orion_orchestrator.providers.base import ModelResponse, ToolCall
from orion_orchestrator.providers.registry import ProviderRegistry
from orion_worker.sandbox import LocalIsolatedSandboxAdapter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

SHA = "c" * 40
WORKFLOW_BEFORE = (
    b"name: CI\n"
    b"on: [push]\n"
    b"jobs:\n"
    b"  build:\n"
    b"    runs-on: ubuntu-latest\n"
    b"    steps:\n"
    b"      - uses: actions/checkout@v4\n"
)
WORKFLOW_FIXED = (
    "name: CI\n"
    "on: [push]\n"
    "jobs:\n"
    "  build:\n"
    "    runs-on: ubuntu-latest\n"
    "    steps:\n"
    "      - uses: actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683\n"
)
REPO_FILES = {
    ".github/workflows/ci.yml": WORKFLOW_BEFORE,
    "src/app.py": b"def ok():\n    return True\n",
}
BLOBS = {
    path: hashlib.sha1(f"blob {len(data)}\0".encode() + data, usedforsecurity=False).hexdigest()
    for path, data in REPO_FILES.items()
}


@pytest.fixture
def github_fixture(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    state: dict[str, Any] = {"requests": []}
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()
    settings = get_settings()
    monkeypatch.setattr(settings, "github_app_id", "1")
    monkeypatch.setattr(settings, "github_app_private_key", pem)
    monkeypatch.setattr(settings, "github_private_key_path", None)
    monkeypatch.setattr(settings, "enable_github_write_actions", True)

    archive = io.BytesIO()
    with tarfile.open(fileobj=archive, mode="w:gz") as tar:
        for path, data in REPO_FILES.items():
            member = tarfile.TarInfo(f"owner-cyclonet-{SHA}/{path}")
            member.size = len(data)
            tar.addfile(member, io.BytesIO(data))

    def respond(request: httpx.Request) -> httpx.Response:
        state["requests"].append(str(request.url))
        if request.url.path == "/app/installations/888/access_tokens":
            return httpx.Response(201, json={"token": "fixture-inst-token"})
        if request.url.path in ("/repos/8ernity/CycloNet", "/repos/8ernity/CycloNet/"):
            return httpx.Response(200, json={"id": 456, "private": False})
        if "/commits/" in request.url.path:
            ref = request.url.path.rsplit("/", 1)[-1]
            return httpx.Response(200, json={"sha": SHA if ref == "main" else ref})
        if "/git/trees/" in request.url.path:
            return httpx.Response(
                200,
                json={
                    "truncated": False,
                    "tree": [
                        {
                            "path": path,
                            "type": "blob",
                            "mode": "100644",
                            "size": len(data),
                            "sha": BLOBS[path],
                        }
                        for path, data in REPO_FILES.items()
                    ],
                },
            )
        if "/git/blobs/" in request.url.path:
            blob_sha = request.url.path.rsplit("/", 1)[-1]
            data = next(data for path, data in REPO_FILES.items() if BLOBS[path] == blob_sha)
            return httpx.Response(
                200, json={"encoding": "base64", "size": len(data), "content": base64.b64encode(data).decode()}
            )
        if "/tarball/" in request.url.path:
            return httpx.Response(200, content=archive.getvalue())
        raise AssertionError(f"Unexpected HTTP call: {request.url.path}")

    original = httpx.AsyncClient
    monkeypatch.setattr(
        "httpx.AsyncClient",
        lambda *args, **kwargs: original(
            transport=httpx.MockTransport(respond), base_url=kwargs.get("base_url", "")
        ),
    )
    return state


@pytest_asyncio.fixture
async def cyclonet_repo(
    auth_client: httpx.AsyncClient,
    test_session: AsyncSession,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Repository:
    monkeypatch.setattr(sandbox_service, "_service_instance", SandboxService(LocalIsolatedSandboxAdapter(tmp_path / "sbx")))
    user = await test_session.scalar(select(User))
    assert user is not None
    ws = Workspace(id=f"ws-{uuid4().hex[:8]}", name="Cyclo WS")
    test_session.add(ws)
    await test_session.flush()
    test_session.add(WorkspaceMember(workspace_id=ws.id, user_id=user.id, role="owner"))
    inst = Installation(
        workspace_id=ws.id,
        github_installation_id=888,
        installation_owner="8ernity",
        account_type="User",
        permissions_json={"contents": "write", "pull_requests": "write"},
        active=True,
        verified_at=datetime.utcnow(),
    )
    test_session.add(inst)
    await test_session.flush()
    # Intentionally disabled per-repo toggles: Workspace Settings governs Chat fixes & Draft PRs.
    repo = Repository(
        workspace_id=ws.id,
        installation_id=inst.id,
        github_repo_id=456,
        full_name="8ernity/CycloNet",
        default_branch="main",
        is_private=False,
        enabled=False,
        enable_monitoring=False,
        enable_repair=False,
        enable_draft_pr=False,
    )
    test_session.add(repo)
    await test_session.commit()
    return repo


@pytest.mark.asyncio
async def test_chat_fixes_workflow_and_approves_draft_pr_without_per_repo_toggles(
    auth_client: httpx.AsyncClient,
    test_session: AsyncSession,
    cyclonet_repo: Repository,
    github_fixture: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    call_step = {"n": 0}

    class FixWorkflowProvider:
        name = "fixture"

        async def complete(self, **kwargs: Any) -> ModelResponse:
            call_step["n"] += 1
            n = call_step["n"]
            if n == 1:
                return ModelResponse(
                    content="Fixing unpinned workflow and verifying.",
                    provider="fixture",
                    model="fixture",
                    tool_calls=[
                        ToolCall(
                            id="tc-1",
                            name="write_file",
                            arguments={"path": ".github/workflows/ci.yml", "content": WORKFLOW_FIXED},
                        ),
                        ToolCall(id="tc-2", name="security_scan", arguments={}),
                        ToolCall(
                            id="tc-3",
                            name="prepare_draft_pr",
                            arguments={
                                "title": "security(ci): pin actions/checkout SHA",
                                "body": "Pinned actions/checkout to full commit SHA.",
                                "branch_name": "orion/fix-ci-pin",
                            },
                        ),
                    ],
                )
            return ModelResponse(
                content="Pinned `actions/checkout` in `.github/workflows/ci.yml` and prepared a Draft PR for your approval.",
                provider="fixture",
                model="fixture",
            )

        def discover_models(self) -> list[str]:
            return ["fixture"]

    async def runtime_factory(*_args: Any) -> AgentExecutionRuntime:
        reg = ProviderRegistry()
        reg.register(FixWorkflowProvider())
        rt = AgentExecutionRuntime(registry=reg)
        rt._has_active_provider_keys = lambda: True  # type: ignore[method-assign]
        rt._resolve_provider_and_model = lambda *_a: ("fixture", "fixture", [])  # type: ignore[method-assign]
        return rt

    monkeypatch.setattr("orion_api.routes.sessions._workspace_runtime", runtime_factory)

    session_res = await auth_client.post(
        "/api/v1/sessions",
        json={"repo_id": cyclonet_repo.id, "mode": "interactive"},
    )
    assert session_res.status_code == 201, session_res.text
    session_id = session_res.json()["id"]

    msg_res = await auth_client.post(
        f"/api/v1/sessions/{session_id}/messages",
        json={"content": "Fix vulnerabilities in CycloNet including workflows and prepare a Draft PR"},
    )
    assert msg_res.status_code == 201, msg_res.text
    msg_data = msg_res.json()
    verification = msg_data["verification_json"]
    assert "draft_pr_payload_encrypted" not in verification
    proposal = verification["draft_pr_proposal"]
    assert proposal["status"] == "pending_approval"
    assert proposal["repo_full_name"] == "8ernity/CycloNet"
    assert proposal["head_branch"] == "orion/fix-ci-pin"
    assert proposal["files"] == [{"path": ".github/workflows/ci.yml", "status": "M"}]
    assert "11bd71901bbe5b1630ceea73d27597364c9af683" in proposal["diff_preview"]
    # Post-fix scan should confirm unpinned action finding disappeared.
    assert not any("actions/checkout@v4" in f["title"] for f in verification["security_scan"]["findings"])

    broker_calls: list[tuple[str, Any]] = []

    class FakeBroker:
        async def create_task_branch(self, repo_full_name: str, branch_name: str, base_sha: str) -> str:
            broker_calls.append(("branch", (repo_full_name, branch_name, base_sha)))
            return branch_name

        async def commit_and_push_changes(
            self,
            repo_full_name: str,
            branch_name: str,
            commit_message: str,
            changed_files: dict[str, str],
            deleted_files: list[str] | None = None,
        ) -> str:
            broker_calls.append(("push", (repo_full_name, branch_name, changed_files, deleted_files)))
            return "d" * 40

        async def create_draft_pr(
            self,
            repo_full_name: str,
            title: str,
            body: str,
            head_branch: str,
            base_branch: str = "main",
        ) -> dict[str, Any]:
            broker_calls.append(("pr", (repo_full_name, title, head_branch, base_branch)))
            return {
                "number": 42,
                "html_url": "https://github.com/8ernity/CycloNet/pull/42",
                "draft": True,
            }

    monkeypatch.setattr("orion_api.routes.sessions._create_github_broker", lambda _inst_id: FakeBroker())

    approve_res = await auth_client.post(
        f"/api/v1/sessions/{session_id}/messages/{msg_data['id']}/draft-pr",
        json={"decision": "approve"},
    )
    assert approve_res.status_code == 200, approve_res.text
    approved_prop = approve_res.json()["verification_json"]["draft_pr_proposal"]
    assert approved_prop["status"] == "opened"
    assert approved_prop["pr_number"] == 42
    assert approved_prop["pr_url"] == "https://github.com/8ernity/CycloNet/pull/42"
    assert broker_calls[0][0] == "branch"
    assert broker_calls[1][0] == "push"
    assert broker_calls[1][1][2][".github/workflows/ci.yml"].replace("\r\n", "\n") == WORKFLOW_FIXED
    assert broker_calls[2][0] == "pr"

    # Second decision must fail idempotently with 409.
    replay_res = await auth_client.post(
        f"/api/v1/sessions/{session_id}/messages/{msg_data['id']}/draft-pr",
        json={"decision": "approve"},
    )
    assert replay_res.status_code == 409

    audit = await test_session.scalar(
        select(AuditEvent).where(AuditEvent.action == "chat.draft_pr.opened")
    )
    assert audit is not None


@pytest.mark.asyncio
async def test_chat_draft_pr_reject_and_workspace_permission_gate(
    auth_client: httpx.AsyncClient,
    test_session: AsyncSession,
    cyclonet_repo: Repository,
    github_fixture: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    call_step = {"n": 0}

    class PatchAndPropose:
        name = "fixture"

        async def complete(self, **kwargs: Any) -> ModelResponse:
            call_step["n"] += 1
            if call_step["n"] == 1:
                return ModelResponse(
                    content="Applying fix and preparing proposal.",
                    provider="fixture",
                    model="fixture",
                    tool_calls=[
                        ToolCall(
                            id="tc-1",
                            name="write_file",
                            arguments={"path": "src/app.py", "content": "def ok():\n    return 'patched'\n"},
                        ),
                        # .env must ALWAYS remain prohibited even with chat fix permission.
                        ToolCall(
                            id="tc-env",
                            name="write_file",
                            arguments={"path": ".env", "content": "SECRET=1"},
                        ),
                    ],
                )
            return ModelResponse(content="Patched `src/app.py` and prepared Draft PR.", provider="fixture", model="fixture")

        def discover_models(self) -> list[str]:
            return ["fixture"]

    async def runtime_factory(*_args: Any) -> AgentExecutionRuntime:
        reg = ProviderRegistry()
        reg.register(PatchAndPropose())
        rt = AgentExecutionRuntime(registry=reg)
        rt._has_active_provider_keys = lambda: True  # type: ignore[method-assign]
        rt._resolve_provider_and_model = lambda *_a: ("fixture", "fixture", [])  # type: ignore[method-assign]
        return rt

    monkeypatch.setattr("orion_api.routes.sessions._workspace_runtime", runtime_factory)

    session_res = await auth_client.post("/api/v1/sessions", json={"repo_id": cyclonet_repo.id, "mode": "interactive"})
    session_id = session_res.json()["id"]

    # Auto-prepare Draft PR kicks in when prompt asks to create a Draft PR even if LLM only called write_file.
    msg_res = await auth_client.post(
        f"/api/v1/sessions/{session_id}/messages",
        json={"content": "Fix src/app.py and create a Draft PR"},
    )
    assert msg_res.status_code == 201, msg_res.text
    msg_data = msg_res.json()
    calls = msg_data["tool_call_json"]["calls"]
    env_call = next(c for c in calls if c.get("tool") == "write_file" and c.get("arguments", {}).get("path") == ".env")
    assert env_call["status"] == "blocked"
    assert env_call["error"] == "ProhibitedPath"
    assert msg_data["verification_json"]["draft_pr_proposal"]["status"] == "pending_approval"

    # Disable allow_chat_draft_prs in workspace settings and verify approval is blocked with 403.
    test_session.add(
        WorkspacePreference(
            workspace_id=cyclonet_repo.workspace_id,
            preferences_json={"agent": {"allow_chat_draft_prs": False}},
            version=1,
        )
    )
    await test_session.commit()

    blocked_res = await auth_client.post(
        f"/api/v1/sessions/{session_id}/messages/{msg_data['id']}/draft-pr",
        json={"decision": "approve"},
    )
    assert blocked_res.status_code == 403

    reject_res = await auth_client.post(
        f"/api/v1/sessions/{session_id}/messages/{msg_data['id']}/draft-pr",
        json={"decision": "reject"},
    )
    assert reject_res.status_code == 200
    assert reject_res.json()["verification_json"]["draft_pr_proposal"]["status"] == "rejected"


@pytest.mark.asyncio
async def test_fix_lockfile_tool_runs_npm_audit_fix_in_sandbox(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sbx_svc = SandboxService(LocalIsolatedSandboxAdapter(tmp_path / "sbx"))
    sbx_id = await sbx_svc.ensure_session_sandbox("sess-lockfile")
    root = sbx_svc.get_sandbox_root(sbx_id)
    (root / "frontend").mkdir(parents=True, exist_ok=True)
    (root / "frontend" / "package-lock.json").write_text('{"name":"web"}\n', encoding="utf-8")

    monkeypatch.setattr("orion_orchestrator.agent_runtime.shutil.which", lambda name: "/usr/bin/npm" if name == "npm" else None)
    recorded_exec: list[tuple[list[str], str]] = []

    async def fake_exec(sandbox_id: str, argv: list[str], cwd: str = "", timeout_s: int = 120) -> dict[str, Any]:
        recorded_exec.append((argv, cwd))
        return {"exit_code": 0, "stdout": "fixed 1 vulnerability", "stderr": ""}

    monkeypatch.setattr(sbx_svc.adapter, "exec", fake_exec)

    rt = AgentExecutionRuntime(sandbox_service=sbx_svc)
    out_blocked, meta_blocked = await rt.execute_tool(
        sbx_id, "fix_lockfile_vulnerabilities", {"directory": "frontend"}, allow_lockfile_fixes=False
    )
    assert meta_blocked["status"] == "blocked"
    assert "disabled" in out_blocked.lower()

    out_ok, meta_ok = await rt.execute_tool(
        sbx_id, "fix_lockfile_vulnerabilities", {"directory": "frontend"}, allow_lockfile_fixes=True
    )
    assert meta_ok["status"] == "ok"
    assert recorded_exec == [(["npm", "audit", "fix", "--package-lock-only"], "frontend")]
    assert "fixed 1 vulnerability" in out_ok
