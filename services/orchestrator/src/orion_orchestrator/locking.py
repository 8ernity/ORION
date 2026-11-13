"""Branch and repository concurrency lock manager preventing race conditions (Deliverable P3-05)."""

import logging
import time
from typing import Any

logger = logging.getLogger(__name__)


class BranchConflictError(Exception):
    """Raised when a concurrent task attempts to mutate a branch already leased by another active run."""


class BranchLockManager:
    """Manages transactional lease locks on branches per repository."""

    def __init__(self, redis_client: Any = None) -> None:
        self.redis = redis_client
        # In-memory fallback: (repo_id, branch) -> (task_id, run_id, expires_at)
        self._local_locks: dict[tuple[str, str], tuple[str, str, float]] = {}

    async def acquire_lock(
        self,
        repo_id: str,
        branch_name: str,
        task_id: str,
        run_id: str,
        ttl_seconds: int = 1800,
    ) -> bool:
        """Attempts to acquire a lease on the specified repository branch."""
        now = time.time()
        lock_key = f"orion:lock:branch:{repo_id}:{branch_name}"

        if self.redis:
            # Atomic set NX with expiration
            acquired = await self.redis.set(lock_key, f"{task_id}:{run_id}", ex=ttl_seconds, nx=True)
            return bool(acquired)

        # In production, require distributed Redis locking (Finding OR-19)
        from orion_api.config import get_settings

        if get_settings().app_env == "production":
            raise RuntimeError(
                "Distributed locking requires Redis in production environment. "
                "Process-local locking is prohibited in multi-worker deployments."
            )

        # Local in-memory lock for testing/local mode
        key = (repo_id, branch_name)
        if key in self._local_locks:
            existing_task, existing_run, expires_at = self._local_locks[key]
            if now < expires_at:
                if existing_task == task_id:
                    # Same task renewing/re-entrant
                    self._local_locks[key] = (task_id, run_id, now + ttl_seconds)
                    return True
                logger.warning(
                    "Branch lock collision detected",
                    extra={"repo_id": repo_id, "branch": branch_name, "held_by_task": existing_task},
                )
                return False

        self._local_locks[key] = (task_id, run_id, now + ttl_seconds)
        logger.info(
            "Branch lock acquired",
            extra={"repo_id": repo_id, "branch": branch_name, "task_id": task_id, "run_id": run_id},
        )
        return True

    async def release_lock(self, repo_id: str, branch_name: str, task_id: str) -> None:
        """Releases the lease on the specified branch if held by task_id."""
        lock_key = f"orion:lock:branch:{repo_id}:{branch_name}"
        if self.redis:
            val = await self.redis.get(lock_key)
            if val and val.decode("utf-8", errors="replace").startswith(f"{task_id}:"):
                await self.redis.delete(lock_key)
            return

        key = (repo_id, branch_name)
        if key in self._local_locks:
            held_task, _, _ = self._local_locks[key]
            if held_task == task_id:
                del self._local_locks[key]
                logger.info(
                    "Branch lock released",
                    extra={"repo_id": repo_id, "branch": branch_name, "task_id": task_id},
                )

    async def is_locked(self, repo_id: str, branch_name: str) -> bool:
        """Checks if a branch currently has an unexpired lease."""
        now = time.time()
        lock_key = f"orion:lock:branch:{repo_id}:{branch_name}"
        if self.redis:
            val = await self.redis.get(lock_key)
            return val is not None

        key = (repo_id, branch_name)
        if key in self._local_locks:
            _, _, expires_at = self._local_locks[key]
            if now < expires_at:
                return True
            del self._local_locks[key]
        return False
