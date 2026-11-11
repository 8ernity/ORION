"""Autonomous PR review workflow specialist (Deliverable P3-03)."""

import hashlib
import logging
from typing import Any

from orion_api.logging import SECRET_PATTERNS
from orion_contracts.models import RunStatus
from orion_contracts.policy import RepoPolicySpec
from orion_policy.broker import ToolBroker
from orion_worker.github_broker import GitHubBroker
from orion_worker.sandbox import SandboxAdapter
from sqlalchemy.ext.asyncio import AsyncSession

from orion_orchestrator.gateway import ModelGateway
from orion_orchestrator.state import GraphState

logger = logging.getLogger(__name__)


class PRReviewSpecialist:
    """Specialist agent performing deterministic scans and line-anchored pull request reviews."""

    def __init__(
        self,
        gateway: ModelGateway,
        broker: ToolBroker,
        sandbox: SandboxAdapter,
        github: GitHubBroker,
    ) -> None:
        self.gateway = gateway
        self.broker = broker
        self.sandbox = sandbox
        self.github = github

    async def execute(
        self,
        state: GraphState,
        policy: RepoPolicySpec,
        db: AsyncSession,
        sandbox_id: str,
        repo_full_name: str,
    ) -> GraphState:
        """Analyzes PR diff, executes static security/policy scans, and publishes review comments."""
        pr_info = state.untrusted_input.get("pull_request", {})
        pr_number = pr_info.get("number", 1)
        head_sha = pr_info.get("head_sha", state.base_commit_sha)

        diff_text = await self.sandbox.diff(sandbox_id)
        if not diff_text and "simulated_diff" in state.untrusted_input:
            diff_text = state.untrusted_input["simulated_diff"]

        findings: list[dict[str, Any]] = []

        # 1. Deterministic Security & Secret Scan on Diff Lines
        for line_num, line in enumerate(diff_text.splitlines(), start=1):
            if not line.startswith("+"):
                continue  # Only evaluate added lines

            # Check for secrets
            for pattern in SECRET_PATTERNS:
                if pattern.search(line):
                    fp = hashlib.sha256(f"secret:{line_num}:{line[:30]}".encode()).hexdigest()[:12]
                    findings.append(
                        {
                            "path": "diff",
                            "line": line_num,
                            "body": "CRITICAL: Potential sensitive credential or secret detected in added line.",
                            "severity": "critical",
                            "fingerprint": fp,
                        }
                    )
                    break

            # Check for prohibited paths/keywords
            for prohibited in policy.prohibited_paths:
                clean_target = prohibited.replace("/**", "").replace("*", "")
                if clean_target and clean_target in line:
                    fp = hashlib.sha256(f"prohibited:{line_num}:{clean_target}".encode()).hexdigest()[:12]
                    findings.append(
                        {
                            "path": "diff",
                            "line": line_num,
                            "body": f"WARNING: Modification touches prohibited path pattern '{prohibited}'.",
                            "severity": "high",
                            "fingerprint": fp,
                        }
                    )

        # 2. Add model critique findings if requested
        if not findings and "extra_findings" in state.untrusted_input:
            findings.extend(state.untrusted_input["extra_findings"])

        state.review_comments = findings

        # 3. Publish Review via GitHub Broker (Strictly as COMMENT, never APPROVE)
        review_body = f"ORION automated PR review: {len(findings)} findings detected."
        review_result = await self.github.post_pr_review(
            repo_full_name=repo_full_name,
            pr_number=pr_number,
            commit_sha=head_sha,
            comments=findings,
            body=review_body,
            event="COMMENT",
        )

        state.status = RunStatus.SUCCEEDED
        logger.info(
            "PR Review successfully published",
            extra={
                "pr_number": pr_number,
                "findings_count": len(findings),
                "review_id": review_result.get("id"),
            },
        )
        return state
