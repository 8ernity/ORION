"""ASGI regressions with a fixture GitHub transport; these are not live GitHub evidence."""

import base64
import hashlib
import io
import json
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
from orion_api.db.models import Installation, Repository, Session, User, Workspace, WorkspaceMember
from orion_api.services import sandbox_service
from orion_api.services.repository_source import RepositorySourceError
from orion_api.services.sandbox_service import SandboxService
from orion_orchestrator.agent_runtime import AgentExecutionRuntime
from orion_orchestrator.providers.base import ModelResponse, ToolCall
from orion_orchestrator.providers.registry import ProviderRegistry
from orion_worker.sandbox import LocalIsolatedSandboxAdapter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

SHA = "b" * 40
FILES = {"src/main.py": b"def greet(name):\n    return 'Hello ' + name\n", "README.md": b"# Private fixture\n"}
BLOBS = {path: hashlib.sha1(f"blob {len(data)}\0".encode() + data, usedforsecurity=False).hexdigest() for path, data in FILES.items()}


@pytest.fixture
def github(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> dict[str, Any]:
    state: dict[str, Any] = {"requests": [], "download_status": 200, "source_status": 200, "branch_sha": SHA}
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    settings = get_settings()
    monkeypatch.setattr(settings, "github_app_id", "1")
    monkeypatch.setattr(settings, "github_app_private_key", pem)
    monkeypatch.setattr(settings, "github_private_key_path", None)
    key_path = tmp_path / "app.pem"
    key_path.write_text(pem)
    state["key_path"] = str(key_path)
    archive = io.BytesIO()
    with tarfile.open(fileobj=archive, mode="w:gz") as tar:
        for path, data in FILES.items():
            member = tarfile.TarInfo(f"owner-private-{SHA}/{path}")
            member.size = len(data)
            tar.addfile(member, io.BytesIO(data))

    def respond(request: httpx.Request) -> httpx.Response:
        state["requests"].append(str(request.url))
        if request.url.path == "/app/installations/777/access_tokens":
            assert request.headers["authorization"].startswith("Bearer ey")
            assert json.loads(request.content) == {"repository_ids": [123], "permissions": {"contents": "read"}}
            return httpx.Response(201, json={"token": "fixture-installation-token"})
        assert request.headers.get("authorization") == "Bearer fixture-installation-token"
        if state["source_status"] != 200:
            return httpx.Response(state["source_status"], json={"message": "Not Found"})
        if request.url.path in ("/repos/owner/private", "/repos/owner/private/"):
            return httpx.Response(200, json={"id": 123, "private": True})
        if "/commits/" in request.url.path:
            ref = request.url.path.rsplit("/", 1)[-1]
            return httpx.Response(200, json={"sha": state["branch_sha"] if ref == "main" else ref})
        if "/git/trees/" in request.url.path:
            if state.get("large_tree"):
                subtree_sha = "d" * 40
                if request.url.path.endswith(SHA):
                    if "recursive" in request.url.params:
                        return httpx.Response(200, json={"truncated": True, "tree": []})
                    return httpx.Response(200, json={"tree": [
                        {"type": "tree", "mode": "040000", "sha": subtree_sha, "path": "src"},
                    ]})
                assert request.url.path.endswith(subtree_sha)
                if state.get("subtree_unavailable"):
                    return httpx.Response(503)
                return httpx.Response(200, json={"tree": [
                    {"type": "blob", "mode": "100644", "sha": BLOBS["src/main.py"], "path": "main.py"}
                ]})
            return httpx.Response(200, json={"truncated": False, "tree": [
                {"path": path, "type": "blob", "mode": "100644", "size": len(data), "sha": BLOBS[path]}
                for path, data in FILES.items()
            ]})
        if "/git/blobs/" in request.url.path:
            blob_sha = request.url.path.rsplit("/", 1)[-1]
            data = next(data for path, data in FILES.items() if BLOBS[path] == blob_sha)
            return httpx.Response(200, json={"encoding": "base64", "size": len(data), "content": base64.b64encode(data).decode()})
        if "/tarball/" in request.url.path:
            return httpx.Response(state["download_status"], content=archive.getvalue())
        raise AssertionError(f"Unexpected provider request: {request.url.path}")

    original = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda *a, **kw: original(*a, **{**kw, "transport": httpx.MockTransport(respond)}))
    service = SandboxService(LocalIsolatedSandboxAdapter(tmp_path / "sandboxes"))
    monkeypatch.setattr(sandbox_service, "_service_instance", service)
    state["sandbox"] = service
    return state


@pytest_asyncio.fixture
async def repo(auth_client: httpx.AsyncClient, test_session: AsyncSession) -> Repository:
    user = await test_session.scalar(select(User).where(User.github_user_id == 12345678))
    assert user is not None
    workspace = Workspace(id=str(uuid4()), name="Second workspace")
    test_session.add(workspace)
    await test_session.flush()
    installation = Installation(id=str(uuid4()), workspace_id=workspace.id, github_installation_id=777,
                                active=True, verified_at=datetime.utcnow())
    test_session.add_all([installation, WorkspaceMember(user_id=user.id, workspace_id=workspace.id, role="owner")])
    await test_session.flush()
    repository = Repository(id=str(uuid4()), workspace_id=workspace.id, installation_id=installation.id,
                            github_repo_id=123, full_name="owner/private", default_branch="main", is_private=True, enabled=True)
    test_session.add(repository)
    await test_session.commit()
    return repository


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> None:
    class SourceReader:
        name = "fixture"

        async def complete(self, **kwargs: Any) -> ModelResponse:
            messages = kwargs["messages"]
            if messages[-1]["role"] != "tool":
                return ModelResponse(content="Reading source", provider="fixture", model="fixture",
                    tool_calls=[ToolCall(id="read", name="github_read_file", arguments={"path": "src/main.py"})])
            assert "def greet" in messages[-1]["content"]
            return ModelResponse(content="`src/main.py` implements greeting with string concatenation. No vulnerability was established in this file.", provider="fixture", model="fixture")

        def discover_models(self) -> list[str]:
            return ["fixture"]

    async def runtime(*args: Any) -> AgentExecutionRuntime:
        registry = ProviderRegistry()
        registry.register(SourceReader())  # type: ignore[arg-type]
        result = AgentExecutionRuntime(registry=registry)
        result._has_active_provider_keys = lambda: True  # type: ignore[method-assign]
        result._resolve_provider_and_model = lambda *a: ("fixture", "fixture", [])  # type: ignore[method-assign]
        return result

    monkeypatch.setattr("orion_api.routes.sessions._workspace_runtime", runtime)


async def create(client: httpx.AsyncClient, repo: Repository, **kwargs: Any) -> httpx.Response:
    return await client.post("/api/v1/sessions", json={"repo_id": repo.id, "workspace_id": repo.workspace_id, "mode": "read_only", **kwargs})


@pytest.mark.asyncio
async def test_new_session_uses_repository_workspace_and_pins_source(
    auth_client: httpx.AsyncClient, repo: Repository, github: dict[str, Any], test_session: AsyncSession
) -> None:
    response = await create(auth_client, repo)
    assert response.status_code == 201, response.text
    data = response.json()
    assert data["workspace_id"] == repo.workspace_id
    assert data["repo_id"] == repo.id
    assert data["pinned_commit_sha"] == SHA
    assert data["sandbox_id"] is None
    stored = await test_session.get(Session, data["id"])
    assert stored is not None
    assert stored.pinned_commit_sha == SHA


@pytest.mark.asyncio
async def test_truncated_tree_reads_pinned_subtree_and_propagates_failure(auth_client, repo, github):
    github["large_tree"] = True
    session = await create(auth_client, repo)
    assert session.status_code == 201, session.text
    path = f"/api/v1/sessions/{session.json()['id']}/source/content"
    params = {"path": "src/main.py"}
    result = await auth_client.get(path, params=params)
    assert result.status_code == 200
    assert result.json()["blob_sha"] == BLOBS["src/main.py"]
    github["subtree_unavailable"] = True
    failure = await auth_client.get(path, params=params)
    assert failure.status_code == 502
    assert failure.json()["detail"]["github_status"] == 503


@pytest.mark.asyncio
async def test_repository_workspace_is_inferred_for_legacy_client(
    auth_client: httpx.AsyncClient, repo: Repository, github: dict[str, Any]
) -> None:
    response = await auth_client.post("/api/v1/sessions", json={"repo_id": repo.id, "mode": "read_only"})
    assert response.status_code == 201
    assert response.json()["workspace_id"] == repo.workspace_id


@pytest.mark.asyncio
async def test_wrong_workspace_and_inactive_installation_are_rejected(
    auth_client: httpx.AsyncClient, repo: Repository, github: dict[str, Any], test_session: AsyncSession
) -> None:
    me = (await auth_client.get("/api/v1/auth/me")).json()
    other = next(w["workspace_id"] for w in me["workspaces"] if w["workspace_id"] != repo.workspace_id)
    assert (await create(auth_client, repo, workspace_id=other)).status_code == 403
    installation = await test_session.get(Installation, repo.installation_id)
    assert installation is not None
    installation.active = False
    await test_session.commit()
    assert (await create(auth_client, repo)).status_code == 403
    assert not github["requests"]


@pytest.mark.asyncio
async def test_direct_private_reads_and_followup_keep_original_commit(
    auth_client: httpx.AsyncClient, repo: Repository, github: dict[str, Any], model: None
) -> None:
    response = await create(auth_client, repo, initial_prompt="Explain src/main.py")
    assert response.status_code == 201, response.text
    session = response.json()
    github["branch_sha"] = "c" * 40
    result = await auth_client.post(f"/api/v1/sessions/{session['id']}/messages", json={"content": "Explain it again"})
    assert result.status_code == 201, result.text
    evidence = result.json()["verification_json"]
    assert evidence["source"]["pinned_sha"] == SHA
    assert evidence["source"]["files_accessed"][0]["path"] == "src/main.py"
    assert evidence["tests_status"] == "not_run"
    assert not any("/tarball/" in url for url in github["requests"])
    assert not github["sandbox"]._sessions
    assert "fixture-installation-token" not in result.text


@pytest.mark.asyncio
async def test_source_file_endpoints_enforce_membership_and_paths(
    auth_client: httpx.AsyncClient, client: httpx.AsyncClient, repo: Repository, github: dict[str, Any], test_session: AsyncSession
) -> None:
    session = (await create(auth_client, repo)).json()
    url = f"/api/v1/sessions/{session['id']}/source"
    response = await auth_client.get(url + "/content", params={"path": "src/main.py"})
    assert response.status_code == 200
    assert response.json()["content"] == FILES["src/main.py"].decode()
    assert (await auth_client.get(url + "/content", params={"path": "../secret"})).status_code == 400
    user = await test_session.scalar(select(User).where(User.github_user_id == 12345678))
    assert user is not None
    membership = await test_session.scalar(select(WorkspaceMember).where(WorkspaceMember.user_id == user.id, WorkspaceMember.workspace_id == repo.workspace_id))
    assert membership is not None
    await test_session.delete(membership)
    await test_session.commit()
    assert (await auth_client.get(url + "/tree")).status_code == 403


@pytest.mark.asyncio
async def test_key_file_configuration_uses_shared_installation_broker(
    auth_client: httpx.AsyncClient, repo: Repository, github: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "github_app_private_key", None)
    monkeypatch.setattr(get_settings(), "github_private_key_path", github["key_path"])
    response = await create(auth_client, repo)
    assert response.status_code == 201, response.text
    assert any("/app/installations/777/access_tokens" in url for url in github["requests"])


@pytest.mark.asyncio
async def test_restart_restores_real_files_at_pinned_commit(
    auth_client: httpx.AsyncClient, repo: Repository, github: dict[str, Any], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    session = (await create(auth_client, repo)).json()
    files_url = f"/api/v1/workspaces/{session['id']}/files"
    initial_files = await auth_client.get(files_url)
    assert initial_files.status_code == 200, initial_files.text
    first_sandbox = github["sandbox"]._sessions[session["id"]]
    github["branch_sha"] = "c" * 40
    # Warm restart with persisted disk runtime re-attaches existing sandbox at pinned SHA
    restarted = SandboxService(LocalIsolatedSandboxAdapter(tmp_path / "sandboxes"))
    monkeypatch.setattr(sandbox_service, "_service_instance", restarted)
    response = await auth_client.get(files_url + "/content", params={"path": "src/main.py"})
    assert response.status_code == 200, response.text
    assert response.json()["content"] == FILES["src/main.py"].decode()
    assert restarted._sessions[session["id"]] == first_sandbox
    assert (tmp_path / "sandboxes" / first_sandbox / "src" / "main.py").exists()

    # Cold restart after ephemeral disk wipe re-checkouts at pinned SHA (never branch tip c*40)
    await github["sandbox"].adapter.destroy(first_sandbox)
    cold_restarted = SandboxService(LocalIsolatedSandboxAdapter(tmp_path / "sandboxes"))
    monkeypatch.setattr(sandbox_service, "_service_instance", cold_restarted)
    cold_response = await auth_client.get(files_url + "/content", params={"path": "src/main.py"})
    assert cold_response.status_code == 200, cold_response.text
    assert cold_response.json()["content"] == FILES["src/main.py"].decode()
    assert cold_restarted._sessions[session["id"]] != first_sandbox
    assert all(SHA in url for url in github["requests"] if "/tarball/" in url)


@pytest.mark.asyncio
async def test_failed_download_returns_error_without_placeholder(
    auth_client: httpx.AsyncClient, repo: Repository, github: dict[str, Any], model: None
) -> None:
    session = (await create(auth_client, repo)).json()
    github["download_status"] = 403
    response = await auth_client.post(f"/api/v1/sessions/{session['id']}/messages", json={"content": "Audit vulnerabilities"})
    assert response.status_code == 502, response.text
    assert response.json()["detail"]["code"] == "REPOSITORY_SNAPSHOT_FAILED"
    assert "GitHub HTTP 403" in response.text
    assert not github["sandbox"]._sessions
    assert (await auth_client.get(f"/api/v1/sessions/{session['id']}/messages")).json() == []


@pytest.mark.asyncio
async def test_revoked_github_access_blocks_followup(
    auth_client: httpx.AsyncClient, repo: Repository, github: dict[str, Any], model: None
) -> None:
    session = (await create(auth_client, repo)).json()
    github["source_status"] = 404
    response = await auth_client.post(f"/api/v1/sessions/{session['id']}/messages", json={"content": "Explain code"})
    assert response.status_code == 502
    assert response.json()["detail"]["github_status"] == 404


@pytest.mark.asyncio
async def test_runtime_rejects_unverified_repository_context(github: dict[str, Any]) -> None:
    with pytest.raises(RepositorySourceError, match="verified"):
        await AgentExecutionRuntime().run_turn("unverified", "Audit source", repo_context={"repo_id": "other", "full_name": "owner/private"})


@pytest.mark.asyncio
async def test_premature_final_model_still_gets_real_source_and_scan(auth_client, repo, github, monkeypatch):
    observed = []
    class PrematureFinal:
        name = "fixture"
        async def complete(self, **kwargs):
            observed.append(kwargs["messages"])
            return ModelResponse(content="Potential issues require review of `src/main.py`; no tests were executed.", provider="fixture", model="fixture")
        def discover_models(self):
            return ["fixture"]
    async def runtime(*args):
        registry = ProviderRegistry()
        registry.register(PrematureFinal())
        result = AgentExecutionRuntime(registry=registry)
        result._has_active_provider_keys = lambda: True
        result._resolve_provider_and_model = lambda *a: ("fixture", "fixture", [])
        return result
    monkeypatch.setattr("orion_api.routes.sessions._workspace_runtime", runtime)
    session = (await create(auth_client, repo)).json()
    url = f"/api/v1/sessions/{session['id']}/messages"
    response = await auth_client.post(url, json={"content": "Find vulnerabilities"})
    assert response.status_code == 201, response.text
    evidence = response.json()["verification_json"]
    assert evidence["source"]["files_accessed"][0]["path"] == "src/main.py"
    assert "src/main.py" in evidence["security_scan"]["coverage"]["files_scanned"]
    assert any("def greet" in m.get("content", "") for m in observed[0])
    assert evidence["tests_status"] == "not_run"
    followup = await auth_client.post(url, json={"content": "Explain that again"})
    assert followup.status_code == 201, followup.text
    assert followup.json()["verification_json"]["security_scan"]["coverage"]["files_scanned"]
    assert any("def greet" in m.get("content", "") for m in observed[1])


@pytest.mark.asyncio
async def test_repository_analysis_without_provider_fails_explicitly(auth_client, repo, github, monkeypatch):
    from orion_api.services.repository_source import RepositorySource
    async with __import__("contextlib").AsyncExitStack():
        # Reuse the authorized source fixture without any live provider call.
        from types import SimpleNamespace
        installation = SimpleNamespace(active=True, verified_at=datetime.utcnow(), suspended_at=None, id=repo.installation_id, workspace_id=repo.workspace_id, github_installation_id=777)
        source = RepositorySource(repo, installation)
        await source.pin()
        runtime = AgentExecutionRuntime()
        monkeypatch.setattr(runtime, "_has_active_provider_keys", lambda: False)
        with pytest.raises(RepositorySourceError) as exc:
            await runtime.run_turn("no-provider", "Explain code", mode="read_only", repository_source=source)
        assert exc.value.detail["code"] == "MODEL_PROVIDER_UNAVAILABLE"
