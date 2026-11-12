"""Repository policy management routes."""

from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from orion_api.auth.dependencies import (
    get_current_user,
    get_user_workspace_ids,
    verify_workspace_access,
)
from orion_api.db.models import RepoPolicy, Repository, User
from orion_api.db.session import get_db
from orion_contracts.models import UserRole
from orion_contracts.policy import RepoPolicySpec
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/api/v1/repos", tags=["policies"])


@router.get("/{repo_id}/policy", response_model=RepoPolicySpec)
async def get_repo_policy(
    repo_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RepoPolicySpec:
    """Retrieves current active policy specification for a repository."""
    target_repo_id = repo_id

    if repo_id == "default":
        # Resolve to first repository in user's accessible workspaces if available
        user_ws_ids = await get_user_workspace_ids(current_user.id, db)
        if user_ws_ids:
            first_repo_stmt = select(Repository).where(Repository.workspace_id.in_(user_ws_ids)).limit(1)
            first_repo_res = await db.execute(first_repo_stmt)
            first_repo = first_repo_res.scalar_one_or_none()
            if first_repo:
                target_repo_id = first_repo.id
            else:
                return RepoPolicySpec()
        else:
            return RepoPolicySpec()

    # Verify repository exists and user belongs to its workspace
    repo_stmt = select(Repository).where(Repository.id == target_repo_id)
    repo_res = await db.execute(repo_stmt)
    repo = repo_res.scalar_one_or_none()
    if repo:
        await verify_workspace_access(repo.workspace_id, current_user, db, min_role=UserRole.VIEWER)

    stmt = (
        select(RepoPolicy)
        .where(RepoPolicy.repo_id == target_repo_id)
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
    repo_id: str,
    new_policy: RepoPolicySpec,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RepoPolicySpec:
    """Updates repository policy by creating a new versioned policy snapshot."""
    target_repo_id = repo_id

    if repo_id == "default":
        # Resolve to first repository in user's accessible workspaces if available
        user_ws_ids = await get_user_workspace_ids(current_user.id, db)
        if user_ws_ids:
            first_repo_stmt = select(Repository).where(Repository.workspace_id.in_(user_ws_ids)).limit(1)
            first_repo_res = await db.execute(first_repo_stmt)
            first_repo = first_repo_res.scalar_one_or_none()
            if first_repo:
                target_repo_id = first_repo.id

    # Verify repository exists
    repo_stmt = select(Repository).where(Repository.id == target_repo_id)
    repo_res = await db.execute(repo_stmt)
    repo = repo_res.scalar_one_or_none()
    if not repo:
        if repo_id == "default":
            # In sandbox or demo mode without enrolled repos, accept policy
            return new_policy
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repository not found")

    # Enforce admin or owner role in repository's workspace
    await verify_workspace_access(repo.workspace_id, current_user, db, min_role=UserRole.ADMIN)

    # Find highest version
    version_stmt = (
        select(RepoPolicy.version)
        .where(RepoPolicy.repo_id == target_repo_id)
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
        repo_id=target_repo_id,
        version=next_version,
        policy_json=policy_data,
        created_by=current_user.id,
    )
    db.add(record)
    await db.commit()

    return RepoPolicySpec.model_validate(policy_data)
