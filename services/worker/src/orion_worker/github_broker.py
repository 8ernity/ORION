"""GitHub Broker with branch management, Draft PR creation, and idempotency reconciliation (Deliverable P2-07)."""

from __future__ import annotations

import base64
import contextlib
import json
import logging
import os
import time
from typing import Any, Protocol, cast

import httpx
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.serialization import load_pem_private_key
from orion_api.config import get_settings

logger = logging.getLogger(__name__)


def generate_github_app_jwt(app_id: str | int, private_key_pem: str | bytes) -> str:
    """Generates an RS256 signed JWT for GitHub App authentication."""
    now = int(time.time())
    header = {"alg": "RS256", "typ": "JWT"}
    payload = {
        "iat": now - 60,
        # Leave a 60s forward clock-drift buffer below GitHub's strict 10-minute exp ceiling.
        "exp": now + (9 * 60),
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
    repository_ids: list[int] | None = None,
    permissions: dict[str, str] | None = None,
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
        scope: dict[str, Any] = {}
        if repository_ids is not None:
            scope["repository_ids"] = repository_ids
        if permissions is not None:
            scope["permissions"] = permissions
        res = await client.post(url, headers=headers, json=scope)
        res.raise_for_status()
        data = res.json()
        return str(data["token"])


class GitHubBroker(Protocol):
    """Protocol for scoped GitHub operations."""

    async def create_task_branch(self, repo_full_name: str, branch_name: str, base_sha: str) -> str: ...

    async def commit_and_push_changes(
        self,
        repo_full_name: str,
        branch_name: str,
        commit_message: str,
        changed_files: dict[str, str],
        deleted_files: list[str] | None = None,
    ) -> str: ...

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

    async def list_repositories(self) -> list[dict[str, Any]]: ...

    async def get_file_contents(
        self,
        repo_full_name: str,
        path: str,
        ref: str | None = None,
    ) -> dict[str, Any] | None: ...

    async def get_issue(self, repo_full_name: str, issue_number: int) -> dict[str, Any] | None: ...

    async def get_pull_request(self, repo_full_name: str, pr_number: int) -> dict[str, Any] | None: ...

    async def get_check_runs(self, repo_full_name: str, ref: str) -> list[dict[str, Any]]: ...

    async def get_ci_state(self, repo_full_name: str, ref: str) -> dict[str, Any]: ...

    async def get_workflow_runs(self, repo_full_name: str) -> list[dict[str, Any]]: ...

    async def get_workflow_run(self, repo_full_name: str, run_id: int) -> dict[str, Any] | None: ...

    async def get_workflow_jobs(self, repo_full_name: str, run_id: int) -> list[dict[str, Any]]: ...

    async def download_job_logs(self, repo_full_name: str, job_id: int) -> str: ...


class RealGitHubBroker:
    """Production GitHub REST API client using a short-lived installation token."""

    def __init__(
        self,
        auth_token: str | None = None,
        app_id: str | int | None = None,
        private_key_pem: str | bytes | None = None,
        base_url: str = "https://api.github.com",
        installation_id: int | None = None,
        repository_ids: list[int] | None = None,
        permissions: dict[str, str] | None = None,
    ) -> None:
        self.auth_token = auth_token or os.getenv("GITHUB_TOKEN") or os.getenv("GITHUB_APP_TOKEN") or ""
        settings = get_settings()
        self.app_id = app_id or settings.github_app_id
        self.private_key_pem = private_key_pem or settings.github_app_private_key
        self.installation_id = installation_id
        self.repository_ids = repository_ids
        self.permissions = permissions
        if not self.private_key_pem and settings.github_private_key_path:
            key_path = settings.github_private_key_path
            if key_path and os.path.exists(key_path):
                try:
                    with open(key_path, "r", encoding="utf-8") as f:
                        self.private_key_pem = f.read()
                except Exception as exc:
                    logger.error("Failed to read GitHub App private key from %s: %s", key_path, exc)
        self.base_url = base_url.rstrip("/")
        self.posted_fingerprints: set[str] = set()
        self._token_installation_id: int | None = None

    async def authenticate_as_installation(self, installation_id: int) -> str:
        """Exchanges App private key for an installation-scoped access token."""
        if not self.app_id or not self.private_key_pem:
            raise ValueError("GitHub App ID and Private Key are required for installation authentication")
        scope: dict[str, Any] = {}
        if self.repository_ids is not None:
            scope["repository_ids"] = self.repository_ids
        if self.permissions is not None:
            scope["permissions"] = self.permissions
        token = await get_installation_access_token(
            app_id=self.app_id,
            private_key_pem=self.private_key_pem,
            installation_id=installation_id,
            base_url=self.base_url,
            **scope,
        )
        self.auth_token = token
        self._token_installation_id = int(installation_id)
        return token

    async def _ensure_token(self) -> None:
        """Lazily obtains an installation token; never silently uses a long-lived PAT in production."""
        settings = get_settings()
        if self.auth_token and settings.app_env == "production" and not self.installation_id:
            raise PermissionError(
                "INSTALLATION_TOKEN_REQUIRED: Production GitHub writes require a "
                "short-lived installation token, not a long-lived PAT."
            )
        if not self.auth_token or self.installation_id:
            installation_id = self.installation_id
            if installation_id is None:
                inst_id_env = os.getenv("GITHUB_INSTALLATION_ID")
                if inst_id_env and str(inst_id_env).isdigit():
                    installation_id = int(inst_id_env)
            if installation_id is not None and self.app_id and self.private_key_pem:
                if self.auth_token and self._token_installation_id == int(installation_id):
                    return
                await self.authenticate_as_installation(int(installation_id))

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
        settings = get_settings()
        if not settings.enable_github_write_actions:
            raise PermissionError(
                "GITHUB_WRITE_ACTIONS_DISABLED: External GitHub writes are disabled by policy."
            )
        if branch_name.lower() in ("main", "master", "release", "prod", "production"):
            raise PermissionError(f"Protected branch write prohibited: '{branch_name}'")

        await self._ensure_token()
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

    async def commit_and_push_changes(
        self,
        repo_full_name: str,
        branch_name: str,
        commit_message: str,
        changed_files: dict[str, str],
        deleted_files: list[str] | None = None,
    ) -> str:
        """Creates Git blobs, tree, commit, and updates branch ref via GitHub Git Data API."""
        settings = get_settings()
        if not settings.enable_github_write_actions:
            raise PermissionError(
                "GITHUB_WRITE_ACTIONS_DISABLED: External GitHub writes are disabled by policy."
            )
        if branch_name.lower() in ("main", "master", "release", "prod", "production"):
            raise PermissionError(f"Protected branch write prohibited: '{branch_name}'")
        if not changed_files and not deleted_files:
            raise ValueError("NO_CHANGED_FILES: Nothing to commit.")

        await self._ensure_token()
        headers = self._headers()
        async with httpx.AsyncClient(timeout=30.0) as client:
            # 1. Get latest commit SHA on target branch
            ref_url = f"{self.base_url}/repos/{repo_full_name}/git/ref/heads/{branch_name}"
            ref_res = await client.get(ref_url, headers=headers)
            ref_res.raise_for_status()
            latest_commit_sha = ref_res.json()["object"]["sha"]

            # 2. Get latest commit to get its base tree
            commit_url = f"{self.base_url}/repos/{repo_full_name}/git/commits/{latest_commit_sha}"
            commit_res = await client.get(commit_url, headers=headers)
            commit_res.raise_for_status()
            base_tree_sha = commit_res.json()["tree"]["sha"]

            # 3. Create blobs for each changed file
            tree_items = []
            for file_path, content in changed_files.items():
                blob_url = f"{self.base_url}/repos/{repo_full_name}/git/blobs"
                blob_res = await client.post(
                    blob_url,
                    json={"content": content, "encoding": "utf-8"},
                    headers=headers,
                )
                blob_res.raise_for_status()
                tree_items.append(
                    {
                        "path": file_path,
                        "mode": "100644",
                        "type": "blob",
                        "sha": blob_res.json()["sha"],
                    }
                )

            # Deletions are represented by a null blob SHA in the Git Data API.
            for file_path in deleted_files or []:
                tree_items.append(
                    {
                        "path": file_path,
                        "mode": "100644",
                        "type": "blob",
                        "sha": None,
                    }
                )

            # 4. Create new tree
            tree_url = f"{self.base_url}/repos/{repo_full_name}/git/trees"
            tree_res = await client.post(
                tree_url,
                json={"base_tree": base_tree_sha, "tree": tree_items},
                headers=headers,
            )
            tree_res.raise_for_status()
            new_tree_sha = tree_res.json()["sha"]

            # 5. Create new commit
            new_commit_url = f"{self.base_url}/repos/{repo_full_name}/git/commits"
            new_commit_res = await client.post(
                new_commit_url,
                json={
                    "message": commit_message,
                    "tree": new_tree_sha,
                    "parents": [latest_commit_sha],
                },
                headers=headers,
            )
            new_commit_res.raise_for_status()
            new_commit_sha = str(new_commit_res.json()["sha"])

            # 6. Update branch ref
            update_ref_url = f"{self.base_url}/repos/{repo_full_name}/git/refs/heads/{branch_name}"
            update_res = await client.patch(
                update_ref_url,
                json={"sha": new_commit_sha, "force": False},
                headers=headers,
            )
            update_res.raise_for_status()
            logger.info(
                "Committed and pushed %s changes (%s deleted) to %s on %s (sha: %s)",
                len(changed_files),
                len(deleted_files or []),
                branch_name,
                repo_full_name,
                new_commit_sha,
            )
            return new_commit_sha

    async def reconcile_existing_pr(self, repo_full_name: str, head_branch: str) -> dict[str, Any] | None:
        """Queries for existing pull requests matching head_branch to reconcile lost API responses."""
        await self._ensure_token()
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
        settings = get_settings()
        if not settings.enable_github_write_actions:
            raise PermissionError(
                "GITHUB_WRITE_ACTIONS_DISABLED: External GitHub writes are disabled by policy."
            )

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
                "head": data.get("head", {}).get("ref"),
                "base": data.get("base", {}).get("ref"),
                "draft": data.get("draft") is True,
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
        if not get_settings().enable_github_write_actions:
            raise PermissionError("GITHUB_WRITE_ACTIONS_DISABLED")
        await self._ensure_token()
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
        if not get_settings().enable_github_write_actions:
            raise PermissionError("GITHUB_WRITE_ACTIONS_DISABLED")
        await self._ensure_token()
        url = f"{self.base_url}/repos/{repo_full_name}/issues/{issue_number}/comments"
        async with httpx.AsyncClient(timeout=30.0) as client:
            res = await client.post(url, json={"body": body}, headers=self._headers())
            res.raise_for_status()
            return cast(dict[str, Any], res.json())

    async def list_repositories(self) -> list[dict[str, Any]]:
        """Read the complete installation list; failures must never mean an empty list."""
        await self._ensure_token()
        repositories: list[dict[str, Any]] = []
        async with httpx.AsyncClient(timeout=30.0) as client:
            page = 1
            while True:
                res = await client.get(
                    f"{self.base_url}/installation/repositories",
                    params={"per_page": 100, "page": page},
                    headers=self._headers(),
                )
                res.raise_for_status()
                data = res.json()
                batch = data["repositories"]
                repositories.extend(batch)
                if len(batch) < 100:
                    if len(repositories) < data.get("total_count", len(repositories)):
                        raise ValueError("Incomplete GitHub repository listing; retry synchronization")
                    return repositories
                page += 1

    async def get_file_contents(
        self,
        repo_full_name: str,
        path: str,
        ref: str | None = None,
    ) -> dict[str, Any] | None:
        """Retrieves raw or base64 file content from GitHub repository."""
        await self._ensure_token()
        params = {"ref": ref} if ref else {}
        url = f"{self.base_url}/repos/{repo_full_name}/contents/{path.lstrip('/')}"
        async with httpx.AsyncClient(timeout=30.0) as client:
            res = await client.get(url, params=params, headers=self._headers())
            if res.status_code == 200:
                return cast(dict[str, Any], res.json())
        return None

    async def get_issue(self, repo_full_name: str, issue_number: int) -> dict[str, Any] | None:
        """Fetches issue details by number."""
        await self._ensure_token()
        url = f"{self.base_url}/repos/{repo_full_name}/issues/{issue_number}"
        async with httpx.AsyncClient(timeout=30.0) as client:
            res = await client.get(url, headers=self._headers())
            if res.status_code == 200:
                return cast(dict[str, Any], res.json())
        return None

    async def get_pull_request(self, repo_full_name: str, pr_number: int) -> dict[str, Any] | None:
        """Fetches pull request details by number."""
        await self._ensure_token()
        url = f"{self.base_url}/repos/{repo_full_name}/pulls/{pr_number}"
        async with httpx.AsyncClient(timeout=30.0) as client:
            res = await client.get(url, headers=self._headers())
            if res.status_code == 200:
                return cast(dict[str, Any], res.json())
        return None

    async def get_check_runs(self, repo_full_name: str, ref: str) -> list[dict[str, Any]]:
        """Retrieves check runs and CI status for a commit SHA."""
        await self._ensure_token()
        url = f"{self.base_url}/repos/{repo_full_name}/commits/{ref}/check-runs"
        async with httpx.AsyncClient(timeout=30.0) as client:
            res = await client.get(url, headers=self._headers())
            if res.status_code == 200:
                data = res.json()
                return cast(list[dict[str, Any]], data.get("check_runs", []))
        return []

    async def get_ci_state(self, repo_full_name: str, ref: str) -> dict[str, Any]:
        """Reads check runs and legacy commit statuses for a commit.

        Unlike ``get_check_runs`` this raises on HTTP errors, so a failed read is never
        mistaken for "no CI configured".
        """
        await self._ensure_token()
        async with httpx.AsyncClient(timeout=30.0) as client:
            runs = await client.get(
                f"{self.base_url}/repos/{repo_full_name}/commits/{ref}/check-runs",
                params={"per_page": 100},
                headers=self._headers(),
            )
            runs.raise_for_status()
            combined = await client.get(
                f"{self.base_url}/repos/{repo_full_name}/commits/{ref}/status",
                headers=self._headers(),
            )
            combined.raise_for_status()
        status = combined.json()
        return {
            "check_runs": runs.json().get("check_runs", []),
            "status_state": status.get("state"),
            "status_total": int(status.get("total_count") or 0),
        }

    async def get_workflow_runs(self, repo_full_name: str) -> list[dict[str, Any]]:
        """Retrieves GitHub Actions workflow runs."""
        await self._ensure_token()
        url = f"{self.base_url}/repos/{repo_full_name}/actions/runs"
        async with httpx.AsyncClient(timeout=30.0) as client:
            res = await client.get(url, headers=self._headers())
            if res.status_code == 200:
                data = res.json()
                return cast(list[dict[str, Any]], data.get("workflow_runs", []))
            detail = res.text[:200]
            with contextlib.suppress(Exception):
                detail = res.json().get("message", detail)
            raise RuntimeError(f"GitHub Actions API error (HTTP {res.status_code}): {detail}")

    async def get_workflow_run(self, repo_full_name: str, run_id: int) -> dict[str, Any] | None:
        """Fetches a single workflow run (status, conclusion, head SHA, attempt)."""
        await self._ensure_token()
        url = f"{self.base_url}/repos/{repo_full_name}/actions/runs/{run_id}"
        async with httpx.AsyncClient(timeout=30.0) as client:
            res = await client.get(url, headers=self._headers())
            if res.status_code == 200:
                return cast(dict[str, Any], res.json())
        return None

    async def get_workflow_jobs(self, repo_full_name: str, run_id: int) -> list[dict[str, Any]]:
        """Lists jobs for a workflow run, including failed-step metadata."""
        await self._ensure_token()
        url = f"{self.base_url}/repos/{repo_full_name}/actions/runs/{run_id}/jobs"
        async with httpx.AsyncClient(timeout=30.0) as client:
            res = await client.get(url, headers=self._headers())
            if res.status_code == 200:
                data = res.json()
                return cast(list[dict[str, Any]], data.get("jobs", []))
        return []

    async def download_job_logs(self, repo_full_name: str, job_id: int) -> str:
        """Downloads job logs (redirects to a short-lived signed URL)."""
        await self._ensure_token()
        url = f"{self.base_url}/repos/{repo_full_name}/actions/jobs/{job_id}/logs"
        async with httpx.AsyncClient(timeout=60.0, follow_redirects=True) as client:
            res = await client.get(url, headers=self._headers())
            if res.status_code != 200:
                return ""
            return res.text[:300000]


class MockGitHubBroker:
    """Mock GitHub Broker tracking branches and PRs for offline test verification."""

    def __init__(self) -> None:
        self.branches: dict[str, set[str]] = {}  # repo -> set of branches
        self.pull_requests: dict[str, list[dict[str, Any]]] = {}  # repo -> list of PRs
        self.reviews: dict[str, list[dict[str, Any]]] = {}  # repo -> list of PR reviews
        self.comments: dict[str, list[dict[str, Any]]] = {}  # repo -> list of issue/PR comments
        self.posted_fingerprints: set[str] = set()
        self.simulate_network_failure_once: bool = False
        self.ci_states: dict[tuple[str, str], dict[str, Any]] = {}  # (repo, ref) -> CI state

    async def list_repositories(self) -> list[dict[str, Any]]:
        return [{"full_name": repo, "default_branch": "main"} for repo in self.branches]

    async def get_file_contents(
        self,
        repo_full_name: str,
        path: str,
        ref: str | None = None,
    ) -> dict[str, Any] | None:
        return {"path": path, "content": "mock content", "encoding": "utf-8"}

    async def get_issue(self, repo_full_name: str, issue_number: int) -> dict[str, Any] | None:
        return {"number": issue_number, "title": f"Mock Issue #{issue_number}", "body": "Mock issue body"}

    async def get_pull_request(self, repo_full_name: str, pr_number: int) -> dict[str, Any] | None:
        prs = self.pull_requests.get(repo_full_name, [])
        for pr in prs:
            if pr.get("number") == pr_number:
                return pr
        return None

    async def get_check_runs(self, repo_full_name: str, ref: str) -> list[dict[str, Any]]:
        return []

    async def get_ci_state(self, repo_full_name: str, ref: str) -> dict[str, Any]:
        return self.ci_states.get(
            (repo_full_name, ref), {"check_runs": [], "status_state": "pending", "status_total": 0}
        )

    async def get_workflow_runs(self, repo_full_name: str) -> list[dict[str, Any]]:
        return []

    async def get_workflow_run(self, repo_full_name: str, run_id: int) -> dict[str, Any] | None:
        return None

    async def get_workflow_jobs(self, repo_full_name: str, run_id: int) -> list[dict[str, Any]]:
        return []

    async def download_job_logs(self, repo_full_name: str, job_id: int) -> str:
        return ""

    async def create_task_branch(self, repo_full_name: str, branch_name: str, base_sha: str) -> str:
        settings = get_settings()
        if not settings.enable_github_write_actions:
            raise PermissionError(
                "GITHUB_WRITE_ACTIONS_DISABLED: External GitHub writes are disabled by policy."
            )
        if branch_name.lower() in ("main", "master", "release", "prod", "production"):
            raise PermissionError(f"Protected branch write prohibited: '{branch_name}'")

        if repo_full_name not in self.branches:
            self.branches[repo_full_name] = set()
        self.branches[repo_full_name].add(branch_name)
        logger.info(
            "Created task branch on GitHub",
            extra={"repo": repo_full_name, "branch": branch_name, "sha": base_sha},
        )
        return branch_name

    async def commit_and_push_changes(
        self,
        repo_full_name: str,
        branch_name: str,
        commit_message: str,
        changed_files: dict[str, str],
        deleted_files: list[str] | None = None,
    ) -> str:
        """Simulates committing and pushing changes in mock environment."""
        settings = get_settings()
        if not settings.enable_github_write_actions:
            raise PermissionError(
                "GITHUB_WRITE_ACTIONS_DISABLED: External GitHub writes are disabled by policy."
            )
        if branch_name.lower() in ("main", "master", "release", "prod", "production"):
            raise PermissionError(f"Protected branch write prohibited: '{branch_name}'")
        if not changed_files and not deleted_files:
            raise ValueError("NO_CHANGED_FILES: Nothing to commit.")

        if repo_full_name not in self.branches:
            self.branches[repo_full_name] = set()
        self.branches[repo_full_name].add(branch_name)
        simulated_sha = f"mock_commit_{len(self.pull_requests.get(repo_full_name, [])) + 1}_{branch_name[:6]}"
        logger.info(
            "Mock committed %s files to %s (sha: %s)",
            len(changed_files),
            branch_name,
            simulated_sha,
        )
        return simulated_sha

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
        settings = get_settings()
        if not settings.enable_github_write_actions:
            raise PermissionError(
                "GITHUB_WRITE_ACTIONS_DISABLED: External GitHub writes are disabled by policy."
            )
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
    """Returns a GitHub broker appropriate for the environment.

    Production *requires* GitHub App credentials so every write can be scoped to a
    short-lived installation token. The Mock broker is prohibited in production.
    """
    settings = get_settings()
    has_app = bool(
        settings.github_app_id and (settings.github_app_private_key or settings.github_private_key_path)
    )
    if settings.app_env == "production":
        if not has_app:
            raise RuntimeError(
                "GITHUB_NOT_CONFIGURED: Production requires GitHub App credentials "
                "(GITHUB_APP_ID and GITHUB_APP_PRIVATE_KEY). PAT-only and Mock brokers "
                "are prohibited in production."
            )
        return RealGitHubBroker()

    if settings.github_token or has_app:
        return RealGitHubBroker()

    return MockGitHubBroker()


def get_github_broker_for_installation(installation_id: int) -> RealGitHubBroker:
    """Builds an installation-scoped broker for a specific GitHub App installation."""
    return RealGitHubBroker(installation_id=int(installation_id))
