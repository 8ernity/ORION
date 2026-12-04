"""ORION_REPAIR_VERIFICATION=github_actions: re-scan locally, let the repo's CI run the tests."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from typing import cast
from uuid import uuid4

import pytest
from orion_api.config import Settings, get_settings
from orion_api.db.models import (
    Approval,
    Installation,
    Repository,
    Run,
    Task,
    User,
    Workspace,
    WorkspaceMember,
)
from orion_api.services.ci_followup import NO_CHECKS_GRACE, classify_ci, report_pending_ci
from orion_api.services.installation_refresh import refresh_installation_permissions
from orion_contracts.models import CheckStatus, RunStatus, UserRole, WorkflowType
from orion_contracts.policy import RepoPolicySpec
from orion_contracts.tasks import CheckEvidence, PatchProposal
from orion_orchestrator.engine import OrchestrationEngine, evidence_permits_delivery
from orion_orchestrator.gateway import MockModelGateway
from orion_orchestrator.state import GraphState
from orion_policy.broker import ToolBroker
from orion_worker.github_broker import MockGitHubBroker, RealGitHubBroker
from orion_worker.sandbox import LocalIsolatedSandboxAdapter
from sqlalchemy import select


@pytest.fixture
def ci_mode(monkeypatch):
    monkeypatch.setenv("ORION_REPAIR_VERIFICATION", "github_actions")
    get_settings.cache_clear()
    yield
    monkeypatch.delenv("ORION_REPAIR_VERIFICATION", raising=False)
    get_settings.cache_clear()


def passed(name: str) -> CheckEvidence:
    return CheckEvidence(name=name, status=CheckStatus.PASSED)


def not_run(name: str) -> CheckEvidence:
    return CheckEvidence(name=name, status=CheckStatus.NOT_RUN)


# ---------------------------------------------------------------------------
# Settings and the delivery evidence gate
# ---------------------------------------------------------------------------


def test_verification_mode_defaults_to_sandbox_and_rejects_unknown_values(monkeypatch):
    monkeypatch.delenv("ORION_REPAIR_VERIFICATION", raising=False)
    assert Settings(_env_file=None).repair_verification == "sandbox"
    assert Settings(ORION_REPAIR_VERIFICATION=" GitHub_Actions ").repair_verification == "github_actions"
    with pytest.raises(ValueError, match="github_actions"):
        Settings(ORION_REPAIR_VERIFICATION="skip")


def test_deferred_tests_never_count_as_evidence_in_sandbox_mode():
    checks = [not_run("ci_regression"), passed("security_rule_rescan")]
    assert evidence_permits_delivery(checks) is False
    assert evidence_permits_delivery([passed("security_repair_regression"), passed("security_rule_rescan")])


def test_github_actions_mode_defers_only_the_ci_check_and_still_needs_real_evidence(ci_mode):
    assert evidence_permits_delivery([not_run("ci_regression"), passed("security_rule_rescan")])
    # The re-scan is mandatory evidence.
    assert evidence_permits_delivery([not_run("ci_regression")]) is False
    assert evidence_permits_delivery([]) is False
    # A failed re-scan or any other unrun check still blocks delivery.
    failed = CheckEvidence(name="security_rule_rescan", status=CheckStatus.FAILED)
    assert evidence_permits_delivery([not_run("ci_regression"), failed]) is False
    assert evidence_permits_delivery([not_run("lint"), passed("security_rule_rescan")]) is False


# ---------------------------------------------------------------------------
# CI classification
# ---------------------------------------------------------------------------


def run_report(
    name: str, status: str = "completed", conclusion: str | None = "success"
) -> dict[str, str | None]:
    return {"name": name, "status": status, "conclusion": conclusion}


@pytest.mark.parametrize(
    ("state", "age", "expected"),
    [
        ({"check_runs": [run_report("tests"), run_report("lint")]}, timedelta(minutes=3), "passed"),
        ({"check_runs": [run_report("tests"), run_report("lint", conclusion="failure")]}, timedelta(minutes=3), "failed"),
        ({"check_runs": [run_report("tests", "in_progress", None)]}, timedelta(hours=2), "pending"),
        ({"check_runs": [run_report("tests", "queued", None)]}, timedelta(hours=25), "unknown"),
        ({"check_runs": []}, NO_CHECKS_GRACE - timedelta(minutes=1), "pending"),
        ({"check_runs": []}, NO_CHECKS_GRACE, "none"),
        ({"check_runs": [], "status_total": 1, "status_state": "success"}, timedelta(minutes=1), "passed"),
        ({"check_runs": [], "status_total": 1, "status_state": "failure"}, timedelta(minutes=1), "failed"),
        ({"check_runs": [], "status_total": 1, "status_state": "pending"}, timedelta(minutes=1), "pending"),
        ({"check_runs": [run_report("t", conclusion="cancelled")]}, timedelta(minutes=1), "failed"),
        ({"check_runs": [run_report("t", conclusion="skipped")]}, timedelta(minutes=1), "passed"),
    ],
)
def test_classify_ci(state, age, expected):
    assert classify_ci(state, age)[0] == expected


def test_failed_check_names_are_sanitized_before_they_are_quoted():
    state = {"check_runs": [run_report("build](http://evil) `x`\n@all", conclusion="failure")]}
    outcome, detail = classify_ci(state, timedelta(minutes=1))
    assert outcome == "failed"
    assert not any(ch in detail for ch in "`[]\n@")


# ---------------------------------------------------------------------------
# Fix -> draft PR (no tests run locally) -> CI report on the PR
# ---------------------------------------------------------------------------


async def _user(session) -> User:
    """The user that the ``auth_client`` fixture is signed in as."""
    user = cast(
        User | None,
        (await session.execute(select(User).where(User.github_user_id == 12345678))).scalar_one_or_none(),
    )
    if user is None:
        user = User(id=str(uuid4()), github_user_id=12345678, display_name="Dev", email="dev@orion.dev")
        session.add(user)
        await session.commit()
    return user


async def _repo(session, user: User):
    workspace = Workspace(id=str(uuid4()), name="CI verification")
    session.add(workspace)
    session.add(WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role=UserRole.ADMIN.value))
    installation = Installation(
        id=str(uuid4()), workspace_id=workspace.id, github_installation_id=4242, installation_owner="8ernity",
        active=True, verified_at=datetime.utcnow(), verified_by_user_id=user.id,
        permissions_json={"contents": "write", "pull_requests": "write"},
    )
    session.add(installation)
    repo = Repository(
        id=str(uuid4()), workspace_id=workspace.id, installation_id=installation.id,
        github_repo_id=555, full_name="8ernity/SecuredApp", default_branch="main", enabled=True,
        enable_monitoring=True, enable_diagnosis=True, enable_repair=True, enable_draft_pr=True,
        monitoring_config_json={"auto_repair": True, "active_scanners": ["sast"]},
    )
    session.add(repo)
    await session.commit()
    return installation, repo


class NoExecSandbox(LocalIsolatedSandboxAdapter):
    """Fails the test if anything tries to run repository code."""

    async def exec(self, *args, **kwargs):
        raise AssertionError("github_actions mode must not execute repository code")


@pytest.mark.asyncio
async def test_fix_opens_draft_pr_without_running_tests_then_reports_ci(
    auth_client, test_session, tmp_path: Path, monkeypatch, ci_mode
):
    from orion_api.services import security_service
    from orion_api.services.security_service import SecurityService

    monkeypatch.setattr(get_settings(), "enable_github_write_actions", True)
    installation, repo = await _repo(test_session, await _user(test_session))
    snapshot = tmp_path / "snapshot"
    snapshot.mkdir()
    (snapshot / ".gitignore").write_text("__pycache__/\n")
    (snapshot / "config.py").write_text("import yaml\n\ndef load_config(text):\n    return yaml.load(text)\n")
    sha = "a" * 40

    async def source(*args, **kwargs):
        return str(snapshot), sha

    async def unavailable(*args, **kwargs):
        raise ValueError("alert ingestion unavailable in fixture")

    monkeypatch.setattr(security_service, "resolve_repo_snapshot", source)
    monkeypatch.setattr(RealGitHubBroker, "_ensure_token", unavailable)
    scan = await SecurityService().execute_scan(repo.id, test_session, scan_type="scheduled")
    assert scan.status == "partial"
    from orion_api.db.models import VulnerabilityFinding

    finding = await test_session.scalar(select(VulnerabilityFinding).where(VulnerabilityFinding.scan_id == scan.id))
    task = await test_session.scalar(select(Task).where(Task.source_id == finding.id))
    run = await test_session.scalar(select(Run).where(Run.task_id == task.id))

    class Gateway(MockModelGateway):
        async def complete_structured(self, **kwargs):
            if kwargs["schema_cls"] == PatchProposal:
                text = kwargs["untrusted_context"][0]["source"]
                return PatchProposal(path="config.py", content=text.replace("yaml.load(", "yaml.safe_load(")), {}
            return await super().complete_structured(**kwargs)

    github = MockGitHubBroker()
    engine = OrchestrationEngine(
        gateway=Gateway(), broker=ToolBroker(), sandbox=NoExecSandbox(tmp_path / "boxes"), github=github
    )
    state = GraphState(
        task_id=task.id, run_id=run.id, repo_id=repo.id, base_commit_sha=sha, status=RunStatus.QUEUED,
        workflow_type=WorkflowType.SECURITY_REMEDIATION,
        untrusted_input={"verified_finding": {
            "path": finding.file_path, "fingerprint": finding.fingerprint, "branch": finding.branch,
            "finding_id": finding.id, "automatic": True,
        }},
    )
    policy = RepoPolicySpec(enabled=True)
    paused = await engine.run_workflow(state, policy, test_session, repo_snapshot_path=str(snapshot))

    # Needs the usual human approval, and carries honest evidence: re-scan passed, tests not run.
    assert paused.status == RunStatus.AWAITING_APPROVAL, paused.error
    assert [(c.name, c.status) for c in paused.executed_checks] == [
        ("ci_regression", CheckStatus.NOT_RUN),
        ("security_rule_rescan", CheckStatus.PASSED),
    ]
    assert not github.pull_requests
    approval = await test_session.scalar(select(Approval).where(Approval.run_id == run.id))
    decision = await auth_client.post(
        f"/api/v1/approvals/{approval.id}/decision",
        json={"decision": "approved", "argument_hash": approval.argument_hash},
    )
    assert decision.status_code == 200, decision.text
    await test_session.refresh(run)
    delivered = await engine.resume_delivery(run, policy, test_session)

    assert delivered.status == RunStatus.SUCCEEDED, delivered.error
    assert delivered.result is not None
    assert delivered.result["draft"] is True
    assert delivered.result["ci_verification"] == {"status": "pending", "mode": "github_actions"}
    pull_request = github.pull_requests[repo.full_name][0]
    assert "have not been run by ORION" in pull_request["body"]
    assert "ci_regression=not_run" in pull_request["body"]

    # CI follow-up: nothing is reported while checks are still running.
    await test_session.refresh(run)
    assert run.result_json["ci_verification"]["status"] == "pending"
    branch = pull_request["head"]
    github.ci_states[(repo.full_name, branch)] = {
        "check_runs": [run_report("tests", "in_progress", None)], "status_state": "pending", "status_total": 0,
    }
    assert await report_pending_ci(test_session, broker_factory=lambda _id: github) == 0
    assert not github.comments

    # Once finished, ORION comments once with the outcome and records it.
    github.ci_states[(repo.full_name, branch)] = {
        "check_runs": [run_report("tests", conclusion="failure")], "status_state": "pending", "status_total": 0,
    }
    assert await report_pending_ci(test_session, broker_factory=lambda _id: github) == 1
    comment = github.comments[repo.full_name][0]
    assert comment["issue_number"] == pull_request["number"]
    assert "not verified" in comment["body"] and "tests" in comment["body"]
    await test_session.refresh(run)
    assert run.result_json["ci_verification"]["status"] == "failed"
    assert run.result_json["ci_verification"]["comment_posted"] is True
    assert await report_pending_ci(test_session, broker_factory=lambda _id: github) == 0
    assert len(github.comments[repo.full_name]) == 1


@pytest.mark.asyncio
async def test_sandbox_mode_still_demands_passing_tests_before_a_pr(
    auth_client, test_session, tmp_path: Path, monkeypatch
):
    """Default mode is unchanged: no container runner and no passing tests means no PR."""
    from orion_api.services import security_service
    from orion_api.services.security_service import SecurityService

    installation, repo = await _repo(test_session, await _user(test_session))
    snapshot = tmp_path / "snapshot"
    snapshot.mkdir()
    (snapshot / "config.py").write_text("import yaml\n\ndef load_config(text):\n    return yaml.load(text)\n")

    async def source(*args, **kwargs):
        return str(snapshot), "b" * 40

    async def unavailable(*args, **kwargs):
        raise ValueError("offline")

    monkeypatch.setattr(security_service, "resolve_repo_snapshot", source)
    monkeypatch.setattr(RealGitHubBroker, "_ensure_token", unavailable)
    scan = await SecurityService().execute_scan(repo.id, test_session, scan_type="scheduled")
    from orion_api.db.models import VulnerabilityFinding

    finding = await test_session.scalar(select(VulnerabilityFinding).where(VulnerabilityFinding.scan_id == scan.id))
    task = await test_session.scalar(select(Task).where(Task.source_id == finding.id))
    run = await test_session.scalar(select(Run).where(Run.task_id == task.id))

    class Gateway(MockModelGateway):
        async def complete_structured(self, **kwargs):
            if kwargs["schema_cls"] == PatchProposal:
                text = kwargs["untrusted_context"][0]["source"]
                return PatchProposal(path="config.py", content=text.replace("yaml.load(", "yaml.safe_load(")), {}
            return await super().complete_structured(**kwargs)

    engine = OrchestrationEngine(
        gateway=Gateway(), broker=ToolBroker(), sandbox=LocalIsolatedSandboxAdapter(tmp_path / "boxes"),
        github=MockGitHubBroker(),
    )
    state = GraphState(
        task_id=task.id, run_id=run.id, repo_id=repo.id, base_commit_sha="b" * 40, status=RunStatus.QUEUED,
        workflow_type=WorkflowType.SECURITY_REMEDIATION,
        untrusted_input={"verified_finding": {
            "path": finding.file_path, "fingerprint": finding.fingerprint, "branch": finding.branch,
            "finding_id": finding.id, "automatic": True,
        }},
    )
    result = await engine.run_workflow(state, RepoPolicySpec(enabled=True), test_session, repo_snapshot_path=str(snapshot))
    assert result.status in (RunStatus.BLOCKED, RunStatus.AWAITING_APPROVAL)
    assert all(c.name != "ci_regression" for c in result.executed_checks)


# ---------------------------------------------------------------------------
# CI follow-up edge cases
# ---------------------------------------------------------------------------


async def _delivered_run(session, repo: Repository, **result):
    task = Task(
        id=str(uuid4()), workspace_id=repo.workspace_id, repo_id=repo.id,
        workflow_type=WorkflowType.SECURITY_REMEDIATION.value, source_kind="vulnerability", source_id="f",
        semantic_key=str(uuid4()), objective="fix", status=RunStatus.SUCCEEDED.value,
    )
    run = Run(
        id=str(uuid4()), task_id=task.id, status=RunStatus.SUCCEEDED.value, attempt=1,
        base_commit_sha="c" * 40, finished_at=datetime.utcnow() - timedelta(minutes=30),
        result_json={"ci_verification": {"status": "pending", "mode": "github_actions"}, **result},
    )
    session.add_all([task, run])
    await session.commit()
    return run


@pytest.mark.asyncio
async def test_ci_follow_up_reports_no_checks_and_ignores_closed_prs(auth_client, test_session, enable_github_writes):
    _, repo = await _repo(test_session, await _user(test_session))
    github = MockGitHubBroker()
    github.pull_requests[repo.full_name] = [
        {"number": 1, "head": "orion/a", "state": "open"},
        {"number": 2, "head": "orion/b", "state": "closed"},
    ]
    no_ci = await _delivered_run(test_session, repo, number=1, head="orion/a")
    closed = await _delivered_run(test_session, repo, number=2, head="orion/b")

    assert await report_pending_ci(test_session, broker_factory=lambda _id: github) == 1
    await test_session.refresh(no_ci)
    await test_session.refresh(closed)
    assert no_ci.result_json["ci_verification"]["status"] == "none"
    assert "have **not been run**" in github.comments[repo.full_name][0]["body"]
    assert closed.result_json["ci_verification"]["status"] == "closed"
    assert len(github.comments[repo.full_name]) == 1


@pytest.mark.asyncio
async def test_ci_follow_up_retries_after_a_github_error_and_skips_inactive_installations(
    auth_client, test_session, enable_github_writes
):
    installation, repo = await _repo(test_session, await _user(test_session))
    full_name = repo.full_name  # captured: commits expire ORM attributes
    run = await _delivered_run(test_session, repo, number=1, head="orion/a")

    class Flaky(MockGitHubBroker):
        async def get_ci_state(self, repo_full_name, ref):
            raise RuntimeError("GitHub 502")

    flaky = Flaky()
    flaky.pull_requests[full_name] = [{"number": 1, "head": "orion/a", "state": "open"}]
    assert await report_pending_ci(test_session, broker_factory=lambda _id: flaky) == 0
    await test_session.refresh(run)
    assert run.result_json["ci_verification"]["status"] == "pending"  # will be retried

    installation.suspended_at = datetime.utcnow()
    await test_session.commit()
    healthy = MockGitHubBroker()
    healthy.pull_requests[full_name] = [{"number": 1, "head": "orion/a", "state": "open"}]
    assert await report_pending_ci(test_session, broker_factory=lambda _id: healthy) == 0
    assert not healthy.comments


# ---------------------------------------------------------------------------
# Installation permission refresh (no webhooks reach a personal computer)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_installation_refresh_updates_permissions_and_suspension(auth_client, test_session):
    installation, _ = await _repo(test_session, await _user(test_session))
    installation.permissions_json = {"contents": "read", "pull_requests": "read"}
    await test_session.commit()
    seen = []

    async def fetch(github_id):
        seen.append(github_id)
        return {"permissions": {"contents": "write", "pull_requests": "write", "metadata": "read"}, "suspended_at": None}

    assert await refresh_installation_permissions(test_session, fetch=fetch) == 1
    await test_session.refresh(installation)
    assert seen == [4242]
    assert installation.permissions_json["contents"] == "write"
    assert await refresh_installation_permissions(test_session, fetch=fetch) == 0  # no change, no write

    async def suspended(github_id):
        return {"permissions": installation.permissions_json, "suspended_at": "2026-12-02T00:00:00Z"}

    assert await refresh_installation_permissions(test_session, fetch=suspended) == 1
    await test_session.refresh(installation)
    assert installation.suspended_at is not None


@pytest.mark.asyncio
async def test_installation_refresh_keeps_existing_values_when_github_is_unreachable(auth_client, test_session):
    installation, _ = await _repo(test_session, await _user(test_session))
    before = dict(installation.permissions_json)

    async def broken(github_id):
        raise RuntimeError("network down")

    async def nothing(github_id):
        return None

    assert await refresh_installation_permissions(test_session, fetch=broken) == 0
    assert await refresh_installation_permissions(test_session, fetch=nothing) == 0
    await test_session.refresh(installation)
    assert installation.permissions_json == before and installation.suspended_at is None
