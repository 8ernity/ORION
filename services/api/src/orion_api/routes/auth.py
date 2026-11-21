"""Authentication endpoints for user session and identity resolution."""

import hmac
from uuid import uuid4

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from fastapi.responses import HTMLResponse
from orion_api.auth.dependencies import get_current_user, get_current_user_optional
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
    github_user_id: int | None = None
    supabase_user_id: str | None = None
    email: str | None = None
    avatar_url: str | None = None
    display_name: str
    workspaces: list[WorkspaceMembershipInfo] = Field(default_factory=list)


class SupabaseConfigResponse(BaseModel):
    supabase_url: str
    supabase_anon_key: str
    configured: bool


class ConfigureSupabaseRequest(BaseModel):
    supabase_url: str
    supabase_anon_key: str
    supabase_jwt_secret: str | None = None
    admin_token: str | None = None


class SupabaseSyncRequest(BaseModel):
    access_token: str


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
        supabase_user_id=current_user.supabase_user_id,
        email=current_user.email,
        avatar_url=current_user.avatar_url,
        display_name=current_user.display_name,
        workspaces=workspaces,
    )


@router.get("/supabase/config", response_model=SupabaseConfigResponse)
async def get_supabase_config() -> SupabaseConfigResponse:
    """Returns public Supabase client configuration."""
    settings = get_settings()
    url = settings.supabase_url or ""
    key = settings.supabase_anon_key or ""
    return SupabaseConfigResponse(
        supabase_url=url,
        supabase_anon_key=key,
        configured=bool(url and key),
    )


@router.post("/supabase/configure")
async def configure_supabase(
    body: ConfigureSupabaseRequest,
    request: Request,
    current_user: User | None = Depends(get_current_user_optional),
) -> dict[str, str]:
    """Persists Supabase credentials into the environment.

    Protected exclusively by Platform Administrator authorization.
    Ordinary authenticated users, including workspace owners/admins,
    do NOT inherit platform-level configuration privileges.
    """
    from orion_api.services.env_manager import update_env_file

    settings = get_settings()
    is_configured = bool(settings.supabase_url and settings.supabase_anon_key)

    # 1. Resolve presented admin token from headers or request body
    admin_token = (
        body.admin_token
        or request.headers.get("X-Platform-Admin-Token")
        or request.headers.get("X-Admin-Token")
    )
    if not admin_token and request.headers.get("Authorization", "").startswith("Bearer "):
        bearer_val = request.headers["Authorization"][7:].strip()
        if settings.platform_admin_token and bearer_val == settings.platform_admin_token:
            admin_token = bearer_val

    # 2. Check if caller matches platform administrator authorization
    is_authorized = False
    if settings.platform_admin_token and admin_token:
        is_authorized = hmac.compare_digest(admin_token, settings.platform_admin_token)
    elif settings.platform_admin_email and current_user and current_user.email:
        is_authorized = current_user.email.lower() == settings.platform_admin_email.lower()
    elif not is_configured and settings.app_env in ("development", "test"):
        client_host = request.client.host if request.client else "unknown"
        if client_host in ("127.0.0.1", "::1", "localhost", "testclient"):
            is_authorized = True

    if not is_authorized:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="FORBIDDEN: Platform administrator authorization required. Workspace ownership does not grant platform configuration privileges.",
        )

    updates = {
        "SUPABASE_URL": body.supabase_url.strip(),
        "SUPABASE_ANON_KEY": body.supabase_anon_key.strip(),
    }
    if body.supabase_jwt_secret:
        updates["SUPABASE_JWT_SECRET"] = body.supabase_jwt_secret.strip()

    update_env_file(updates)
    return {"status": "configured", "supabase_url": body.supabase_url}


@router.post("/supabase/sync", response_model=LoginResponse)
async def sync_supabase_session(
    body: SupabaseSyncRequest,
    response: Response,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> LoginResponse:
    """Synchronizes Supabase session with ORION, creating user, workspace, and server session."""
    from orion_api.auth.supabase import get_or_create_supabase_user, verify_supabase_token

    settings = get_settings()
    supabase_data = await verify_supabase_token(body.access_token, settings)
    if not supabase_data:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="INVALID_SUPABASE_TOKEN: Unable to verify Supabase session token.",
        )

    user = await get_or_create_supabase_user(db, supabase_data)

    auth_session = await create_auth_session(
        db,
        user_id=user.id,
        method="supabase",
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

    stmt = (
        select(WorkspaceMember, Workspace)
        .join(Workspace, WorkspaceMember.workspace_id == Workspace.id)
        .where(WorkspaceMember.user_id == user.id)
    )
    rows = (await db.execute(stmt)).all()
    workspaces = [
        WorkspaceMembershipInfo(
            workspace_id=ws.id,
            workspace_name=ws.name,
            role=member.role,
        )
        for member, ws in rows
    ]

    return LoginResponse(
        csrf_token=csrf_token,
        user=CurrentUserResponse(
            id=user.id,
            github_user_id=user.github_user_id,
            supabase_user_id=user.supabase_user_id,
            email=user.email,
            avatar_url=user.avatar_url,
            display_name=user.display_name,
            workspaces=workspaces,
        ),
    )


@router.get("/callback", response_class=HTMLResponse)
async def auth_callback() -> str:
    """OAuth callback receiver that processes token fragments and synchronizes session."""
    return """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>ORION Authentication</title>
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <style>
    body {
      background-color: #121212;
      color: #ECECEC;
      font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;
      display: flex;
      align-items: center;
      justify-content: center;
      min-height: 100vh;
      margin: 0;
      padding: 16px;
      box-sizing: border-box;
    }
    .card {
      background: #1C1C1C;
      border: 1px solid #303030;
      border-radius: 20px;
      padding: 36px 32px;
      text-align: center;
      max-width: 420px;
      width: 100%;
      box-shadow: 0 20px 40px rgba(0,0,0,0.6);
    }
    .icon-wrap {
      width: 56px;
      height: 56px;
      margin: 0 auto 20px;
      border-radius: 16px;
      background: #1C3625;
      border: 1px solid #235835;
      display: flex;
      align-items: center;
      justify-content: center;
    }
    .icon-wrap svg {
      width: 28px;
      height: 28px;
      color: #4ADE80;
    }
    h2 {
      font-size: 20px;
      font-weight: 700;
      margin: 0 0 10px;
      color: #F5F5F5;
      letter-spacing: -0.01em;
    }
    p {
      font-size: 13px;
      color: #949494;
      line-height: 1.6;
      margin: 0 0 24px;
    }
    .user-pill {
      display: inline-block;
      padding: 6px 14px;
      border-radius: 9999px;
      background: #262626;
      border: 1px solid #383838;
      color: #ECECEC;
      font-size: 12px;
      font-weight: 500;
      margin-bottom: 24px;
    }
    .btn {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      background: #238636;
      color: #ffffff;
      padding: 10px 24px;
      border-radius: 12px;
      font-size: 13px;
      font-weight: 600;
      text-decoration: none;
      cursor: pointer;
      border: none;
      transition: background-color 0.15s ease;
      width: 100%;
      box-sizing: border-box;
    }
    .btn:hover { background: #2EA043; }
    .spinner {
      border: 3px solid #333333;
      border-top: 3px solid #4CAF74;
      border-radius: 50%;
      width: 32px;
      height: 32px;
      animation: spin 0.8s linear infinite;
      margin: 0 auto 20px;
    }
    @keyframes spin { 0% { transform: rotate(0deg); } 100% { transform: rotate(360deg); } }
  </style>
</head>
<body>
  <div class="card">
    <div id="loadingState">
      <div class="spinner"></div>
      <h2>Authenticating with ORION...</h2>
      <p>Synchronizing your workspace credentials. Please wait a moment...</p>
    </div>

    <div id="successState" style="display: none;">
      <div class="icon-wrap">
        <svg fill="none" stroke="currentColor" viewBox="0 0 24 24" stroke-width="2.5">
          <path stroke-linecap="round" stroke-linejoin="round" d="M5 13l4 4L19 7" />
        </svg>
      </div>
      <h2>Signed In Successfully!</h2>
      <div id="userPill" class="user-pill"></div>
      <p>You can now return to the ORION Desktop App. Your workspace session is active and ready.</p>
      <button class="btn" onclick="window.close()">Close Window</button>
    </div>
  </div>

  <script>
    (async function() {
      try {
        const hash = window.location.hash.startsWith('#') ? window.location.hash.substring(1) : window.location.hash;
        const queryParams = new URLSearchParams(window.location.search);
        const hashParams = new URLSearchParams(hash);
        const accessToken = hashParams.get('access_token') || queryParams.get('access_token');

        if (accessToken) {
          const res = await fetch('/auth/supabase/sync', {
            method: 'POST',
            headers: {
              'Content-Type': 'application/json',
              'Authorization': 'Bearer ' + accessToken
            },
            body: JSON.stringify({ access_token: accessToken })
          });
          const data = await res.json();
          const name = data?.user?.display_name || data?.user?.email || 'ORION User';
          document.getElementById('loadingState').style.display = 'none';
          document.getElementById('userPill').textContent = 'Signed in as: ' + name;
          document.getElementById('successState').style.display = 'block';

          try {
            window.location.href = 'orion://auth/callback#' + hash;
          } catch (e) {}
        } else {
          document.getElementById('loadingState').style.display = 'none';
          document.getElementById('userPill').textContent = 'Workspace Connected';
          document.getElementById('successState').style.display = 'block';
        }
      } catch (err) {
        document.getElementById('loadingState').style.display = 'none';
        document.getElementById('userPill').textContent = 'Authentication Complete';
        document.getElementById('successState').style.display = 'block';
      }
    })();
  </script>
</body>
</html>"""


@router.post("/desktop/sync-local", response_model=LoginResponse)
async def desktop_sync_local(
    response: Response,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> LoginResponse:
    """Synchronizes a desktop client on loopback with the primary active local workspace user."""
    settings = get_settings()
    client_host = request.client.host if request.client else "unknown"
    is_loopback = client_host in ("127.0.0.1", "::1", "localhost", "testclient", "testserver")

    if not is_loopback:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="DESKTOP_SYNC_LOCAL_FORBIDDEN: Local desktop sync is only permitted from loopback.",
        )

    # 1. Resolve user: Prefer user with email or supabase_user_id, then fallback to most recently created
    stmt = (
        select(User)
        .where(User.email.isnot(None))
        .order_by(User.created_at.desc())
        .limit(1)
    )
    user_res = await db.execute(stmt)
    user = user_res.scalar_one_or_none()

    if not user:
        stmt = (
            select(User)
            .order_by(User.created_at.desc())
            .limit(1)
        )
        user_res = await db.execute(stmt)
        user = user_res.scalar_one_or_none()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No local workspace user found. Please sign in via web or create an account first.",
        )

    auth_session = await create_auth_session(
        db,
        user_id=user.id,
        method="desktop_sync",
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

    mem_stmt = (
        select(WorkspaceMember, Workspace)
        .join(Workspace, WorkspaceMember.workspace_id == Workspace.id)
        .where(WorkspaceMember.user_id == user.id)
    )
    rows = (await db.execute(mem_stmt)).all()
    workspaces = [
        WorkspaceMembershipInfo(
            workspace_id=ws.id,
            workspace_name=ws.name,
            role=member.role,
        )
        for member, ws in rows
    ]

    return LoginResponse(
        csrf_token=csrf_token,
        user=CurrentUserResponse(
            id=user.id,
            github_user_id=user.github_user_id,
            supabase_user_id=user.supabase_user_id,
            email=user.email,
            avatar_url=user.avatar_url,
            display_name=user.display_name,
            workspaces=workspaces,
        ),
    )


@router.post("/login/dev", response_model=LoginResponse)
async def dev_login(
    login_req: DevLoginRequest,
    response: Response,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> LoginResponse:
    """Issues a signed session token and CSRF token for dev/testing only via loopback."""
    settings = get_settings()
    client_host = request.client.host if request.client else "unknown"
    is_loopback = client_host in ("127.0.0.1", "::1", "localhost", "testclient", "testserver")

    if settings.app_env not in ("development", "test") or not is_loopback:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="DEV_AUTH_DISABLED: Dev login is only permitted in development and test environments via loopback.",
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
