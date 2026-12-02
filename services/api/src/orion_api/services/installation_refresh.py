"""Keeps stored GitHub App installation permissions in step with GitHub.

Hosted deployments learn about permission changes from webhooks. A personal computer cannot
receive webhooks, so the background app polls GitHub instead. Delivery refuses to write
unless the stored permissions show ``contents`` and ``pull_requests`` write access.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any

import httpx
from orion_api.config import get_settings
from orion_api.db.models import Installation
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

GITHUB_API = "https://api.github.com"


async def fetch_installation(github_installation_id: int) -> dict[str, Any] | None:
    """Reads one installation as the GitHub App. Returns None if the App is not configured."""
    from orion_api.services.github_configuration import read_app_private_key
    from orion_worker.github_broker import generate_github_app_jwt

    settings = get_settings()
    if not settings.github_app_id:
        return None
    try:
        token = generate_github_app_jwt(str(settings.github_app_id), read_app_private_key(settings))
    except Exception:
        logger.warning("GitHub App credentials could not be read; skipping installation refresh")
        return None
    async with httpx.AsyncClient(timeout=20.0) as client:
        response = await client.get(
            f"{GITHUB_API}/app/installations/{github_installation_id}",
            headers={"Accept": "application/vnd.github+json", "Authorization": f"Bearer {token}"},
        )
    if response.status_code != 200:
        logger.warning("GitHub returned HTTP %s for installation refresh", response.status_code)
        return None
    data = response.json()
    return data if isinstance(data, dict) else None


async def refresh_installation_permissions(
    db: AsyncSession,
    *,
    fetch: Callable[[int], Awaitable[dict[str, Any] | None]] | None = None,
) -> int:
    """Updates permissions and suspension state of verified installations. Returns rows changed."""
    fetcher = fetch or fetch_installation
    installations = (
        (
            await db.execute(
                select(Installation).where(Installation.active.is_(True), Installation.verified_at.is_not(None))
            )
        )
        .scalars()
        .all()
    )
    changed = 0
    for installation in installations:
        try:
            data = await fetcher(int(installation.github_installation_id))
        except Exception:
            logger.exception("Installation refresh failed for %s", installation.github_installation_id)
            continue
        if not data:
            continue
        permissions = data.get("permissions")
        if isinstance(permissions, dict) and permissions != (installation.permissions_json or {}):
            installation.permissions_json = dict(permissions)
            changed += 1
        suspended = bool(data.get("suspended_at"))
        if suspended and installation.suspended_at is None:
            installation.suspended_at = datetime.utcnow()
            changed += 1
        elif not suspended and installation.suspended_at is not None:
            installation.suspended_at = None
            changed += 1
    if changed:
        await db.commit()
    return changed
