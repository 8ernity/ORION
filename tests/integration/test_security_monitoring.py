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
from typing import Any
from uuid import uuid4

import pytest
from httpx import AsyncClient
from orion_api.db.models import (
    Approval,
    Installation,
    OutboxEvent,
    Repository,
    Run,
    Task,
    User,
    VulnerabilityFinding,
    Workspace,
    WorkspaceMember,
)
from orion_contracts.models import UserRole
from orion_worker.security_scanner import (
    SASTScanner,
    SCAScanner,
    SecretScanner,
    SecurityScanningEngine,
    WorkflowSecurityScanner,
    sanitize_secret_text,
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


def test_secret_review_distinguishes_redaction_templates_and_fixture_matches() -> None:
    scanner = SecretScanner()
    header = "-----BEGIN PRIVATE KEY-----"
    footer = "-----END PRIVATE KEY-----"
    template = rf'"{header}\n[REDACTED SENSITIVE KEY CONTENT]\n{footer}"'
    assert scanner.scan_file("scanner.py", template) == []
    for key_type in ("PRIVATE KEY", "RSA PRIVATE KEY", "OPENSSH PRIVATE KEY"):
        block = f"-----BEGIN {key_type}-----\nsecret_body\n-----END {key_type}-----"
        assert scanner.scan_file("settings.py", block)
        assert "secret_body" not in sanitize_secret_text(block)
    token = "ghp_" + "a" * 36
    fixture, = scanner.scan_file("tests/test_config.py", f"canary_token = '{token}'")
    assert "test or fixture" in fixture.title
    assert fixture.scanner == "orion-secret-patterns"
    assert fixture.severity == "info"
    assert "[SYNTHETIC_TEST_FIXTURE]" in fixture.description
    assert fixture.confidence == "low"
    assert token not in fixture.sanitized_evidence
    assert fixture.ai_proposed_patch is None
    candidate, = scanner.scan_file("config.py", f"token = '{token}'")
    assert candidate.severity == "critical"
    assert "test or fixture" not in candidate.title
    assert "If it is an issued credential" in candidate.remediation_guidance

    # Honest scanner provenance & tool availability metadata
    with tempfile.TemporaryDirectory() as tmpdir:
        root = Path(tmpdir)
        (root / "app.py").write_text("x = 1\n", encoding="utf-8")
        (root / "requirements.txt").write_text("requests==2.28.0\n", encoding="utf-8")
        cov: dict[str, Any] = {}
        engine = SecurityScanningEngine()
        findings = engine.scan_directory(root, repo_id="repo-honesty", coverage=cov)
        assert any(f.scanner == "orion-dependency-heuristic" for f in findings)
        assert "tools" in cov
        assert cov["tools"]["orion-secret-patterns"]["kind"] == "heuristic"
        assert "limitations" in cov and len(cov["limitations"]) >= 2

        # Slack webhook & DB URI redaction + JS/Python extra SAST checks + external tool mock coverage
        slack_tok = "https://hooks.slack.com/services/" + "T12345678/B12345678/abcdefghijklmnop"
        db_uri = "postgresql://admin:Sup3rS3cretP@ss@db.internal:5432/prod"
        assert slack_tok not in sanitize_secret_text(slack_tok)
        assert "Sup3rS3cretP@ss" not in sanitize_secret_text(db_uri)
        js_hits = SASTScanner().scan_javascript(
            "ui.tsx",
            "const x = <div dangerouslySetInnerHTML={{__html: user}} />;\neval(code);\n",
        )
        assert any(h.rule_id == "js-react-dangerously-set-inner-html" for h in js_hits)
        py_hits = SASTScanner().scan_python(
            "net.py",
            (
                "import hashlib, httpx\n"
                "hashlib.md5(b'abc')\n"
                "hashlib.sha1(b'blob 3\\0abc', usedforsecurity=False)\n"
                "hashlib.sha1(f'blob {3}\\0abc'.encode()).hexdigest()\n"
                "httpx.get(target_url)\n"
            ),
        )
        assert {h.rule_id for h in py_hits} == {"py-weak-cryptographic-hash", "py-ssrf-missing-timeout"}
        assert len([h for h in py_hits if h.rule_id == "py-weak-cryptographic-hash"]) == 1
        doc_secret, = SecretScanner().scan_file("docs/deploy.md", "DATABASE_URL=postgres://<USER>:<PASSWORD>@<HOST>/<DB_NAME>")
        assert doc_secret.severity == "info"
        assert "[SYNTHETIC_TEST_FIXTURE]" in doc_secret.description
        test_uri_secret, = SecretScanner().scan_file("tests/test_db.py", 'url = "postgres://u:p@host/db"')
        assert test_uri_secret.severity == "info"
        assert "[SYNTHETIC_TEST_FIXTURE]" in test_uri_secret.description


def test_external_scanner_tool_runners_with_mocked_clis(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import json as _json
    import shutil as _shutil
    import subprocess as _subprocess
    from types import SimpleNamespace

    (tmp_path / "app.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "requirements.txt").write_text("requests==2.32.3\n", encoding="utf-8")
    (tmp_path / "package-lock.json").write_text('{"name":"demo","lockfileVersion":3}\n', encoding="utf-8")

    monkeypatch.setattr(_shutil, "which", lambda name: f"/usr/bin/{name}")

    def fake_run(argv: list[str], **kwargs: Any) -> Any:
        exe = Path(argv[0]).name
        if "gitleaks" in exe:
            return SimpleNamespace(
                returncode=0,
                stdout=_json.dumps(
                    [{"RuleID": "gl-1", "Description": "Token", "File": str(tmp_path / "app.py"), "StartLine": 1, "Match": "x"}]
                ),
            )
        if "semgrep" in exe:
            return SimpleNamespace(
                returncode=1,
                stdout=_json.dumps(
                    {"results": [{"check_id": "sg.eval", "path": str(tmp_path / "app.py"), "start": {"line": 1}, "end": {"line": 1}, "extra": {"severity": "ERROR", "message": "Eval", "lines": "eval(x)"}}]}
                ),
            )
        if "pip-audit" in exe:
            return SimpleNamespace(
                returncode=0,
                stdout=_json.dumps(
                    {"dependencies": [{"name": "requests", "version": "2.28.0", "vulns": [{"id": "CVE-2023-32681", "description": "Leak", "fix_versions": ["2.31.0"]}]}]}
                ),
            )
        return SimpleNamespace(
            returncode=0,
            stdout=_json.dumps({"vulnerabilities": {"axios": {"severity": "high", "range": "<1.6.0"}}}),
        )

    monkeypatch.setattr(_subprocess, "run", fake_run)
    cov: dict[str, Any] = {}
    findings = SecurityScanningEngine().scan_directory(tmp_path, repo_id="cli-mock", coverage=cov)
    scanners = {f.scanner for f in findings}
    assert {"gitleaks", "semgrep", "pip-audit", "npm-audit"} <= scanners
    assert all(cov["tools"][k]["status"] == "completed" for k in ("gitleaks", "semgrep", "pip-audit", "npm-audit"))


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


def test_sql_rule_only_flags_executable_interpolation() -> None:
    source = "\n".join([
        '''example = 'db.execute(f"SELECT {column} FROM reports")' ''',
        'db.execute("SELECT name FROM reports WHERE id = ?", (report_id,))',
        'db.execute(',
        '    f"SELECT name FROM reports WHERE id = {report_id}"',
        ')',
        'db.execute("SELECT name FROM reports WHERE id = %s" % report_id)',
    ])
    hits = SASTScanner().scan_python("queries.py", source)
    assert [(hit.line_start, hit.line_end) for hit in hits] == [(3, 5), (6, 6)]


def test_workflow_pins_require_hexadecimal_commit_ids() -> None:
    yaml = f"steps:\n  - uses: actions/checkout@{'z' * 40}\n  - uses: actions/checkout@{'a' * 40}\n  - uses: 'owner/repo/action@{'a' * 40}/branch'"
    findings = WorkflowSecurityScanner().scan_workflow(".github/workflows/ci.yml", yaml)
    assert [f.line_start for f in findings if f.rule_id == "gha-unpinned-action"] == [2, 4]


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
    async def mock_resolve(r: Any, inst: Any, **kwargs: Any) -> tuple[str, str]:
        return str(repo_dir), "b" * 40

    monkeypatch.setattr(security_service, "resolve_repo_snapshot", mock_resolve)

    # Trigger manual scan
    res = await auth_client.post(f"/api/v1/repos/{repo.id}/security/scan")
    assert res.status_code == 200
    data = res.json()
    assert data["repo_id"] == repo.id
    assert data["status"] == "queued"
    completed = await security_service.get_security_service().execute_scan(repo.id, test_session, scan_type="manual", scan_id=data["id"])
    assert completed.status in ("completed", "partial")
    assert completed.scanners_executed is not None
    assert "sast" in completed.scanners_executed
    assert data["duration_seconds"] >= 0.0

    # Query overview
    overview_res = await auth_client.get(f"/api/v1/repos/{repo.id}/security/overview")
    assert overview_res.status_code == 200
    ov_data = overview_res.json()
    assert ov_data["repo_id"] == repo.id
    assert ov_data["scan_status"] in ("completed", "partial")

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
    assert data["status"] == "queued"
    from orion_api.services.security_service import get_security_service
    scan = await get_security_service().execute_scan(repo.id, test_session, scan_id=data["id"])
    assert scan.status == "failed"
    assert "FAILED" in (scan.error_message or "")
    assert scan.findings_count == 0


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

    # Multiple requests for the same finding and commit share a durable verification job.
    url = f"/api/v1/repos/{repo.id}/security/findings/{finding.id}/remediate"
    response = await auth_client.post(url)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["status"] == "QUEUED" and data["approval_id"] is None
    assert data["candidate_patch"] == "" and not data["verification_passed"]
    assert (await auth_client.post(url)).json()["run_id"] == data["run_id"]
    run = await test_session.get(Run, data["run_id"])
    assert run is not None
    assert run.base_commit_sha == finding.commit_sha
    task = await test_session.get(Task, run.task_id)
    assert task is not None
    assert task.source_id == finding.id
    event = await test_session.scalar(select(OutboxEvent).where(OutboxEvent.aggregate_id == task.id))
    assert event is not None
    assert event.payload_json["run_id"] == run.id
    assert not await test_session.scalar(select(Approval).where(Approval.run_id == run.id))
    retry_url = f"{url}?retry_run_id={run.id}"
    assert (await auth_client.post(retry_url)).status_code == 409
    run.status = task.status = "FAILED"
    run.delivery_checkpoint_encrypted = "existing delivery checkpoint"
    await test_session.commit()
    assert (await auth_client.post(retry_url)).status_code == 409
    run.delivery_checkpoint_encrypted = None
    await test_session.commit()
    assert (await auth_client.post(url)).json()["run_id"] == run.id
    response = await auth_client.post(retry_url)
    assert response.status_code == 200, response.text
    next_run = await test_session.get(Run, response.json()["run_id"])
    assert next_run is not None
    assert next_run.id != run.id and next_run.attempt == 2
    assert next_run.task_id == task.id and next_run.base_commit_sha == finding.commit_sha
    assert (await auth_client.post(retry_url)).status_code == 409
    assert (await auth_client.post(url)).json()["run_id"] == next_run.id
    assert len((await test_session.scalars(select(OutboxEvent).where(OutboxEvent.aggregate_id == task.id))).all()) == 2
    repo.enable_repair = False
    await test_session.commit()
    assert (await auth_client.post(url)).status_code == 409


@pytest.mark.asyncio
async def test_failed_scan_rolls_back_repair_and_outbox(auth_client, test_session, tmp_path, monkeypatch):
    from orion_api.db.models import SecurityScan
    from orion_api.services import security_service

    user = await _current_user(test_session)
    _, _, repo = await _create_test_repo(test_session, user)
    repo.monitoring_config_json = {"auto_repair": True, "active_scanners": ["sast"]}
    await test_session.commit()
    repo_id = repo.id
    (tmp_path / "config.py").write_text("import yaml\nvalue = yaml.load(text)\n")

    async def snapshot(*args, **kwargs):
        return str(tmp_path), "a" * 40

    async def unavailable(*args, **kwargs):
        raise ValueError("Alert source offline")

    queue = security_service.queue_finding_repair
    async def interrupted(*args, **kwargs):
        await queue(*args, **kwargs)
        raise RuntimeError("interrupted reconciliation")

    monkeypatch.setattr(security_service, "resolve_repo_snapshot", snapshot)
    monkeypatch.setattr(security_service.RealGitHubBroker, "_ensure_token", unavailable)
    monkeypatch.setattr(security_service, "queue_finding_repair", interrupted)
    with pytest.raises(RuntimeError, match="interrupted reconciliation"):
        await security_service.SecurityService().execute_scan(repo_id, test_session)
    scan = await test_session.scalar(select(SecurityScan).where(SecurityScan.repo_id == repo_id))
    assert scan.status == "failed"
    assert await test_session.scalar(select(VulnerabilityFinding).where(VulnerabilityFinding.repo_id == repo_id)) is None
    assert await test_session.scalar(select(Task).where(Task.repo_id == repo_id)) is None
    assert await test_session.scalar(select(OutboxEvent).where(OutboxEvent.event_type == "task.dispatched")) is None


@pytest.mark.asyncio
async def test_background_finding_repair_runs_checks_then_uses_exact_approval(
    auth_client, test_session, tmp_path, monkeypatch,
):
    from orion_api.services import security_service
    from orion_api.services.security_service import SecurityService
    from orion_contracts.models import RunStatus, WorkflowType
    from orion_contracts.policy import RepoPolicySpec
    from orion_contracts.tasks import PatchProposal
    from orion_orchestrator.engine import OrchestrationEngine
    from orion_orchestrator.gateway import MockModelGateway
    from orion_orchestrator.state import GraphState
    from orion_policy.broker import ToolBroker
    from orion_worker.github_broker import MockGitHubBroker
    from orion_worker.sandbox import LocalIsolatedSandboxAdapter

    user = await _current_user(test_session)
    _, inst, repo = await _create_test_repo(test_session, user)
    repo.monitoring_config_json = {"auto_repair": True, "active_scanners": ["sast"]}
    repo.enable_draft_pr = True
    inst.permissions_json = {"contents": "write", "pull_requests": "write"}
    await test_session.commit()
    snapshot = tmp_path / "snapshot"
    snapshot.mkdir()
    (snapshot / ".gitignore").write_text("__pycache__/\n.pytest_cache/\n")
    (snapshot / "pytest.ini").write_text("[pytest]\n")
    (snapshot / "config.py").write_text("import yaml\n\ndef load_config(text):\n    return yaml.load(text)\n")
    (snapshot / "test_config.py").write_text("from config import load_config\n\ndef test_config():\n    assert load_config('size: 2') == {'size': 2}\n")
    sha = "a" * 40

    async def source(*args, **kwargs):
        return str(snapshot), sha

    async def unavailable(*args, **kwargs):
        raise ValueError("GitHub alert ingestion unavailable in fixture")

    monkeypatch.setattr(security_service, "resolve_repo_snapshot", source)
    monkeypatch.setattr(security_service.RealGitHubBroker, "_ensure_token", unavailable)
    scan = await SecurityService().execute_scan(repo.id, test_session, scan_type="scheduled")
    assert scan.status == "partial"
    finding = await test_session.scalar(select(VulnerabilityFinding).where(VulnerabilityFinding.scan_id == scan.id))
    task = await test_session.scalar(select(Task).where(Task.source_id == finding.id))
    run = await test_session.scalar(select(Run).where(Run.task_id == task.id))
    assert run.failure_context_json["automatic_finding_repair"]

    class Gateway(MockModelGateway):
        async def complete_structured(self, **kwargs):
            if kwargs["schema_cls"] == PatchProposal:
                source_text = kwargs["untrusted_context"][0]["source"]
                return PatchProposal(path="config.py", content=source_text.replace("yaml.load(", "yaml.safe_load(")), {}
            return await super().complete_structured(**kwargs)

    github = MockGitHubBroker()
    from orion_api.config import get_settings
    monkeypatch.setattr(get_settings(), "enable_github_write_actions", True)
    engine = OrchestrationEngine(gateway=Gateway(), broker=ToolBroker(), sandbox=LocalIsolatedSandboxAdapter(tmp_path / "boxes"), github=github)
    finding_context = {"path": finding.file_path, "fingerprint": finding.fingerprint,
                       "branch": finding.branch, "finding_id": finding.id, "automatic": True}
    state = GraphState(task_id=task.id, run_id=run.id, repo_id=repo.id, base_commit_sha=sha,
                       status=RunStatus.QUEUED, workflow_type=WorkflowType.SECURITY_REMEDIATION,
                       untrusted_input={"verified_finding": finding_context})
    policy = RepoPolicySpec(enabled=True)
    paused = await engine.run_workflow(state, policy, test_session, repo_snapshot_path=str(snapshot))
    assert paused.status == RunStatus.AWAITING_APPROVAL, paused.error
    assert [c.name for c in paused.executed_checks] == ["security_repair_regression", "security_rule_rescan"]
    assert paused.executed_checks[0].exit_code == 0
    assert not github.pull_requests
    approval = await test_session.scalar(select(Approval).where(Approval.run_id == run.id))
    decision = await auth_client.post(f"/api/v1/approvals/{approval.id}/decision",
                                     json={"decision": "approved", "argument_hash": approval.argument_hash})
    assert decision.status_code == 200, decision.text
    await test_session.refresh(run)
    delivered = await engine.resume_delivery(run, policy, test_session)
    assert delivered.status == RunStatus.SUCCEEDED, delivered.error
    assert delivered.result["draft"] is True


@pytest.mark.asyncio
async def test_finding_repair_retries_with_scanner_feedback_when_first_edit_still_matches(
    auth_client, test_session, tmp_path, monkeypatch,
):
    from orion_api.services import security_service
    from orion_api.services.security_service import SecurityService
    from orion_contracts.models import RunStatus, WorkflowType
    from orion_contracts.policy import RepoPolicySpec
    from orion_contracts.tasks import PatchProposal
    from orion_orchestrator.engine import OrchestrationEngine
    from orion_orchestrator.gateway import MockModelGateway
    from orion_orchestrator.state import GraphState
    from orion_policy.broker import ToolBroker
    from orion_worker.github_broker import MockGitHubBroker
    from orion_worker.sandbox import LocalIsolatedSandboxAdapter

    user = await _current_user(test_session)
    _, inst, repo = await _create_test_repo(test_session, user)
    repo.monitoring_config_json = {"auto_repair": True, "active_scanners": ["sast"]}
    repo.enable_draft_pr = True
    inst.permissions_json = {"contents": "write", "pull_requests": "write"}
    await test_session.commit()
    snapshot = tmp_path / "snapshot_retry"
    snapshot.mkdir()
    (snapshot / ".gitignore").write_text("__pycache__/\n.pytest_cache/\n")
    (snapshot / "pytest.ini").write_text("[pytest]\n")
    (snapshot / "test_app.py").write_text("def test_ok():\n    assert True\n")
    (snapshot / "view.tsx").write_text(
        'const INIT = "x";\nexport function V() { return <div dangerouslySetInnerHTML={{ __html: INIT }} />; }\n'
    )
    sha = "b" * 40

    async def source(*args, **kwargs):
        return str(snapshot), sha

    async def unavailable(*args, **kwargs):
        raise ValueError("GitHub alert ingestion unavailable in fixture")

    monkeypatch.setattr(security_service, "resolve_repo_snapshot", source)
    monkeypatch.setattr(security_service.RealGitHubBroker, "_ensure_token", unavailable)
    scan = await SecurityService().execute_scan(repo.id, test_session, scan_type="scheduled")
    finding = await test_session.scalar(select(VulnerabilityFinding).where(VulnerabilityFinding.scan_id == scan.id))
    assert finding is not None
    run = await test_session.scalar(
        select(Run).join(Task, Task.id == Run.task_id).where(Task.source_id == finding.id)
    )
    assert run is not None

    patch_calls = []

    class FeedbackGateway(MockModelGateway):
        async def complete_structured(self, **kwargs):
            if kwargs["schema_cls"] == PatchProposal:
                ctx = kwargs["untrusted_context"][0]
                patch_calls.append(ctx)
                source_text = ctx["source"]
                if "previous_attempt_feedback" not in ctx:
                    return PatchProposal(path="view.tsx", content=source_text.replace('"x"', '"y"')), {}
                return PatchProposal(
                    path="view.tsx",
                    content='const INIT = "x";\nexport function V() { return <div>{INIT}</div>; }\n',
                ), {}
            return await super().complete_structured(**kwargs)

    from orion_api.config import get_settings
    monkeypatch.setattr(get_settings(), "enable_github_write_actions", True)
    github = MockGitHubBroker()
    engine = OrchestrationEngine(
        gateway=FeedbackGateway(),
        broker=ToolBroker(),
        sandbox=LocalIsolatedSandboxAdapter(tmp_path / "boxes_retry"),
        github=github,
    )
    finding_context = {
        "path": finding.file_path,
        "fingerprint": finding.fingerprint,
        "branch": finding.branch,
        "finding_id": finding.id,
        "automatic": True,
    }
    state = GraphState(
        task_id=run.task_id,
        run_id=run.id,
        repo_id=repo.id,
        base_commit_sha=sha,
        status=RunStatus.QUEUED,
        workflow_type=WorkflowType.SECURITY_REMEDIATION,
        untrusted_input={"verified_finding": finding_context},
    )
    paused = await engine.run_workflow(state, RepoPolicySpec(enabled=True, max_repair_cycles=3), test_session, repo_snapshot_path=str(snapshot))
    assert paused.status == RunStatus.AWAITING_APPROVAL, paused.error
    assert len(patch_calls) == 2
    assert "previous_attempt_feedback" in patch_calls[1]
    assert "js-react-dangerously-set-inner-html" in patch_calls[1]["previous_attempt_feedback"]

    lockfile_finding = VulnerabilityFinding(
        repo_id=repo.id,
        workspace_id=repo.workspace_id,
        scan_id=scan.id,
        commit_sha=sha,
        branch="main",
        category="sca",
        scanner="npm-audit",
        fingerprint="f" * 64,
        title="npm audit: cross-spawn (critical)",
        description="Advisory in lockfile",
        severity="critical",
        confidence="high",
        file_path="apps/web/package-lock.json",
        sanitized_evidence="cross-spawn <=7.0.4",
        remediation_guidance="Run npm audit fix",
        status="open",
    )
    test_session.add(lockfile_finding)
    await test_session.commit()
    lockfile_res = await auth_client.post(f"/api/v1/repos/{repo.id}/security/findings/{lockfile_finding.id}/remediate")
    assert lockfile_res.status_code == 409
    assert "Lockfile dependency advisories" in lockfile_res.json()["detail"]


@pytest.mark.asyncio
async def test_initial_prompt_without_provider_does_not_persist_success(
    auth_client: AsyncClient,
    test_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Verifies that selecting an authorized repo materializes files in the sandbox."""
    from orion_api.db.models import Session
    from orion_orchestrator.agent_runtime import AgentExecutionRuntime

    monkeypatch.setattr(AgentExecutionRuntime, "_has_active_provider_keys", lambda self: False)

    repo_dir = tmp_path / "repo_session"
    repo_dir.mkdir()
    (repo_dir / "src").mkdir()
    (repo_dir / "src" / "main.py").write_text("print('hello')\n", encoding="utf-8")

    from orion_api.services import security_service

    async def mock_resolve(r: Any, inst: Any, **kwargs: Any) -> tuple[str, str]:
        return str(repo_dir), "b" * 40

    monkeypatch.setattr(security_service, "resolve_repo_snapshot", mock_resolve)

    class MockSource:
        def __init__(self, repo_obj: Any, inst_obj: Any = None, pinned: Any = None) -> None:
            self.repo = repo_obj
            self.sha = "b" * 40

        async def pin(self) -> str:
            return self.sha

        async def tree(self) -> dict[str, Any]:
            return {"src/main.py": {}}

        def context(self) -> dict[str, Any]:
            return {
                "repo_id": self.repo.id,
                "workspace_id": self.repo.workspace_id,
                "full_name": self.repo.full_name,
                "default_branch": self.repo.default_branch,
                "pinned_sha": self.sha,
                "source_file_count": 1,
            }

        async def snapshot(self, **kwargs: Any) -> str:
            return str(repo_dir)

    user = await _current_user(test_session)
    workspace, installation, repo = await _create_test_repo(test_session, user)

    monkeypatch.setattr("orion_api.routes.sessions.RepositorySource", MockSource)
    monkeypatch.setattr("orion_api.routes.sessions.session_source", lambda s, u, d: MockSource(repo))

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
    assert res.status_code == 503, res.text
    assert res.json()["detail"]["code"] == "MODEL_PROVIDER_UNAVAILABLE"
    assert (await test_session.execute(select(Session).where(Session.title == create_payload["title"]))).scalars().first() is None
