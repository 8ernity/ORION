"""Materialize an exact repository commit into an isolated working directory.

ORION must diagnose the *exact* failing commit, never an arbitrary default branch
tip. This module downloads GitHub's tarball for a specific SHA using a short-lived
installation token and extracts it with path-traversal protections.
"""

from __future__ import annotations

import logging
import re
import shutil
import tarfile
import tempfile
from pathlib import Path

import httpx

logger = logging.getLogger(__name__)

_SHA_RE = re.compile(r"^[0-9a-fA-F]{40}$")


class RepositoryCheckoutError(RuntimeError):
    """Raised when an exact commit cannot be materialized safely."""


def _safe_extract(archive: tarfile.TarFile, destination: Path) -> None:
    """Extracts a tarball without allowing absolute paths or parent traversal."""
    destination = destination.resolve()
    for member in archive.getmembers():
        member_path = (destination / member.name).resolve()
        try:
            member_path.relative_to(destination)
        except ValueError as exc:
            raise RepositoryCheckoutError(
                f"Unsafe path in repository archive: {member.name}"
            ) from exc
        if member.issym() or member.islnk():
            # Links can escape the extraction root; refuse them entirely.
            continue
        if not (member.isfile() or member.isdir()):
            continue
        archive.extract(member, path=destination, set_attrs=False)


async def fetch_repository_at_sha(
    *,
    repo_full_name: str,
    sha: str,
    token: str,
    base_dir: str | Path | None = None,
) -> str:
    """Downloads and extracts the repository at exactly ``sha``.

    Returns the path to the extracted repository root.
    """
    if not _SHA_RE.match(sha or ""):
        raise RepositoryCheckoutError(f"Invalid commit SHA for checkout: {sha!r}")
    if not token:
        raise RepositoryCheckoutError("A short-lived GitHub installation token is required")

    target_dir = Path(
        tempfile.mkdtemp(prefix="orion-checkout-", dir=str(base_dir) if base_dir else None)
    )
    archive_path = target_dir / "snapshot.tar.gz"
    url = f"https://api.github.com/repos/{repo_full_name}/tarball/{sha}"

    try:
        async with httpx.AsyncClient(timeout=120.0, follow_redirects=True) as client, client.stream(
            "GET",
            url,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "User-Agent": "ORION-Autonomous-Platform",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        ) as response:
            response.raise_for_status()
            with archive_path.open("wb") as handle:
                async for chunk in response.aiter_bytes():
                    handle.write(chunk)

        extract_dir = target_dir / "repo"
        extract_dir.mkdir(parents=True, exist_ok=True)
        with tarfile.open(archive_path, "r:gz") as archive:
            _safe_extract(archive, extract_dir)

        # GitHub tarballs wrap contents in a single top-level directory.
        entries = [p for p in extract_dir.iterdir() if p.name != ".git"]
        if len(entries) == 1 and entries[0].is_dir():
            return str(entries[0])
        return str(extract_dir)
    except Exception as exc:
        shutil.rmtree(target_dir, ignore_errors=True)
        logger.error("Failed to materialize %s at %s: %s", repo_full_name, sha, exc)
        raise RepositoryCheckoutError(
            f"CHECKOUT_FAILED: Could not materialize {repo_full_name}@{sha[:12]}"
        ) from exc
    finally:
        if archive_path.exists():
            archive_path.unlink(missing_ok=True)
