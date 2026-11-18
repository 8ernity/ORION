"""Unit tests for ORION security audit hardening remediation (OR-01 through OR-25)."""

import pytest
from httpx import AsyncClient
from orion_api.config import get_settings
from orion_api.logging import redact_string
from orion_api.routes.models import is_safe_provider_url
from orion_worker.github_broker import MockGitHubBroker
from orion_worker.sandbox import LocalIsolatedSandboxAdapter


# ---------------------------------------------------------------------------
# 1. OR-05: Dev Login Gate
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_dev_login_blocked_in_non_test_env(client: AsyncClient) -> None:
    """Dev login should be rejected with 403 when APP_ENV is not 'test'."""
    settings = get_settings()
    original_env = settings.app_env
    try:
        settings.app_env = "production"
        res = await client.post(
            "/auth/login/dev",
            json={"github_user_id": 9999, "display_name": "Attacker", "role": "admin"},
        )
        assert res.status_code == 403
        assert "dev_auth_disabled" in res.json().get("detail", "").lower()
    finally:
        settings.app_env = original_env


# ---------------------------------------------------------------------------
# 2. OR-06: CSRF Protection
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_csrf_middleware_blocks_missing_token(client: AsyncClient) -> None:
    """Mutating state with session cookie but missing X-CSRF-Token must be rejected with 403."""
    # Obtain cookies via test dev login
    login_res = await client.post(
        "/auth/login/dev",
        json={"github_user_id": 112233, "display_name": "CSRF Target", "role": "admin"},
    )
    assert login_res.status_code == 200
    session_cookie = login_res.cookies.get("orion_session")
    assert session_cookie is not None

    client.cookies.set("orion_session", session_cookie)
    # Try mutating request without X-CSRF-Token header
    res = await client.post(
        "/api/v1/sessions",
        json={"title": "Unauthorized Session"},
    )
    assert res.status_code == 403
    assert "csrf" in res.json().get("detail", "").lower()


@pytest.mark.asyncio
async def test_csrf_middleware_allows_matching_token(client: AsyncClient) -> None:
    """Mutating state with matching orion_csrf cookie and X-CSRF-Token header passes."""
    login_res = await client.post(
        "/auth/login/dev",
        json={"github_user_id": 112234, "display_name": "CSRF Valid", "role": "admin"},
    )
    assert login_res.status_code == 200
    csrf_token = login_res.cookies.get("orion_csrf")
    session_cookie = login_res.cookies.get("orion_session")
    assert csrf_token is not None
    assert session_cookie is not None

    client.cookies.set("orion_session", session_cookie)
    client.cookies.set("orion_csrf", csrf_token)

    # Test with valid CSRF header
    res = await client.post(
        "/api/v1/sessions",
        headers={"X-CSRF-Token": csrf_token},
        json={"title": "Valid CSRF Session"},
    )
    # The CSRF middleware allows the request through (not 403 CSRF error)
    assert res.status_code != 403


# ---------------------------------------------------------------------------
# 3. OR-10 & OR-12: SSRF Guardrails for Model Providers
# ---------------------------------------------------------------------------
def test_is_safe_provider_url(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify SSRF filter blocks private IPs, metadata endpoints, and non-HTTPS."""
    monkeypatch.setattr(
        "orion_api.routes.models.socket.getaddrinfo", lambda *args: [(2, 1, 6, "", ("8.8.8.8", 443))]
    )
    # Unsafe targets
    assert not is_safe_provider_url("http://localhost:8000", provider="openai", app_env="production")[0]
    assert not is_safe_provider_url("http://127.0.0.1:11434", provider="openai", app_env="production")[0]
    assert not is_safe_provider_url(
        "http://169.254.169.254/latest/meta-data", provider="openai", app_env="production"
    )[0]
    assert not is_safe_provider_url("http://10.0.0.1:5000", provider="openai", app_env="production")[0]
    assert not is_safe_provider_url("http://192.168.1.1", provider="openai", app_env="production")[0]
    assert not is_safe_provider_url("http://172.16.0.1", provider="openai", app_env="production")[0]
    assert not is_safe_provider_url("ftp://api.openai.com", provider="openai", app_env="production")[0]

    # Safe targets
    assert is_safe_provider_url("https://api.openai.com/v1", provider="openai", app_env="production")[0]
    assert is_safe_provider_url("https://api.groq.com/openai/v1", provider="groq", app_env="production")[0]
    assert is_safe_provider_url("https://openrouter.ai/api/v1", provider="openrouter", app_env="production")[
        0
    ]
    assert not is_safe_provider_url("", provider="openai", app_env="production")[0]


# ---------------------------------------------------------------------------
# 4. OR-01, OR-02 & OR-04: Sandbox Isolation & Egress Controls
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_sandbox_execution_gated_by_flag() -> None:
    """LocalIsolatedSandboxAdapter.exec must fail closed when enable_sandbox_execution is False in production."""
    settings = get_settings()
    original_env = settings.app_env
    original_gate = settings.enable_sandbox_execution
    adapter = LocalIsolatedSandboxAdapter()
    try:
        settings.app_env = "production"
        settings.enable_sandbox_execution = False

        sandbox_id = await adapter.create(
            run_id="test-gate-run", image_digest="sha256:test", limits={"timeout_seconds": 10}
        )

        with pytest.raises(PermissionError, match="SANDBOX_EXECUTION_DISABLED"):
            await adapter.exec(sandbox_id, argv=["echo", "test"])
    finally:
        settings.app_env = original_env
        settings.enable_sandbox_execution = original_gate
        if "sbx-test-gate-run" in adapter.active_sandboxes:
            await adapter.destroy("sbx-test-gate-run")


@pytest.mark.asyncio
async def test_sandbox_network_egress_denied() -> None:
    """Sandbox with deny_by_default egress mode must block network utilities."""
    settings = get_settings()
    original_gate = settings.enable_sandbox_execution
    original_egress = settings.sandbox_egress_mode
    adapter = LocalIsolatedSandboxAdapter()
    try:
        settings.enable_sandbox_execution = True
        settings.sandbox_egress_mode = "deny_by_default"

        sandbox_id = await adapter.create(
            run_id="test-egress-run",
            image_digest="sha256:test",
            limits={"timeout_seconds": 10},
        )

        with pytest.raises(PermissionError, match="Egress denied"):
            await adapter.exec(sandbox_id, argv=["curl", "https://evil.com"])
    finally:
        settings.enable_sandbox_execution = original_gate
        settings.sandbox_egress_mode = original_egress
        if "sbx-test-egress-run" in adapter.active_sandboxes:
            await adapter.destroy("sbx-test-egress-run")


# ---------------------------------------------------------------------------
# 5. OR-13 & OR-14: GitHub Broker Fail-Closed & Protected Branches
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_github_broker_blocks_writes_when_disabled() -> None:
    """GitHub broker must fail closed on write actions if enable_github_write_actions is False."""
    settings = get_settings()
    original_gate = settings.enable_github_write_actions
    try:
        settings.enable_github_write_actions = False

        broker = MockGitHubBroker()
        with pytest.raises(PermissionError, match="GITHUB_WRITE_ACTIONS_DISABLED"):
            await broker.create_task_branch("owner/repo", "task-branch", "base-sha")

        with pytest.raises(PermissionError, match="GITHUB_WRITE_ACTIONS_DISABLED"):
            await broker.commit_and_push_changes("owner/repo", "task-branch", "Commit message", {})

        with pytest.raises(PermissionError, match="GITHUB_WRITE_ACTIONS_DISABLED"):
            await broker.create_draft_pr("owner/repo", "Title", "Body", "head", "main")
    finally:
        settings.enable_github_write_actions = original_gate


@pytest.mark.asyncio
async def test_github_broker_blocks_writes_to_protected_branches() -> None:
    """GitHub broker must reject pushing or committing directly to protected branches."""
    settings = get_settings()
    original_gate = settings.enable_github_write_actions
    try:
        settings.enable_github_write_actions = True

        broker = MockGitHubBroker()
        for protected_branch in ["main", "master", "release", "prod"]:
            with pytest.raises(PermissionError, match="Protected branch write prohibited"):
                await broker.commit_and_push_changes("owner/repo", protected_branch, "Disallowed commit", {})
    finally:
        settings.enable_github_write_actions = original_gate


# ---------------------------------------------------------------------------
# 6. OR-24: Secret Redaction
# ---------------------------------------------------------------------------
def test_secret_redaction_patterns() -> None:
    """Verify that sensitive patterns (GitHub PAT, Groq, Google AI, Bearer) are redacted."""
    raw_text = (
        "Logs: github_pat_11AAAAAAA_0123456789abcdef0123456789abcdef and "
        "gsk_0123456789abcdef0123456789abcdef0123456789abcdef01 and "
        "AIzaSyD0123456789abcdef0123456789abcde and "
        "Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.token"
    )
    redacted = redact_string(raw_text)
    assert "github_pat_" not in redacted
    assert "gsk_" not in redacted
    assert "AIzaSy" not in redacted
    assert "[REDACTED]" in redacted
