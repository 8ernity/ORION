"""Authentication dependencies, session resolution, and RBAC authorization gates."""

from collections.abc import Callable
from typing import Any

from fastapi import Cookie, Depends, Header, HTTPException, Request, status
from orion_contracts.models import UserRole
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from orion_api.auth.server_sessions import validate_auth_session
from orion_api.auth.session import verify_csrf_token, verify_token
from orion_api.auth.supabase import get_or_create_supabase_user, is_supabase_jwt, verify_supabase_token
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
    if authorization and authorization.startswith("Bearer "):
        token = authorization[len("Bearer ") :].strip()
    elif orion_session:
        token = orion_session

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials were not provided",
        )

    # Strip surrounding quotes if cookie value was double-quoted
    clean_token = token.strip('"') if token.startswith('"') and token.endswith('"') else token

    # 1. If explicit Supabase JWT (or synthetic test token strictly in test env), verify via Supabase Auth
    if is_supabase_jwt(clean_token) or (settings.app_env == "test" and clean_token.startswith("sb_mock_")):
        try:
            supabase_data = await verify_supabase_token(clean_token, settings)
            if supabase_data:
                return await get_or_create_supabase_user(db, supabase_data)
        except Exception:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired Supabase authentication credentials",
            ) from None

    # 2. Try native ORION server session verification
    user_id = None
    sid = None
    try:
        payload = verify_token(clean_token, settings.session_secret)
        user_id = payload.get("user_id")
        sid = payload.get("sid")
    except Exception:
        # 3. Fallback: if configured with Supabase and token verification failed, try Supabase once
        if settings.supabase_url:
            try:
                supabase_data = await verify_supabase_token(clean_token, settings)
                if supabase_data:
                    return await get_or_create_supabase_user(db, supabase_data)
            except Exception:
                pass
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid session token or authentication expired",
        ) from None

    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session payload missing user identifier",
        )

    if sid:
        # Server-side session lookup enables immediate revocation.
        await validate_auth_session(db, session_id=str(sid), user_id=str(user_id))
    elif settings.app_env == "production":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session token is not bound to a revocable server-side session",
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


async def get_current_user_optional(
    request: Request,
    authorization: str | None = Header(None, alias="Authorization"),
    orion_session: str | None = Cookie(None),
    db: AsyncSession = Depends(get_db),
) -> User | None:
    """Resolves authenticated user if valid credentials are provided; returns None otherwise."""
    try:
        return await get_current_user(request, authorization, orion_session, db)
    except HTTPException as exc:
        if exc.status_code == status.HTTP_401_UNAUTHORIZED:
            return None
        raise


async def get_user_workspace_ids(user_id: str, db: AsyncSession) -> set[str]:
    """Returns set of workspace IDs that the user is a member of."""
    stmt = select(WorkspaceMember.workspace_id).where(WorkspaceMember.user_id == user_id)
    result = await db.execute(stmt)
    return set(result.scalars().all())


async def verify_workspace_access(
    workspace_id: str,
    user: User,
    db: AsyncSession,
    min_role: UserRole = UserRole.VIEWER,
) -> WorkspaceMember:
    """Explicitly verifies user belongs to workspace_id with at least min_role."""
    stmt = select(WorkspaceMember).where(
        WorkspaceMember.workspace_id == str(workspace_id),
        WorkspaceMember.user_id == user.id,
    )
    result = await db.execute(stmt)
    membership = result.scalar_one_or_none()
    if not membership:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Forbidden: User is not an authorized member of this workspace.",
        )
    if not has_sufficient_role(membership.role, min_role):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Forbidden: Operation requires '{min_role.value}' role, user has '{membership.role}'.",
        )
    return membership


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
            # Check session_id
            session_id = request.path_params.get("session_id")
            if session_id:
                from orion_api.db.models import Session

                s_stmt = select(Session.workspace_id).where(Session.id == str(session_id))
                s_res = await db.execute(s_stmt)
                workspace_id = s_res.scalar_one_or_none()

        if not workspace_id:
            # Check task_id
            task_id = request.path_params.get("task_id")
            if task_id:
                from orion_api.db.models import Task

                t_stmt = select(Task.workspace_id).where(Task.id == str(task_id))
                t_res = await db.execute(t_stmt)
                workspace_id = t_res.scalar_one_or_none()

        if not workspace_id:
            # Check approval_id
            approval_id = request.path_params.get("approval_id")
            if approval_id:
                from orion_api.db.models import Approval, Run, Task

                a_stmt = (
                    select(Task.workspace_id)
                    .join(Run, Run.id == Approval.run_id)
                    .join(Task, Task.id == Run.task_id)
                    .where(Approval.id == str(approval_id))
                )
                a_res = await db.execute(a_stmt)
                workspace_id = a_res.scalar_one_or_none()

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
        from orion_api.auth.session import token_session_id

        csrf_session_id = token_session_id(orion_session, settings.session_secret) or orion_session
        if not verify_csrf_token(x_csrf_token, csrf_session_id, settings.csrf_secret):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="CSRF token validation failed",
            )
