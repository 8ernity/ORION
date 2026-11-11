"""Unit tests for branch concurrency lease locking and collision prevention (Deliverable P3-05)."""

import pytest
from orion_orchestrator.locking import BranchLockManager


@pytest.mark.asyncio
async def test_branch_lock_acquisition_and_release() -> None:
    """Verifies basic lock acquisition and release lifecycle."""
    lock_mgr = BranchLockManager()
    repo_id = "repo-123"
    branch = "orion/fix-feature-a"

    # Acquire lock for task-1
    acquired = await lock_mgr.acquire_lock(
        repo_id=repo_id,
        branch_name=branch,
        task_id="task-1",
        run_id="run-1",
    )
    assert acquired is True
    assert await lock_mgr.is_locked(repo_id, branch) is True

    # Release lock
    await lock_mgr.release_lock(repo_id, branch, "task-1")
    assert await lock_mgr.is_locked(repo_id, branch) is False


@pytest.mark.asyncio
async def test_concurrent_task_collision_is_prevented() -> None:
    """A concurrent task attempting to acquire an already-leased branch is rejected."""
    lock_mgr = BranchLockManager()
    repo_id = "repo-456"
    branch = "orion/ci_repair-999"

    # Task 1 leases branch
    assert await lock_mgr.acquire_lock(repo_id, branch, "task-1", "run-1") is True

    # Task 2 attempts to lease the exact same branch -> rejected
    acquired_task2 = await lock_mgr.acquire_lock(repo_id, branch, "task-2", "run-2")
    assert acquired_task2 is False


@pytest.mark.asyncio
async def test_reentrant_lock_for_same_task_succeeds() -> None:
    """The same task can renew or re-acquire its own active lease."""
    lock_mgr = BranchLockManager()
    repo_id = "repo-789"
    branch = "orion/issue_to_pr-42"

    assert await lock_mgr.acquire_lock(repo_id, branch, "task-1", "run-1") is True
    # Re-entrant acquisition
    assert await lock_mgr.acquire_lock(repo_id, branch, "task-1", "run-1-retry") is True


@pytest.mark.asyncio
async def test_expired_lock_can_be_acquired() -> None:
    """A lock with non-positive TTL expires immediately and can be claimed by a new task."""
    lock_mgr = BranchLockManager()
    repo_id = "repo-000"
    branch = "orion/dep-update-expired"

    # Acquire with negative TTL (already expired)
    await lock_mgr.acquire_lock(repo_id, branch, "task-1", "run-1", ttl_seconds=-1)

    # Task 2 should be able to acquire
    acquired = await lock_mgr.acquire_lock(repo_id, branch, "task-2", "run-2", ttl_seconds=60)
    assert acquired is True
