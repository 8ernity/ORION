"""Unit tests for GitHub broker and Draft PR idempotency reconciliation (Deliverable P2-07)."""

import base64
import json
import time

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from orion_worker.github_broker import MockGitHubBroker, generate_github_app_jwt


@pytest.mark.asyncio
async def test_github_broker_write_actions_disabled_by_default() -> None:
    """Negative test: Verifies that external GitHub writes fail closed when ENABLE_GITHUB_WRITE_ACTIONS is False."""
    broker = MockGitHubBroker()
    repo = "test-org/repo-one"

    with pytest.raises(PermissionError, match="GITHUB_WRITE_ACTIONS_DISABLED"):
        await broker.create_task_branch(repo, "orion/fix-1", "0" * 40)

    with pytest.raises(PermissionError, match="GITHUB_WRITE_ACTIONS_DISABLED"):
        await broker.create_draft_pr(
            repo_full_name=repo,
            title="Fix build failure",
            body="Details",
            head_branch="orion/fix-1",
        )


@pytest.mark.asyncio
async def test_github_broker_creates_branch_and_pr(enable_github_writes: None) -> None:
    """Verifies standard task branch and Draft PR creation when write actions are permitted."""
    broker = MockGitHubBroker()
    repo = "test-org/repo-one"

    branch = await broker.create_task_branch(repo, "orion/fix-1", "0" * 40)
    assert branch == "orion/fix-1"
    assert "orion/fix-1" in broker.branches[repo]

    pr = await broker.create_draft_pr(
        repo_full_name=repo,
        title="Fix build failure",
        body="Details",
        head_branch="orion/fix-1",
    )
    assert pr["number"] == 1
    assert pr["draft"] is True
    assert pr["head"] == "orion/fix-1"


@pytest.mark.asyncio
async def test_lost_response_reconciles_without_duplicate_pr(enable_github_writes: None) -> None:
    """Verifies that an unconfirmed external PR creation reconciles on retry without duplicate PRs."""
    broker = MockGitHubBroker()
    broker.simulate_network_failure_once = True
    repo = "test-org/repo-reconcile"

    # First attempt: PR is created on GitHub, but response drops with ConnectionResetError
    with pytest.raises(ConnectionResetError):
        await broker.create_draft_pr(
            repo_full_name=repo,
            title="Fix build",
            body="Details",
            head_branch="orion/fix-lost",
        )

    assert len(broker.pull_requests[repo]) == 1
    created_pr_number = broker.pull_requests[repo][0]["number"]

    # Second attempt (Retry): Reconciles existing PR and does NOT create a second PR!
    reconciled_pr = await broker.create_draft_pr(
        repo_full_name=repo,
        title="Fix build",
        body="Details",
        head_branch="orion/fix-lost",
    )

    assert reconciled_pr["number"] == created_pr_number
    assert len(broker.pull_requests[repo]) == 1  # Exactly one PR exists!


def test_github_app_jwt_keeps_clock_skew_margin(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verifies generated App JWT leaves a 60s buffer below GitHub's 10-minute exp cap."""
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    fixed_now = 1_796_638_000
    monkeypatch.setattr(time, "time", lambda: float(fixed_now))

    token = generate_github_app_jwt("5802919", pem)
    _, payload_b64, _ = token.split(".")
    padded = payload_b64 + "=" * (-len(payload_b64) % 4)
    payload = json.loads(base64.urlsafe_b64decode(padded))

    assert payload["iss"] == "5802919"
    assert payload["iat"] == fixed_now - 60
    assert payload["exp"] == fixed_now + (9 * 60)
    assert payload["exp"] - payload["iat"] == 10 * 60
