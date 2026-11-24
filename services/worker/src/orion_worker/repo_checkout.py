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

# Hard limits protect the privileged control plane from decompression bombs and
# cross-repository archive tricks.
MAX_ARCHIVE_BYTES = 100 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 512 * 1024 * 1024
MAX_ARCHIVE_MEMBERS = 50_000
MAX_PATH_DEPTH = 64
MAX_COMPRESSION_RATIO = 200


class RepositoryCheckoutError(RuntimeError):
    """Raised when an exact commit cannot be materialized safely."""


def _safe_extract(
    archive: tarfile.TarFile,
    destination: Path,
    *,
    compressed_bytes: int | None = None,
) -> None:
    """Extracts a tarball without allowing unsafe members or resource exhaustion."""
    destination = destination.resolve()
    members = archive.getmembers()
    if len(members) > MAX_ARCHIVE_MEMBERS:
        raise RepositoryCheckoutError(
            f"Archive contains {len(members)} members (limit {MAX_ARCHIVE_MEMBERS})."
        )

    total_size = 0
    for member in members:
        member_path = (destination / member.name).resolve()
        try:
            member_path.relative_to(destination)
        except ValueError as exc:
            raise RepositoryCheckoutError(f"Unsafe path in repository archive: {member.name}") from exc
        if member.issym() or member.islnk():
            # Links can escape the extraction root or alias sensitive host files.
            raise RepositoryCheckoutError(
                f"Archive contains a link member, which is prohibited: {member.name}"
            )
        if not (member.isfile() or member.isdir()):
            raise RepositoryCheckoutError(
                f"Archive contains a non-regular member, which is prohibited: {member.name}"
            )
        depth = len([part for part in member.name.replace("\\", "/").split("/") if part])
        if depth > MAX_PATH_DEPTH:
            raise RepositoryCheckoutError(
                f"Archive path exceeds maximum depth {MAX_PATH_DEPTH}: {member.name}"
            )
        total_size += int(member.size or 0)
        if total_size > MAX_UNCOMPRESSED_BYTES:
            raise RepositoryCheckoutError(
                f"Archive exceeds maximum uncompressed size {MAX_UNCOMPRESSED_BYTES} bytes."
            )

    if compressed_bytes and compressed_bytes > 0:
        ratio = total_size / compressed_bytes
        if ratio > MAX_COMPRESSION_RATIO:
            raise RepositoryCheckoutError(
                f"Archive compression ratio {ratio:.1f} exceeds limit {MAX_COMPRESSION_RATIO}."
            )

    for member in members:
        if member.isdir():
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
        raise RepositoryCheckoutError("INSTALLATION_TOKEN_REQUIRED: Repository snapshots require installation authentication.")

    target_dir = Path(tempfile.mkdtemp(prefix="orion-checkout-", dir=str(base_dir) if base_dir else None))
    archive_path = target_dir / "snapshot.tar.gz"
    url = f"https://api.github.com/repos/{repo_full_name}/tarball/{sha}"

    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "ORION-Autonomous-Platform",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    try:
        async with (
            httpx.AsyncClient(timeout=120.0, follow_redirects=True) as client,
            client.stream(
                "GET",
                url,
                headers=headers,
            ) as response,
        ):
            response.raise_for_status()
            content_length = response.headers.get("content-length")
            if content_length and content_length.isdigit() and int(content_length) > MAX_ARCHIVE_BYTES:
                raise RepositoryCheckoutError(
                    f"Archive content-length {content_length} exceeds {MAX_ARCHIVE_BYTES} bytes."
                )
            written = 0
            with archive_path.open("wb") as handle:
                async for chunk in response.aiter_bytes():
                    written += len(chunk)
                    if written > MAX_ARCHIVE_BYTES:
                        raise RepositoryCheckoutError(f"Archive download exceeded {MAX_ARCHIVE_BYTES} bytes.")
                    handle.write(chunk)

        compressed_bytes = archive_path.stat().st_size
        extract_dir = target_dir / "repo"
        extract_dir.mkdir(parents=True, exist_ok=True)
        with tarfile.open(archive_path, "r:gz") as archive:
            _safe_extract(archive, extract_dir, compressed_bytes=compressed_bytes)

        # GitHub tarballs wrap contents in a single top-level directory.
        entries = [p for p in extract_dir.iterdir() if p.name != ".git"]
        if len(entries) == 1 and entries[0].is_dir():
            return str(entries[0])
        return str(extract_dir)
    except Exception as exc:
        shutil.rmtree(target_dir, ignore_errors=True)
        # Redirect URLs in HTTP exceptions can carry signed download parameters.
        cause = f"GitHub HTTP {exc.response.status_code}" if isinstance(exc, httpx.HTTPStatusError) else type(exc).__name__
        logger.error("Failed to materialize %s at %s (%s)", repo_full_name, sha, cause)
        if isinstance(exc, RepositoryCheckoutError):
            raise
        raise RepositoryCheckoutError(
            f"CHECKOUT_FAILED: Could not materialize {repo_full_name}@{sha[:12]} ({cause})"
        ) from None
    finally:
        if archive_path.exists():
            archive_path.unlink(missing_ok=True)
