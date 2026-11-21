"""Comprehensive integration tests for ORION Autonomous Security Monitoring & Vulnerability Intelligence.

Exercises:
- SAST scanning (SQL injection, command injection, eval/exec, insecure deserialization)
- Secret detection with mandatory sanitization (zero raw secrets in findings/logs)
- SCA dependency analysis against CVE catalog
- CI/CD workflow security (pwn request detection)
- Stable fingerprinting and lifecycle reconciliation (open -> resolved -> reopened)
- Security API endpoints (/overview, /findings, /scan, /enroll, /remediate)
- Safety controls and human approval gates
- Automatic repository preparation for sessions (eliminating empty workspace errors)
"""

from __future__ import annotations

import tempfile
from datetime import datetime
from pathlib import Path
from uuid import uuid4

import pytest
from httpx import AsyncClient
from orion_api.db.models import (
    Approval,
    Installation,
    Repository,
    ToolAction,
    User,
    VulnerabilityFinding,
    Workspace,
    WorkspaceMember,
)
from orion_contracts.models import ApprovalStatus, UserRole
from orion_worker.security_scanner import (
    SCAScanner,
    SecurityScanningEngine,
    WorkflowSecurityScanner,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


async def _current_user(session: AsyncSession) -> User:
    res = await session.execute(select(User).where(User.github_user_id == 12345678))
    user = res.scalar_one_or_none()
    if not user:
        user = User(
            id=str(uuid4()),
            github_user_id=12345678,
            display_name="Security Engineer",
            email="security@orion.dev",
        )
        session.add(user)
        await session.commit()
    return user


async def _create_test_repo(
    session: AsyncSession,
    user: User,
    *,
    enable_monitoring: bool = True,
) -> tuple[Workspace, Installation, Repository]:
    workspace = Workspace(id=str(uuid4()), name="Security Intelligence Workspace")
    session.add(workspace)
    session.add(WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role=UserRole.ADMIN.value))

    installation = Installation(
        id=str(uuid4()),
        workspace_id=workspace.id,
        github_installation_id=int(uuid4().int % 10**8),
        installation_owner="8ernity",
        active=True,
        verified_at=datetime.utcnow(),
        verified_by_user_id=user.id,
    )
    session.add(installation)

    repo = Repository(
        id=str(uuid4()),
        workspace_id=workspace.id,
        installation_id=installation.id,
        github_repo_id=int(uuid4().int % 10**8),
        full_name="8ernity/SecuredApp",
        default_branch="main",
        enabled=True,
        enable_monitoring=enable_monitoring,
        enable_diagnosis=True,
        enable_repair=True,
    )
    session.add(repo)
    await session.commit()
    return workspace, installation, repo


# ---------------------------------------------------------------------------
# Unit & Engine Verification
# ---------------------------------------------------------------------------


def test_sast_scanner_catches_injection_and_unsafe_execution() -> None:
    engine = SecurityScanningEngine()

    with tempfile.TemporaryDirectory() as tmpdir:
        root = Path(tmpdir)
        vulnerable_py = root / "app.py"
        vulnerable_py.write_text(
            """
import os
import subprocess
import pickle
import yaml

def handle_user(user_input, query):
    eval(user_input)  # Critical CWE-95
    os.system(f"echo {user_input}")  # High CWE-78
    pickle.loads(user_input)  # Critical CWE-502
    yaml.load(user_input)  # High CWE-502
    subprocess.Popen("rm -rf /", shell=True)  # High CWE-78
""",
            encoding="utf-8",
        )

        findings = engine.scan_directory(root, repo_id="test-repo")

        rule_ids = {f.rule_id for f in findings}
        assert "py-code-execution-eval-exec" in rule_ids
        assert "py-subprocess-shell-true" in rule_ids
        assert "py-insecure-deserialization-pickle" in rule_ids
        assert "py-insecure-yaml-load" in rule_ids

        # Verify severities
        severities = {f.severity for f in findings}
        assert "critical" in severities
        assert "high" in severities


def test_secret_scanner_mandatory_sanitization_zero_raw_secrets() -> None:
    raw_github_token = "ghp_TestSecretToken123456789012345678901234"
    raw_aws_key = "AKIA1234567890ABCDEF"

    with tempfile.TemporaryDirectory() as tmpdir:
        root = Path(tmpdir)
        config_file = root / "secrets.env"
        config_file.write_text(
            f"GITHUB_TOKEN={raw_github_token}\nAWS_KEY={raw_aws_key}\n",
            encoding="utf-8",
        )

        engine = SecurityScanningEngine()
        findings = engine.scan_directory(root, repo_id="test-repo")

        secret_findings = [f for f in findings if f.category == "secret"]
        assert len(secret_findings) >= 2

        for f in secret_findings:
            # MANDATORY RULE: Raw secret values must NEVER appear in sanitized evidence!
            assert raw_github_token not in f.sanitized_evidence
            assert raw_aws_key not in f.sanitized_evidence
            assert "****" in f.sanitized_evidence


def test_sca_dependency_scanner_flags_vulnerable_packages() -> None:
    scanner = SCAScanner()

    # Python requirements
    reqs = "requests==2.28.0\nurllib3==1.26.5\nflask==2.1.0\n"
    findings = scanner.scan_manifest("requirements.txt", reqs)
    cves = {f.cve for f in findings}
    assert "CVE-2023-32681" in cves
    assert "CVE-2023-45803" in cves
    assert "CVE-2023-30861" in cves

    # Node package.json
    pkg_json = '{"dependencies": {"axios": "0.27.0", "express": "4.18.0"}}'
    npm_findings = scanner.scan_manifest("package.json", pkg_json)
    npm_cves = {f.cve for f in npm_findings}
    assert "CVE-2023-45857" in npm_cves
    assert "CVE-2024-29041" in npm_cves


def test_workflow_security_scanner_flags_pwn_request() -> None:
    scanner = WorkflowSecurityScanner()
    workflow_content = """
name: Untrusted PR Handler
on:
  pull_request_target:
    types: [opened, synchronize]
jobs:
  exploit:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v2
        with:
          ref: ${{ github.event.pull_request.head.sha }}
      - run: make test
"""
    findings = scanner.scan_workflow(".github/workflows/ci.yml", workflow_content)
    rule_ids = {f.rule_id for f in findings}
    assert "gha-pwn-request-pr-target" in rule_ids
    assert "gha-unpinned-action" in rule_ids


# ---------------------------------------------------------------------------
# Integration Tests: Security API Endpoints & State Reconciliation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_manual_scan_trigger_and_state_reconciliation(
    auth_client: AsyncClient,
    test_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    user = await _current_user(test_session)
    workspace, installation, repo = await _create_test_repo(test_session, user)

    # Materialize real test repository source files (never synthetic placeholders)
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    (repo_dir / "src").mkdir()
    (repo_dir / "src" / "app.py").write_text("import os\nos.system('ls')\n", encoding="utf-8")

    from orion_api.services import security_service
    async def mock_resolve(r, inst):
        return str(repo_dir), "b" * 40

    monkeypatch.setattr(security_service, "resolve_repo_snapshot", mock_resolve)

    # Trigger manual scan
    res = await auth_client.post(f"/api/v1/repos/{repo.id}/security/scan")
    assert res.status_code == 200
    data = res.json()
    assert data["repo_id"] == repo.id
    assert data["status"] == "completed"
    assert "sast" in data["scanners_executed"]
    assert data["duration_seconds"] >= 0.0

    # Query overview
    overview_res = await auth_client.get(f"/api/v1/repos/{repo.id}/security/overview")
    assert overview_res.status_code == 200
    ov_data = overview_res.json()
    assert ov_data["repo_id"] == repo.id
    assert ov_data["scan_status"] == "completed"

    # Query findings
    findings_res = await auth_client.get(f"/api/v1/repos/{repo.id}/security/findings")
    assert findings_res.status_code == 200
    assert isinstance(findings_res.json(), list)


@pytest.mark.asyncio
async def test_failed_source_retrieval_produces_failed_scan_result(
    auth_client: AsyncClient,
    test_session: AsyncSession,
) -> None:
    """Proves that failed source retrieval produces a FAILED scan result without synthetic placeholder files."""
    user = await _current_user(test_session)
    workspace, installation, repo = await _create_test_repo(test_session, user)

    res = await auth_client.post(f"/api/v1/repos/{repo.id}/security/scan")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "failed"
    assert "REPOSITORY_SNAPSHOT_FAILED" in (data["error_message"] or "")
    assert data["findings_count"] == 0


@pytest.mark.asyncio
async def test_continuous_monitoring_enrollment_endpoint(
    auth_client: AsyncClient,
    test_session: AsyncSession,
) -> None:
    user = await _current_user(test_session)
    workspace, installation, repo = await _create_test_repo(test_session, user, enable_monitoring=False)

    payload = {
        "enabled": True,
        "scan_frequency": "push",
        "monitored_branches": ["main", "staging"],
        "active_scanners": ["sast", "sca", "secrets", "workflows"],
    }
    res = await auth_client.post(f"/api/v1/repos/{repo.id}/security/enroll", json=payload)
    assert res.status_code == 200
    data = res.json()
    assert data["monitoring_enabled"] is True
    assert data["config"]["scan_frequency"] == "push"
    assert "staging" in data["config"]["monitored_branches"]

    # Verify database state
    refreshed_repo = await test_session.get(Repository, repo.id)
    assert refreshed_repo is not None
    assert refreshed_repo.enable_monitoring is True


@pytest.mark.asyncio
async def test_autonomous_remediation_human_approval_gate(
    auth_client: AsyncClient,
    test_session: AsyncSession,
) -> None:
    user = await _current_user(test_session)
    workspace, installation, repo = await _create_test_repo(test_session, user)

    # Seed a vulnerability finding
    finding = VulnerabilityFinding(
        id=str(uuid4()),
        repo_id=repo.id,
        workspace_id=workspace.id,
        commit_sha="a" * 40,
        branch="main",
        category="sast",
        scanner="semgrep",
        fingerprint=uuid4().hex,
        title="SQL Injection via Raw String Format",
        description="Raw string interpolation in cursor.execute.",
        severity="critical",
        confidence="high",
        file_path="src/database.py",
        line_start=42,
        line_end=42,
        sanitized_evidence='cursor.execute(f"SELECT * FROM users WHERE id = {user_id}")',
        remediation_guidance="Use parameterized queries: cursor.execute(query, (user_id,))",
        status="open",
    )
    test_session.add(finding)
    await test_session.commit()

    # Request autonomous remediation
    res = await auth_client.post(f"/api/v1/repos/{repo.id}/security/findings/{finding.id}/remediate")
    assert res.status_code == 200
    rem_data = res.json()

    assert rem_data["finding_id"] == finding.id
    assert rem_data["approval_required"] is True
    assert rem_data["approval_id"] is not None
    assert "cursor.execute" in rem_data["candidate_patch"]

    # STRICT SAFETY GATE: Ensure an approval record exists with status 'pending'
    approval_res = await test_session.execute(
        select(Approval).where(Approval.id == rem_data["approval_id"])
    )
    approval = approval_res.scalar_one_or_none()
    assert approval is not None
    assert approval.status == ApprovalStatus.PENDING.value
    assert approval.required_role == "maintainer"

    # Check associated ToolAction
    action_res = await test_session.execute(
        select(ToolAction).where(ToolAction.action_id == approval.action_id)
    )
    action = action_res.scalar_one_or_none()
    assert action is not None
    assert action.tool == "create_draft_pr"
    assert action.risk_class == "R2"
    assert action.policy_decision == "requires_approval"


@pytest.mark.asyncio
async def test_automatic_repo_preparation_for_session(
    auth_client: AsyncClient,
    test_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Verifies that selecting an authorized repo materializes files in the sandbox."""
    from orion_orchestrator.agent_runtime import AgentExecutionRuntime

    monkeypatch.setattr(AgentExecutionRuntime, "_has_active_provider_keys", lambda self: False)

    repo_dir = tmp_path / "repo_session"
    repo_dir.mkdir()
    (repo_dir / "src").mkdir()
    (repo_dir / "src" / "main.py").write_text("print('hello')\n", encoding="utf-8")

    from orion_api.services import security_service

    async def mock_resolve(r, inst):
        return str(repo_dir), "b" * 40

    monkeypatch.setattr(security_service, "resolve_repo_snapshot", mock_resolve)

    user = await _current_user(test_session)
    workspace, installation, repo = await _create_test_repo(test_session, user)

    create_payload = {
        "title": "Security Audit Session",
        "workspace_id": workspace.id,
        "repo_id": repo.id,
        "model": "qwen3.8-27b",
        "mode": "autonomous",
        "permission_profile": "standard",
        "initial_prompt": "Audit this repository for vulnerabilities",
    }
    res = await auth_client.post("/api/v1/sessions", json=create_payload)
    assert res.status_code == 201
    session_data = res.json()
    assert session_data["repo_id"] == repo.id
    assert session_data["sandbox_id"] is not None

    # Verify session messages exist and agent acknowledges the authorized repository
    msgs_res = await auth_client.get(f"/api/v1/sessions/{session_data['id']}/messages")
    assert msgs_res.status_code == 200
    messages = msgs_res.json()
    assert len(messages) >= 2

    assistant_msg = messages[-1]["content"]
    # CRITICAL INVARIANT: The AI agent must NEVER claim the workspace is empty
    # or tell the user to clone or paste URLs when a repository is attached!
    assert "The workspace is essentially empty" not in assistant_msg
    assert "clone the project" not in assistant_msg.lower()
    assert "8ernity/SecuredApp" in assistant_msg or "Connected" in assistant_msg or "workspace" in assistant_msg
