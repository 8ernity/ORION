"""Regression coverage for durable execution, exact approvals, and workspace isolation."""

from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from orion_api.config import get_settings
from orion_api.db.models import (
    Installation,
    OutboxEvent,
    Repository,
    Run,
    RunLease,
    Task,
    User,
    Workspace,
    WorkspaceMember,
)
from orion_api.leases import heartbeat_run_lease
from orion_api.services.sandbox_service import SandboxService
from orion_contracts.models import (
    ApprovalStatus,
    CheckStatus,
    RiskClass,
    RunStatus,
    ToolActionStatus,
    WorkflowType,
)
from orion_contracts.policy import ActionProposal, ApprovalRequest, RepoPolicySpec
from orion_contracts.tasks import CheckEvidence, ExecutionPlan
from orion_orchestrator.agent_runtime import AgentExecutionRuntime
from orion_orchestrator.engine import OrchestrationEngine
from orion_orchestrator.gateway import MockModelGateway
from orion_orchestrator.providers.registry import ProviderRegistry
from orion_orchestrator.state import GraphState
from orion_policy.broker import ToolBroker
from orion_policy.evaluator import PolicyEvaluator
from orion_worker.github_broker import MockGitHubBroker, RealGitHubBroker
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


async def seed(db: AsyncSession) -> tuple[Repository, Task, Run]:
    user = (await db.execute(select(User).where(User.github_user_id == 12345678))).scalar_one()
    ws = Workspace(id=str(uuid4()), name="Regression workspace")
    inst = Installation(
        id=str(uuid4()),
        workspace_id=ws.id,
        github_installation_id=987987,
        active=True,
        permissions_json={"contents": "write", "pull_requests": "write"},
    )
    repo = Repository(
        id=str(uuid4()),
        workspace_id=ws.id,
        installation_id=inst.id,
        github_repo_id=987987,
        full_name="regression/repo",
        enabled=True,
        enable_repair=True,
        enable_draft_pr=True,
    )
    task = Task(
        id=str(uuid4()),
        workspace_id=ws.id,
        repo_id=repo.id,
        workflow_type="ISSUE_TO_PR",
        source_kind="manual",
        semantic_key=str(uuid4()),
        objective="Fix regression",
        status="QUEUED",
    )
    run = Run(id=str(uuid4()), task_id=task.id, base_commit_sha="a" * 40, status="QUEUED")
    db.add_all(
        [ws, inst, repo, task, run, WorkspaceMember(workspace_id=ws.id, user_id=user.id, role="admin")]
    )
    await db.commit()
    return repo, task, run


async def test_approval_resumes_exact_verified_delivery(
    auth_client: AsyncClient, test_session: AsyncSession, enable_github_writes: None
) -> None:
    repo, task, run = await seed(test_session)
    gateway = MockModelGateway()
    sandbox = AsyncMock()
    github = MockGitHubBroker()
    engine = OrchestrationEngine(gateway, ToolBroker(), sandbox, github)
    policy = RepoPolicySpec(enabled=True, require_approval_for_draft_pr=True)
    state = GraphState(
        task_id=UUID(task.id),
        run_id=UUID(run.id),
        repo_id=UUID(repo.id),
        workflow_type=WorkflowType.ISSUE_TO_PR,
        status=RunStatus.REVIEWING,
        base_commit_sha=run.base_commit_sha,
        target_branch="orion/regression",
        plan=ExecutionPlan(objective="Reviewed change", base_commit_sha=run.base_commit_sha),
        executed_checks=[CheckEvidence(name="unit", status=CheckStatus.PASSED, exit_code=0)],
    )
    await engine._deliver(
        state, policy, test_session, repo.full_name, {"fix.py": "x = 1\n"}, [], "verified diff"
    )
    assert state.status == RunStatus.AWAITING_APPROVAL
    assert not github.pull_requests
    approvals = (await auth_client.get("/api/v1/approvals")).json()
    assert len(approvals) == 1
    assert approvals[0]["proposed_tool"] == "pr.create_draft"
    assert "fix.py" in approvals[0]["arguments"]["files"]
    response = await auth_client.post(
        f"/api/v1/approvals/{approvals[0]['id']}/decision",
        json={"decision": "approved", "argument_hash": approvals[0]["argument_hash"]},
    )
    assert response.status_code == 200
    events = (await test_session.execute(select(OutboxEvent))).scalars().all()
    assert len(events) == 1 and events[0].payload_json["run_id"] == run.id
    await test_session.refresh(run)
    result = await engine.resume_delivery(run, policy, test_session)
    assert result.status == RunStatus.SUCCEEDED
    assert len(github.pull_requests[repo.full_name]) == 1
    sandbox.create.assert_not_called()
    replay = await auth_client.post(
        f"/api/v1/approvals/{approvals[0]['id']}/decision", json={"decision": "approved"}
    )
    assert replay.status_code == 409


def test_expired_approval_and_mutated_arguments_are_denied() -> None:
    proposal = ActionProposal(
        run_id=uuid4(), target_repo_id=uuid4(), tool="pr.create_draft", arguments={"branch": "orion/fix"}
    )
    policy = RepoPolicySpec(enabled=True, require_approval_for_draft_pr=True)
    approval = ApprovalRequest(
        run_id=proposal.run_id,
        action_id=proposal.action_id,
        argument_hash=proposal.argument_hash or "",
        proposed_tool=proposal.tool,
        arguments=proposal.arguments,
        risk_class=RiskClass.R2_EXTERNAL_REVERSIBLE,
        required_role="maintainer",
        status=ApprovalStatus.APPROVED,
        reason="reviewed",
        expires_at=datetime.utcnow() - timedelta(seconds=1),
    )
    assert PolicyEvaluator().evaluate(proposal, policy, approval).status == ToolActionStatus.DENIED
    proposal.arguments["branch"] = "orion/other"
    assert PolicyEvaluator().evaluate(proposal, policy).status == ToolActionStatus.DENIED


async def test_expired_lease_cannot_be_revived(test_session: AsyncSession) -> None:
    lease = RunLease(
        task_id=str(uuid4()),
        run_id=str(uuid4()),
        attempt=1,
        owner="expired",
        expires_at=datetime.utcnow() - timedelta(seconds=1),
    )
    test_session.add(lease)
    await test_session.commit()
    assert not await heartbeat_run_lease(
        test_session, task_id=lease.task_id, run_id=lease.run_id, attempt=1, owner="expired"
    )


async def test_session_uses_adapter_id_and_pinned_image(tmp_path: Path) -> None:
    adapter = AsyncMock()
    adapter.active_sandboxes = {}
    adapter.create.return_value = "sbx-docker-session"
    service = SandboxService(adapter)
    sandbox_id = await service.ensure_session_sandbox("session")
    assert sandbox_id == "sbx-docker-session"
    adapter.create.assert_awaited_once_with("session", get_settings().sandbox_image_digest, {})
    adapter.checkout.assert_awaited_once_with(sandbox_id, "", "head-baseline")


async def test_offline_read_only_mode_does_not_execute() -> None:
    service = AsyncMock()
    service.ensure_session_sandbox.return_value = "sandbox"
    runtime = AgentExecutionRuntime(
        service, registry=ProviderRegistry(include_environment_defaults=False), allow_env_fallback=False
    )
    result = await runtime.run_turn("session", "run tests", mode="read_only")
    service.exec_command.assert_not_called()
    assert "NOT_RUN" in result.content


async def test_all_real_comment_writes_respect_kill_switch(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "enable_github_write_actions", False)
    broker = RealGitHubBroker(auth_token="test-token")
    with pytest.raises(PermissionError, match="GITHUB_WRITE_ACTIONS_DISABLED"):
        await broker.post_issue_comment("org/repo", 1, "comment")
    with pytest.raises(PermissionError, match="GITHUB_WRITE_ACTIONS_DISABLED"):
        await broker.post_pr_review("org/repo", 1, "a" * 40, [], "review")


async def test_manual_task_is_transactionally_enqueued(
    auth_client: AsyncClient, test_session: AsyncSession
) -> None:
    repo, _, _ = await seed(test_session)
    response = await auth_client.post(
        "/api/v1/tasks",
        json={
            "repo_id": repo.id,
            "workflow_type": "ISSUE_TO_PR",
            "objective": "Fix issue",
            "source": {"kind": "manual"},
            "requested_base_sha": "a" * 40,
        },
    )
    assert response.status_code == 202
    event = (await test_session.execute(select(OutboxEvent))).scalar_one()
    assert event.status == "PENDING"
    assert event.payload_json["task_id"] == response.json()["task_id"]
