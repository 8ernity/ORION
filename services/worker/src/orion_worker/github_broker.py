"""GitHub Broker with branch management, Draft PR creation, and idempotency reconciliation (Deliverable P2-07)."""

from __future__ import annotations

import base64
import json
import logging
import os
import time
from typing import Any, Protocol, cast

import httpx
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.serialization import load_pem_private_key

logger = logging.getLogger(__name__)


def generate_github_app_jwt(app_id: str | int, private_key_pem: str | bytes) -> str:
    """Generates an RS256 signed JWT for GitHub App authentication."""
    now = int(time.time())
    header = {"alg": "RS256", "typ": "JWT"}
    payload = {
        "iat": now - 60,
        "exp": now + (10 * 60),
        "iss": str(app_id),
    }

    def b64url(data: bytes) -> str:
        return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")

    header_b64 = b64url(json.dumps(header).encode("utf-8"))
    payload_b64 = b64url(json.dumps(payload).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")

    if isinstance(private_key_pem, str):
        private_key_pem = private_key_pem.encode("utf-8")

    key: Any = load_pem_private_key(private_key_pem, password=None)
    signature: bytes = key.sign(signing_input, padding.PKCS1v15(), hashes.SHA256())
    sig_b64 = b64url(signature)
    return f"{header_b64}.{payload_b64}.{sig_b64}"


async def get_installation_access_token(
    app_id: str | int,
    private_key_pem: str | bytes,
    installation_id: int,
    base_url: str = "https://api.github.com",
) -> str:
    """Requests a GitHub App installation access token using RS256 signed JWT."""
    jwt_token = generate_github_app_jwt(app_id, private_key_pem)
    url = f"{base_url.rstrip('/')}/app/installations/{installation_id}/access_tokens"
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {jwt_token}",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    async with httpx.AsyncClient(timeout=30.0) as client:
        res = await client.post(url, headers=headers)
        res.raise_for_status()
        data = res.json()
        return str(data["token"])


class GitHubBroker(Protocol):
    """Protocol for scoped GitHub operations."""

    async def create_task_branch(self, repo_full_name: str, branch_name: str, base_sha: str) -> str: ...

    async def create_draft_pr(
        self,
        repo_full_name: str,
        title: str,
        body: str,
        head_branch: str,
        base_branch: str = "main",
    ) -> dict[str, Any]: ...

    async def reconcile_existing_pr(self, repo_full_name: str, head_branch: str) -> dict[str, Any] | None: ...

    async def post_pr_review(
        self,
        repo_full_name: str,
        pr_number: int,
        commit_sha: str,
        comments: list[dict[str, Any]],
        body: str,
        event: str = "COMMENT",
    ) -> dict[str, Any]: ...

    async def post_issue_comment(
        self,
        repo_full_name: str,
        issue_number: int,
        body: str,
    ) -> dict[str, Any]: ...


class RealGitHubBroker:
    """Production GitHub REST API client using Personal Access Token (PAT) or GitHub App token."""

    def __init__(
        self,
        auth_token: str | None = None,
        app_id: str | int | None = None,
        private_key_pem: str | bytes | None = None,
        base_url: str = "https://api.github.com",
    ) -> None:
        self.auth_token = auth_token or os.getenv("GITHUB_TOKEN") or os.getenv("GITHUB_APP_TOKEN") or ""
        self.app_id = app_id or os.getenv("GITHUB_APP_ID")
        self.private_key_pem = private_key_pem or os.getenv("GITHUB_APP_PRIVATE_KEY")
        self.base_url = base_url.rstrip("/")
        self.posted_fingerprints: set[str] = set()

    async def authenticate_as_installation(self, installation_id: int) -> str:
        """Exchanges App private key for an installation-scoped access token."""
        if not self.app_id or not self.private_key_pem:
            raise ValueError("GitHub App ID and Private Key are required for installation authentication")
        token = await get_installation_access_token(
            app_id=self.app_id,
            private_key_pem=self.private_key_pem,
            installation_id=installation_id,
            base_url=self.base_url,
        )
        self.auth_token = token
        return token

    def _headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "ORION-Autonomous-Platform",
        }
        if self.auth_token:
            headers["Authorization"] = f"Bearer {self.auth_token}"
        return headers

    async def create_task_branch(self, repo_full_name: str, branch_name: str, base_sha: str) -> str:
        """Creates a new ref on GitHub. Idempotent if branch already exists."""
        url = f"{self.base_url}/repos/{repo_full_name}/git/refs"
        payload = {
            "ref": f"refs/heads/{branch_name}",
            "sha": base_sha,
        }
        async with httpx.AsyncClient(timeout=30.0) as client:
            res = await client.post(url, json=payload, headers=self._headers())
            if res.status_code == 201:
                logger.info("Successfully created remote task branch %s on %s", branch_name, repo_full_name)
                return branch_name
            if res.status_code == 422:
                # Reference already exists
                logger.info("Task branch %s already exists on %s", branch_name, repo_full_name)
                return branch_name
            res.raise_for_status()
        return branch_name

    async def reconcile_existing_pr(self, repo_full_name: str, head_branch: str) -> dict[str, Any] | None:
        """Queries for existing pull requests matching head_branch to reconcile lost API responses."""
        url = f"{self.base_url}/repos/{repo_full_name}/pulls"
        owner = repo_full_name.split("/")[0] if "/" in repo_full_name else ""
        head_query = f"{owner}:{head_branch}" if owner else head_branch

        async with httpx.AsyncClient(timeout=30.0) as client:
            res = await client.get(url, params={"head": head_query, "state": "all"}, headers=self._headers())
            if res.status_code == 200:
                prs = res.json()
                if prs and isinstance(prs, list):
                    match = prs[0]
                    return {
                        "number": match.get("number"),
                        "title": match.get("title"),
                        "body": match.get("body"),
                        "head": match.get("head", {}).get("ref"),
                        "base": match.get("base", {}).get("ref"),
                        "draft": match.get("draft", False),
                        "html_url": match.get("html_url"),
                    }
        return None

    async def create_draft_pr(
        self,
        repo_full_name: str,
        title: str,
        body: str,
        head_branch: str,
        base_branch: str = "main",
    ) -> dict[str, Any]:
        """Creates a Draft Pull Request on GitHub with verification evidence."""
        # 1. Idempotency reconciliation check first
        existing = await self.reconcile_existing_pr(repo_full_name, head_branch)
        if existing:
            logger.info(
                "Reconciled existing GitHub PR #%s for branch %s", existing.get("number"), head_branch
            )
            return existing

        url = f"{self.base_url}/repos/{repo_full_name}/pulls"
        payload = {
            "title": title,
            "body": body,
            "head": head_branch,
            "base": base_branch,
            "draft": True,
        }

        async with httpx.AsyncClient(timeout=30.0) as client:
            res = await client.post(url, json=payload, headers=self._headers())
            res.raise_for_status()
            data = res.json()
            return {
                "number": data.get("number"),
                "title": data.get("title"),
                "body": data.get("body"),
                "head": head_branch,
                "base": base_branch,
                "draft": True,
                "html_url": data.get("html_url"),
            }

    async def post_pr_review(
        self,
        repo_full_name: str,
        pr_number: int,
        commit_sha: str,
        comments: list[dict[str, Any]],
        body: str,
        event: str = "COMMENT",
    ) -> dict[str, Any]:
        """Publishes an informational PR review. Strictly forbids autonomous APPROVE or REQUEST_CHANGES."""
        if event.upper() in ("APPROVE", "REQUEST_CHANGES"):
            raise PermissionError("ORION platform policy forbids autonomous review approval or merge gating")

        # Deduplicate comments
        unique_comments: list[dict[str, Any]] = []
        for c in comments:
            fp = c.get("fingerprint") or f"{c.get('path')}:{c.get('line')}:{c.get('body')}"
            dedup_key = f"{repo_full_name}:{pr_number}:{commit_sha}:{fp}"
            if dedup_key not in self.posted_fingerprints:
                self.posted_fingerprints.add(dedup_key)
                unique_comments.append(c)

        url = f"{self.base_url}/repos/{repo_full_name}/pulls/{pr_number}/reviews"
        payload = {
            "commit_id": commit_sha,
            "body": body,
            "event": "COMMENT",
            "comments": unique_comments,
        }

        async with httpx.AsyncClient(timeout=30.0) as client:
            res = await client.post(url, json=payload, headers=self._headers())
            res.raise_for_status()
            return cast(dict[str, Any], res.json())

    async def post_issue_comment(
        self,
        repo_full_name: str,
        issue_number: int,
        body: str,
    ) -> dict[str, Any]:
        """Posts an execution status or verification comment on an issue."""
        url = f"{self.base_url}/repos/{repo_full_name}/issues/{issue_number}/comments"
        async with httpx.AsyncClient(timeout=30.0) as client:
            res = await client.post(url, json={"body": body}, headers=self._headers())
            res.raise_for_status()
            return cast(dict[str, Any], res.json())


class MockGitHubBroker:
    """Mock GitHub Broker tracking branches and PRs for offline test verification."""

    def __init__(self) -> None:
        self.branches: dict[str, set[str]] = {}  # repo -> set of branches
        self.pull_requests: dict[str, list[dict[str, Any]]] = {}  # repo -> list of PRs
        self.reviews: dict[str, list[dict[str, Any]]] = {}  # repo -> list of PR reviews
        self.comments: dict[str, list[dict[str, Any]]] = {}  # repo -> list of issue/PR comments
        self.posted_fingerprints: set[str] = set()
        self.simulate_network_failure_once: bool = False

    async def create_task_branch(self, repo_full_name: str, branch_name: str, base_sha: str) -> str:
        if repo_full_name not in self.branches:
            self.branches[repo_full_name] = set()
        self.branches[repo_full_name].add(branch_name)
        logger.info(
            "Created task branch on GitHub",
            extra={"repo": repo_full_name, "branch": branch_name, "sha": base_sha},
        )
        return branch_name

    async def reconcile_existing_pr(self, repo_full_name: str, head_branch: str) -> dict[str, Any] | None:
        """Queries for existing PRs matching head_branch to reconcile lost API responses."""
        prs = self.pull_requests.get(repo_full_name, [])
        for pr in prs:
            if pr.get("head") == head_branch:
                logger.info(
                    "Reconciled existing PR from previous attempt",
                    extra={"pr_number": pr["number"], "branch": head_branch},
                )
                return pr
        return None

    async def create_draft_pr(
        self,
        repo_full_name: str,
        title: str,
        body: str,
        head_branch: str,
        base_branch: str = "main",
    ) -> dict[str, Any]:
        """Creates a Draft PR, checking existing PRs first for idempotency reconciliation."""
        # 1. Reconcile check first
        existing = await self.reconcile_existing_pr(repo_full_name, head_branch)
        if existing:
            return existing

        if self.simulate_network_failure_once:
            # Simulate PR created on GitHub, but response lost over network
            self.simulate_network_failure_once = False
            simulated_number = len(self.pull_requests.get(repo_full_name, [])) + 100
            lost_pr = {
                "number": simulated_number,
                "title": title,
                "body": body,
                "head": head_branch,
                "base": base_branch,
                "draft": True,
                "html_url": f"https://github.com/{repo_full_name}/pull/{simulated_number}",
            }
            if repo_full_name not in self.pull_requests:
                self.pull_requests[repo_full_name] = []
            self.pull_requests[repo_full_name].append(lost_pr)
            raise ConnectionResetError("Simulated network drop after GitHub PR creation")

        # Create new draft PR
        if repo_full_name not in self.pull_requests:
            self.pull_requests[repo_full_name] = []

        pr_number = len(self.pull_requests[repo_full_name]) + 1
        new_pr = {
            "number": pr_number,
            "title": title,
            "body": body,
            "head": head_branch,
            "base": base_branch,
            "draft": True,
            "html_url": f"https://github.com/{repo_full_name}/pull/{pr_number}",
        }
        self.pull_requests[repo_full_name].append(new_pr)
        return new_pr

    async def post_pr_review(
        self,
        repo_full_name: str,
        pr_number: int,
        commit_sha: str,
        comments: list[dict[str, Any]],
        body: str,
        event: str = "COMMENT",
    ) -> dict[str, Any]:
        """Publishes an informational PR review with line comments, strictly enforcing no-merge/approve rule."""
        if event.upper() in ("APPROVE", "REQUEST_CHANGES"):
            raise PermissionError("ORION V1 is forbidden from autonomous review approval or merge gating")

        # Deduplicate comments by (pr_number, commit_sha, path, line, fingerprint)
        unique_comments: list[dict[str, Any]] = []
        for c in comments:
            fp = c.get("fingerprint") or f"{c.get('path')}:{c.get('line')}:{c.get('body')}"
            dedup_key = f"{repo_full_name}:{pr_number}:{commit_sha}:{fp}"
            if dedup_key not in self.posted_fingerprints:
                self.posted_fingerprints.add(dedup_key)
                unique_comments.append(c)

        review = {
            "id": len(self.reviews.get(repo_full_name, [])) + 1,
            "pr_number": pr_number,
            "commit_sha": commit_sha,
            "body": body,
            "event": event,
            "comments": unique_comments,
        }
        if repo_full_name not in self.reviews:
            self.reviews[repo_full_name] = []
        self.reviews[repo_full_name].append(review)
        return review

    async def post_issue_comment(
        self,
        repo_full_name: str,
        issue_number: int,
        body: str,
    ) -> dict[str, Any]:
        """Publishes an issue comment."""
        comment = {
            "id": len(self.comments.get(repo_full_name, [])) + 1,
            "issue_number": issue_number,
            "body": body,
        }
        if repo_full_name not in self.comments:
            self.comments[repo_full_name] = []
        self.comments[repo_full_name].append(comment)
        return comment


def get_default_github_broker() -> GitHubBroker:
    """Returns RealGitHubBroker if token is configured, else MockGitHubBroker."""
    if os.getenv("GITHUB_TOKEN") or os.getenv("GITHUB_APP_TOKEN"):
        return RealGitHubBroker()
    return MockGitHubBroker()
