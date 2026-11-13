"""Authentication endpoints for user session and identity resolution."""

from uuid import uuid4

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from orion_api.auth.dependencies import get_current_user
from orion_api.auth.server_sessions import create_auth_session, revoke_auth_session
from orion_api.auth.session import generate_csrf_token, sign_token
from orion_api.config import get_settings
from orion_api.db.models import User, Workspace, WorkspaceMember
from orion_api.db.session import get_db
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/auth", tags=["auth"])


class WorkspaceMembershipInfo(BaseModel):
    workspace_id: str
    workspace_name: str
    role: str


class CurrentUserResponse(BaseModel):
    id: str
    github_user_id: int
    display_name: str
    workspaces: list[WorkspaceMembershipInfo] = Field(default_factory=list)


class DevLoginRequest(BaseModel):
    github_user_id: int
    display_name: str
    workspace_name: str = "Default Workspace"
    role: str = "admin"


class LoginResponse(BaseModel):
    csrf_token: str
    user: CurrentUserResponse


@router.get("/me", response_model=CurrentUserResponse)
async def get_me(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CurrentUserResponse:
    """Returns authenticated user profile and accessible workspaces with roles."""
    stmt = (
        select(WorkspaceMember, Workspace)
        .join(Workspace, WorkspaceMember.workspace_id == Workspace.id)
        .where(WorkspaceMember.user_id == current_user.id)
    )
    result = await db.execute(stmt)
    rows = result.all()

    workspaces = [
        WorkspaceMembershipInfo(
            workspace_id=ws.id,
            workspace_name=ws.name,
            role=member.role,
        )
        for member, ws in rows
    ]

    return CurrentUserResponse(
        id=current_user.id,
        github_user_id=current_user.github_user_id,
        display_name=current_user.display_name,
        workspaces=workspaces,
    )


@router.post("/login/dev", response_model=LoginResponse)
async def dev_login(
    login_req: DevLoginRequest,
    response: Response,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> LoginResponse:
    """Issues a signed session token and CSRF token for dev/testing only in test mode."""
    settings = get_settings()
    client_host = request.client.host if request.client else "unknown"
    is_loopback = client_host in ("127.0.0.1", "::1", "localhost", "testclient", "testserver")

    if settings.app_env != "test" or not is_loopback:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="DEV_AUTH_DISABLED: Dev login is only permitted in test environment via loopback.",
        )

    # Find or create user
    user_stmt = select(User).where(User.github_user_id == login_req.github_user_id)
    user_res = await db.execute(user_stmt)
    user = user_res.scalar_one_or_none()

    if not user:
        user = User(
            id=str(uuid4()),
            github_user_id=login_req.github_user_id,
            display_name=login_req.display_name,
        )
        db.add(user)
        await db.flush()

        # Create default workspace and membership
        ws = Workspace(id=str(uuid4()), name=login_req.workspace_name)
        db.add(ws)
        await db.flush()

        member = WorkspaceMember(
            workspace_id=ws.id,
            user_id=user.id,
            role=login_req.role,
        )
        db.add(member)
        await db.commit()

    auth_session = await create_auth_session(
        db,
        user_id=user.id,
        method="dev",
        user_agent=request.headers.get("user-agent"),
        ip_address=request.client.host if request.client else None,
    )
    token = sign_token({"user_id": user.id, "sid": auth_session.id}, settings.session_secret)
    csrf_token = generate_csrf_token(auth_session.id, settings.csrf_secret)
    await db.commit()

    response.set_cookie(
        key="orion_session",
        value=token,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="lax",
    )
    response.set_cookie(
        key="orion_csrf",
        value=csrf_token,
        httponly=False,
        secure=settings.session_cookie_secure,
        samesite="lax",
    )
    # Fetch memberships
    mem_stmt = (
        select(WorkspaceMember, Workspace)
        .join(Workspace, WorkspaceMember.workspace_id == Workspace.id)
        .where(WorkspaceMember.user_id == user.id)
    )
    mem_res = await db.execute(mem_stmt)
    workspaces = [
        WorkspaceMembershipInfo(
            workspace_id=ws.id,
            workspace_name=ws.name,
            role=m.role,
        )
        for m, ws in mem_res.all()
    ]

    return LoginResponse(
        csrf_token=csrf_token,
        user=CurrentUserResponse(
            id=user.id,
            github_user_id=user.github_user_id,
            display_name=user.display_name,
            workspaces=workspaces,
        ),
    )


@router.post("/logout", status_code=status.HTTP_200_OK)
async def logout(
    response: Response,
    orion_session: str | None = Cookie(None),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Revokes the server-side session and clears cookies."""
    settings = get_settings()
    from orion_api.auth.session import token_session_id

    session_id = token_session_id(orion_session, settings.session_secret)
    if session_id:
        await revoke_auth_session(db, session_id)
    response.delete_cookie(key="orion_session")
    response.delete_cookie(key="orion_csrf")
    return {"status": "logged_out"}
