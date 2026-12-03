"""Authorized, commit-pinned repository reads in the control plane.

Only file data and evidence leave this service. Installation credentials never
enter model arguments, session records, or repository execution environments.
"""

from __future__ import annotations

import base64
import hashlib
import re
import time
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import quote

import httpx
from fastapi import HTTPException
from orion_api.auth.dependencies import verify_workspace_access
from orion_api.db.models import Installation, Repository, Session, User
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

SHA_PATTERN = re.compile(r"^[0-9a-f]{40}$")
MAX_FILE_BYTES = 1024 * 1024
MAX_FALLBACK_TREE_ENTRIES = 250_000


class RepositorySourceError(RuntimeError):
    def __init__(self, code: str, message: str, status_code: int = 502, **context: Any) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.detail = {"code": code, "message": message, **context}

    def http_error(self) -> HTTPException:
        return HTTPException(status_code=self.status_code, detail=self.detail)


class RepositorySource:
    def __init__(self, repo: Repository, installation: Installation, sha: str | None = None) -> None:
        if (
            not installation.active or not installation.verified_at or installation.suspended_at
            or repo.installation_id != installation.id
            or repo.workspace_id != installation.workspace_id
        ):
            raise RepositorySourceError("INSTALLATION_NOT_AUTHORIZED", "Repository installation is inactive or unverified.", 403)
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo.full_name):
            raise RepositorySourceError("INVALID_REPOSITORY_NAME", "Invalid repository name.", 400)
        self.repo = repo
        self.installation = installation
        self.sha = sha
        from orion_worker.github_broker import RealGitHubBroker

        self.broker = RealGitHubBroker(
            installation_id=int(installation.github_installation_id),
            repository_ids=[int(repo.github_repo_id)], permissions={"contents": "read"},
        )
        self.files: dict[str, dict[str, Any]] | None = None
        self.accessed: list[dict[str, Any]] = []

    async def _headers(self) -> dict[str, str]:
        try:
            await self.broker._ensure_token()
            if self.broker._token_installation_id != int(self.installation.github_installation_id):
                raise ValueError("No scoped installation token")
            return dict(self.broker._headers())
        except httpx.HTTPStatusError as exc:
            raise RepositorySourceError(
                "GITHUB_INSTALLATION_AUTH_FAILED", "GitHub rejected installation authentication.",
                github_status=exc.response.status_code,
            ) from exc
        except Exception as exc:
            raise RepositorySourceError(
                "GITHUB_INSTALLATION_AUTH_FAILED", "Unable to obtain an installation token. Check the shared App configuration.",
            ) from exc

    async def _get(self, suffix: str, **params: Any) -> dict[str, Any]:
        headers = await self._headers()
        path_suffix = f"/{suffix.lstrip('/')}" if suffix else ""
        url = f"https://api.github.com/repos/{self.repo.full_name}{path_suffix}"
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.get(url, headers=headers, params=params)
            response.raise_for_status()
            result = response.json()
            if not isinstance(result, dict):
                raise ValueError("Expected a GitHub object")
            return result
        except httpx.HTTPStatusError as exc:
            raise RepositorySourceError(
                "GITHUB_SOURCE_HTTP_ERROR", "GitHub could not serve the authorized repository source.",
                github_status=exc.response.status_code, repo_id=self.repo.id, commit_sha=self.sha,
            ) from exc
        except (httpx.RequestError, ValueError) as exc:
            raise RepositorySourceError(
                "GITHUB_SOURCE_UNAVAILABLE", "GitHub source retrieval failed.", repo_id=self.repo.id, commit_sha=self.sha,
            ) from exc

    async def pin(self) -> str:
        if self.sha and not SHA_PATTERN.fullmatch(self.sha):
            raise RepositorySourceError("INVALID_PINNED_COMMIT", "A complete commit SHA is required.", 409)
        ref = self.sha or self.repo.default_branch or "main"
        identity = await self._get("")
        if identity.get("id") != self.repo.github_repo_id:
            raise RepositorySourceError("REPOSITORY_ID_MISMATCH", "GitHub returned a different repository identity. Synchronize the installation before continuing.", 409)
        commit = await self._get(f"commits/{quote(ref, safe='')}")
        resolved = str(commit.get("sha", ""))
        if not SHA_PATTERN.fullmatch(resolved) or (self.sha and resolved != self.sha):
            raise RepositorySourceError("COMMIT_MISMATCH", "GitHub returned an unexpected commit.", 409)
        self.sha = resolved
        return resolved

    async def _load_files(self, commit: str) -> dict[str, dict[str, Any]]:
        pending = [("", commit)]
        files: dict[str, dict[str, Any]] = {}
        deadline = time.monotonic() + 90
        entries = 0
        while pending:
            if time.monotonic() > deadline:
                raise RepositorySourceError("SOURCE_TREE_TIMEOUT", "Timed out listing the pinned GitHub tree.", 504, commit_sha=commit)
            prefix, sha = pending.pop()
            result = await self._get(f"git/trees/{sha}", recursive="1")
            expand = bool(result.get("truncated"))
            if expand:
                # Discard the partial recursive result. List immediate children at
                # the same immutable ref and expand only their pinned subtrees.
                result = await self._get(f"git/trees/{sha}")
                if result.get("truncated"):
                    raise RepositorySourceError("SOURCE_TREE_TRUNCATED", "GitHub omitted entries from a single pinned directory.", 422, path=prefix, commit_sha=commit)
            children = result.get("tree")
            if not isinstance(children, list):
                raise RepositorySourceError("INVALID_SOURCE_TREE", "GitHub did not return a tree listing.", commit_sha=commit)
            entries += len(children)
            if entries > MAX_FALLBACK_TREE_ENTRIES:
                raise RepositorySourceError("SOURCE_TREE_TOO_LARGE", "The pinned tree exceeds the source inspection limit.", 413, commit_sha=commit)
            for item in children:
                path = prefix + item["path"]
                if item.get("type") == "blob" and item.get("mode") in ("100644", "100755"):
                    files[path] = item
                elif expand and item.get("type") == "tree" and item.get("mode") == "040000":
                    if not SHA_PATTERN.fullmatch(str(item.get("sha", ""))):
                        raise RepositorySourceError("INVALID_SOURCE_TREE", "GitHub returned an invalid subtree SHA.", path=path)
                    pending.append((path + "/", item["sha"]))
        if not files:
            raise RepositorySourceError("SOURCE_EMPTY", "The pinned repository contains no regular source files.", 422)
        return files

    async def _file_index(self) -> dict[str, dict[str, Any]]:
        if self.files is None:
            self.files = await self._load_files(self.sha or await self.pin())
        return self.files

    async def tree(self) -> dict[str, Any]:
        files = await self._file_index()
        return {
            "repo_id": self.repo.id, "repository": self.repo.full_name, "commit_sha": self.sha,
            "files": [{"path": p, "sha": f["sha"], "size": f.get("size", 0)} for p, f in files.items()],
        }

    async def read_file(self, path: str) -> dict[str, Any]:
        if not path or "\\" in path or PurePosixPath(path).is_absolute() or any(p in ("..", ".", "") for p in path.split("/")):
            raise RepositorySourceError("INVALID_SOURCE_PATH", "Use a relative repository file path.", 400)
        entry = (await self._file_index()).get(path)
        if entry is None:
            raise RepositorySourceError("SOURCE_FILE_NOT_FOUND", "File does not exist in the pinned source tree.", 404, path=path)
        if entry.get("size", 0) > MAX_FILE_BYTES:
            raise RepositorySourceError("SOURCE_FILE_TOO_LARGE", "File exceeds the source inspection limit.", 413, path=path)
        blob = await self._get(f"git/blobs/{entry['sha']}")
        if blob.get("encoding") != "base64" or blob.get("size", 0) > MAX_FILE_BYTES:
            raise RepositorySourceError("UNSUPPORTED_SOURCE_FILE", "GitHub returned unsupported file content.", 422, path=path)
        try:
            data = base64.b64decode("".join(blob.get("content", "").split()), validate=True)
            content = data.decode("utf-8")
        except (ValueError, UnicodeError) as exc:
            raise RepositorySourceError("SOURCE_FILE_NOT_TEXT", "File is not valid UTF-8 text.", 422, path=path) from exc
        digest = hashlib.sha1(f"blob {len(data)}\0".encode() + data, usedforsecurity=False).hexdigest()
        if len(data) > MAX_FILE_BYTES or digest != entry["sha"]:
            raise RepositorySourceError("SOURCE_BLOB_MISMATCH", "File content does not match the pinned tree.", 502, path=path)
        evidence = {"path": path, "blob_sha": digest, "commit_sha": self.sha, "bytes": len(data)}
        self.accessed.append(evidence)
        return {**evidence, "content": content}

    async def snapshot(self, *, base_dir: str | None = None) -> str:
        from orion_worker.repo_checkout import RepositoryCheckoutError, fetch_repository_at_sha

        await self._file_index()
        await self._headers()
        try:
            return str(await fetch_repository_at_sha(
                repo_full_name=self.repo.full_name, sha=str(self.sha), token=self.broker.auth_token, base_dir=base_dir,
            ))
        except RepositoryCheckoutError as exc:
            raise RepositorySourceError("REPOSITORY_SNAPSHOT_FAILED", str(exc), repo_id=self.repo.id, commit_sha=self.sha) from exc

    def context(self) -> dict[str, Any]:
        return {
            "repo_id": self.repo.id, "workspace_id": self.repo.workspace_id,
            "full_name": self.repo.full_name, "default_branch": self.repo.default_branch,
            "pinned_sha": self.sha, "source_file_count": len(self.files or {}),
        }


async def session_source(session: Session, user: User, db: AsyncSession) -> RepositorySource | None:
    await verify_workspace_access(session.workspace_id, user, db)
    if not session.repo_id:
        return None
    row = (await db.execute(
        select(Repository, Installation).join(Installation, Repository.installation_id == Installation.id)
        .where(Repository.id == session.repo_id, Repository.workspace_id == session.workspace_id)
    )).first()
    if not row:
        raise RepositorySourceError("SESSION_REPOSITORY_UNAVAILABLE", "The session repository is no longer authorized in this workspace.", 403)
    source = RepositorySource(row[0], row[1], session.pinned_commit_sha)
    resolved = await source.pin()
    if session.pinned_commit_sha is None:
        await db.execute(update(Session).where(Session.id == session.id, Session.pinned_commit_sha.is_(None)).values(pinned_commit_sha=resolved))
        await db.commit()
        await db.refresh(session)
        if session.pinned_commit_sha != resolved:
            source = RepositorySource(row[0], row[1], session.pinned_commit_sha)
            await source.pin()
    await source.tree()
    return source
