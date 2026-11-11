"""Repository policy management routes."""

from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from orion_api.db.models import RepoPolicy, Repository
from orion_api.db.session import get_db
from orion_contracts.policy import RepoPolicySpec
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/api/v1/repos", tags=["policies"])


@router.get("/{repo_id}/policy", response_model=RepoPolicySpec)
async def get_repo_policy(repo_id: UUID, db: AsyncSession = Depends(get_db)) -> RepoPolicySpec:
    """Retrieves current active policy specification for a repository."""
    stmt = (
        select(RepoPolicy)
        .where(RepoPolicy.repo_id == str(repo_id))
        .order_by(desc(RepoPolicy.version))
        .limit(1)
    )
    result = await db.execute(stmt)
    policy_row = result.scalar_one_or_none()

    if not policy_row:
        # Return default policy specification
        return RepoPolicySpec()

    return RepoPolicySpec.model_validate(policy_row.policy_json)


@router.put("/{repo_id}/policy", response_model=RepoPolicySpec)
async def update_repo_policy(
    repo_id: UUID,
    new_policy: RepoPolicySpec,
    db: AsyncSession = Depends(get_db),
) -> RepoPolicySpec:
    """Updates repository policy by creating a new versioned policy snapshot."""
    # Verify repository exists
    repo_stmt = select(Repository).where(Repository.id == str(repo_id))
    repo_res = await db.execute(repo_stmt)
    repo = repo_res.scalar_one_or_none()
    if not repo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repository not found")

    # Find highest version
    version_stmt = (
        select(RepoPolicy.version)
        .where(RepoPolicy.repo_id == str(repo_id))
        .order_by(desc(RepoPolicy.version))
        .limit(1)
    )
    ver_res = await db.execute(version_stmt)
    latest_version = ver_res.scalar_one_or_none() or 0
    next_version = latest_version + 1

    policy_data = new_policy.model_dump()
    policy_data["version"] = next_version

    record = RepoPolicy(
        id=str(uuid4()),
        repo_id=str(repo_id),
        version=next_version,
        policy_json=policy_data,
        created_by="admin",
    )
    db.add(record)
    await db.commit()

    return RepoPolicySpec.model_validate(policy_data)
