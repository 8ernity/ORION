"""Load and decrypt only the effective workspace's provider credentials."""

from __future__ import annotations

import logging
import os
from typing import TYPE_CHECKING

from orion_api.auth.crypto import decrypt_token
from orion_api.db.models import ProviderCredential
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

if TYPE_CHECKING:
    from orion_orchestrator.providers.scoped import WorkspaceProviderCredential

logger = logging.getLogger(__name__)


async def load_workspace_provider_credentials(
    db: AsyncSession,
    workspace_id: str,
) -> list[WorkspaceProviderCredential]:
    """Returns decrypted credentials belonging exclusively to ``workspace_id``.

    A credential row with ``workspace_id IS NULL`` is deliberately ignored for
    tenant execution: it is a legacy/global row and must not leak into a tenant.
    """
    stmt = select(ProviderCredential).where(
        ProviderCredential.workspace_id == str(workspace_id),
        ProviderCredential.is_active.is_(True),
    )
    from orion_orchestrator.providers.catalog import get_provider_spec
    from orion_orchestrator.providers.scoped import WorkspaceProviderCredential

    result = await db.execute(stmt)
    credentials: list[WorkspaceProviderCredential] = []
    for row in result.scalars().all():
        try:
            api_key = decrypt_token(row.encrypted_key)
        except Exception as exc:  # noqa: BLE001 - a broken row must not leak
            logger.error(
                "Could not decrypt provider credential %s for workspace %s: %s",
                row.id,
                workspace_id,
                type(exc).__name__,
            )
            continue
        spec = get_provider_spec(row.provider)
        if not api_key and not (spec and spec.auth_method == "optional_local" and row.base_url):
            continue
        account_id = row.account_id
        if row.provider == "cloudflare" and not account_id:
            account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID")
        credentials.append(
            WorkspaceProviderCredential(
                provider=row.provider,
                api_key=api_key or "__local_no_key__",
                base_url=row.base_url,
                account_id=account_id,
                extra_config=row.extra_config_json or {},
            )
        )
    return credentials
