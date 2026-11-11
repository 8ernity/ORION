"""Authentication dependencies, session resolution, and RBAC authorization gates."""

from collections.abc import Callable
from typing import Any

from fastapi import Cookie, Depends, Header, HTTPException, Request, status
from orion_contracts.models import UserRole
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from orion_api.auth.session import verify_csrf_token, verify_token
from orion_api.config import get_settings
from orion_api.db.models import User, WorkspaceMember
from orion_api.db.session import get_db

# Numerical role hierarchy for comparative authorization checks
ROLE_HIERARCHY: dict[str, int] = {
    UserRole.VIEWER.value: 1,
    UserRole.MAINTAINER.value: 2,
    UserRole.ADMIN.value: 3,
    UserRole.OWNER.value: 4,
}


def has_sufficient_role(user_role: str, required_role: UserRole) -> bool:
    """Returns True if user_role meets or exceeds required_role in privilege level."""
    user_level = ROLE_HIERARCHY.get(user_role, 0)
    required_level = ROLE_HIERARCHY.get(required_role.value, 99)
    return user_level >= required_level


async def get_current_user(
    request: Request,
    authorization: str | None = Header(None, alias="Authorization"),
    orion_session: str | None = Cookie(None),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Resolves and authenticates current user from session cookie or Bearer token."""
    settings = get_settings()

    token: str | None = None
    if orion_session:
        token = orion_session
    elif authorization and authorization.startswith("Bearer "):
        token = authorization[len("Bearer ") :].strip()

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials were not provided",
        )

    payload = verify_token(token, settings.session_secret)
    user_id = payload.get("user_id")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session payload missing user identifier",
        )

    stmt = select(User).where(User.id == str(user_id))
    result = await db.execute(stmt)
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated user account no longer exists",
        )

    return user


def require_role(min_role: UserRole) -> Callable[..., Any]:
    """Dependency factory enforcing minimum required role in workspace."""

    async def role_checker(
        request: Request,
        current_user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> WorkspaceMember:
        workspace_id = request.path_params.get("workspace_id") or request.query_params.get("workspace_id")

        if not workspace_id:
            # If repo_id is in path, lookup repo to find workspace_id
            repo_id = request.path_params.get("repo_id") or request.query_params.get("repo_id")
            if repo_id:
                from orion_api.db.models import Repository

                repo_stmt = select(Repository.workspace_id).where(Repository.id == str(repo_id))
                repo_res = await db.execute(repo_stmt)
                workspace_id = repo_res.scalar_one_or_none()

        if not workspace_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Workspace context required for role verification",
            )

        # Query membership
        stmt = select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == str(workspace_id),
            WorkspaceMember.user_id == current_user.id,
        )
        result = await db.execute(stmt)
        membership = result.scalar_one_or_none()

        if not membership:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="User is not a member of the requested workspace",
            )

        if not has_sufficient_role(membership.role, min_role):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Operation requires '{min_role.value}' role, user has '{membership.role}'",
            )

        return membership

    return role_checker


async def verify_csrf_middleware(
    request: Request,
    x_csrf_token: str | None = Header(None, alias="X-CSRF-Token"),
    orion_session: str | None = Cookie(None),
) -> None:
    """Enforces CSRF token check on state-mutating requests when using cookie authentication."""
    if request.method in ("POST", "PUT", "DELETE", "PATCH") and orion_session:
        settings = get_settings()
        if not verify_csrf_token(x_csrf_token, orion_session, settings.csrf_secret):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="CSRF token validation failed",
            )
