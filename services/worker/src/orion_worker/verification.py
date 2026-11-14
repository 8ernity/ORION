"""Independent check verification runner and artifact evidence recorder (Deliverable P2-05)."""

import hashlib
import time
from uuid import uuid4

from orion_api.auth.crypto import encrypt_token
from orion_api.db.models import Artifact
from orion_api.logging import redact_string
from orion_contracts.models import ArtifactKind, CheckStatus
from orion_contracts.tasks import CheckEvidence
from sqlalchemy.ext.asyncio import AsyncSession

from orion_worker.sandbox import SandboxAdapter


class VerificationRunner:
    """Executes checks in the sandbox and records immutable verification evidence artifacts."""

    def __init__(
        self,
        sandbox: SandboxAdapter,
        sandbox_id: str,
        db: AsyncSession,
        workspace_id: str,
        repo_id: str,
        run_id: str,
    ) -> None:
        self.sandbox = sandbox
        self.sandbox_id = sandbox_id
        self.db = db
        self.workspace_id = workspace_id
        self.repo_id = repo_id
        self.run_id = run_id

    async def run_check(
        self,
        check_name: str,
        argv: list[str],
        cwd: str = "",
        timeout_s: int = 120,
    ) -> CheckEvidence:
        """Executes a check command in the sandbox, computes evidence SHA, and saves an Artifact."""
        t0 = time.perf_counter()
        exec_res = await self.sandbox.exec(
            sandbox_id=self.sandbox_id,
            argv=argv,
            cwd=cwd,
            timeout_s=timeout_s,
        )
        duration_ms = int((time.perf_counter() - t0) * 1000)

        timed_out = exec_res.get("timed_out", False)
        exit_code = exec_res.get("exit_code", -1)
        raw_log = (
            f"=== STDOUT ===\n{exec_res.get('stdout', '')}\n=== STDERR ===\n{exec_res.get('stderr', '')}"
        )
        # Redact before hashing/persistence/LLM submission so secrets never become
        # durable evidence or model context.
        output_log = redact_string(raw_log)

        log_sha = hashlib.sha256(output_log.encode("utf-8")).hexdigest()

        # Determine CheckStatus
        if timed_out:
            status = CheckStatus.TIMED_OUT
            reason = f"Execution exceeded {timeout_s}s timeout"
        elif exit_code == 0:
            status = CheckStatus.PASSED
            reason = "Command exited cleanly with code 0"
        else:
            status = CheckStatus.FAILED
            reason = f"Command failed with non-zero exit code {exit_code}"

        # Persist Artifact evidence
        artifact_id = str(uuid4())
        artifact = Artifact(
            id=artifact_id,
            workspace_id=self.workspace_id,
            repo_id=self.repo_id,
            run_id=self.run_id,
            kind=ArtifactKind.CHECK_LOG.value,
            storage_key=f"evidence/{self.run_id}/{check_name}_{artifact_id}.log",
            sha256=log_sha,
            redaction_level="standard",
            content_encrypted=encrypt_token(output_log),
        )
        self.db.add(artifact)
        await self.db.commit()

        return CheckEvidence(
            name=check_name,
            status=status,
            exit_code=exit_code,
            duration_ms=duration_ms,
            command=argv,
            artifact_id=artifact_id,
            reason=reason,
        )
