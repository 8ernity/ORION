"""GitHub account linking, OAuth PKCE flow, and per-repository consent management."""

from __future__ import annotations

import base64
import hashlib
import html
import logging
import os
import secrets
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlencode, urlparse
from uuid import UUID, uuid4

import httpx
from fastapi import APIRouter, Cookie, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import HTMLResponse, RedirectResponse
from orion_api.auth.crypto import decrypt_token, encrypt_token
from orion_api.auth.dependencies import (
    ROLE_HIERARCHY,
    get_current_user,
    get_current_user_optional,
    get_user_workspace_ids,
    verify_workspace_access,
)
from orion_api.auth.server_sessions import (
    consume_oauth_state,
    create_auth_session,
    create_oauth_state,
    revoke_user_sessions,
)
from orion_api.auth.session import generate_csrf_token, sign_token
from orion_api.config import get_settings
from orion_api.db.models import (
    AuditEvent,
    AuthSession,
    GitHubAccountConnection,
    Installation,
    InstallationSetupState,
    Repository,
    User,
    Workspace,
    WorkspaceMember,
)
from orion_api.db.session import get_db
from orion_api.services.github_configuration import configured, github_configuration
from orion_api.services.github_setup_store import load_credentials
from orion_contracts.models import UserRole
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

router = APIRouter(tags=["github-auth"])


class GitHubOAuthStartResponse(BaseModel):
    authorization_url: str
    state: str


class GitHubConnectionSummary(BaseModel):
    id: str
    github_user_id: int
    github_username: str
    scope: str
    connected_at: datetime
    active: bool


class InstallationSummary(BaseModel):
    id: str
    workspace_id: str
    github_installation_id: int
    installation_owner: str | None
    account_type: str
    permissions: dict[str, Any] = Field(default_factory=dict)
    active: bool
    verified: bool = False


class RepositoryConsentInfo(BaseModel):
    id: str
    installation_id: str
    workspace_id: str
    github_repo_id: int
    full_name: str
    default_branch: str
    is_private: bool
    enabled: bool
    enable_monitoring: bool
    enable_diagnosis: bool
    enable_repair: bool
    enable_draft_pr: bool
    require_approval: bool
    model_name: str | None = None
    max_runtime_minutes: int
    max_cost_usd: float
    max_repair_attempts: int
    allowed_workflows: list[str] = Field(default_factory=list)
    allowed_branches: list[str] = Field(default_factory=list)
    last_synced_at: datetime | None = None


class EnrollRepositoryRequest(BaseModel):
    workspace_id: UUID
    enable_monitoring: bool = True
    enable_diagnosis: bool = True
    enable_repair: bool = True
    enable_draft_pr: bool = False
    require_approval: bool = True
    model_name: str | None = None
    max_runtime_minutes: int = Field(default=45, ge=1, le=240)
    max_cost_usd: float = Field(default=5.0, ge=0.0, le=100.0)
    max_repair_attempts: int = Field(default=3, ge=1, le=10)
    allowed_workflows: list[str] | None = None
    allowed_branches: list[str] | None = None


class UpdateAutomationRequest(BaseModel):
    enable_monitoring: bool | None = None
    enable_diagnosis: bool | None = None
    enable_repair: bool | None = None
    enable_draft_pr: bool | None = None
    require_approval: bool | None = None
    model_name: str | None = None
    max_runtime_minutes: int | None = Field(default=None, ge=1, le=240)
    max_cost_usd: float | None = Field(default=None, ge=0.0, le=100.0)
    max_repair_attempts: int | None = Field(default=None, ge=1, le=10)
    allowed_workflows: list[str] | None = None
    allowed_branches: list[str] | None = None


def _generate_code_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def _allowed_redirect_uris() -> set[str]:
    settings = get_settings()
    uris = {
        f"{settings.api_base_url.rstrip('/')}/api/v1/auth/github/callback",
    }
    for h in ("localhost", "127.0.0.1"):
        for p in ("8000", "8001", "8002"):
            uris.add(f"http://{h}:{p}/api/v1/auth/github/callback")
    return uris


def _validate_redirect_uri(redirect_uri: str | None, request: Request | None = None) -> str:
    settings = get_settings()
    default = f"{settings.api_base_url.rstrip('/')}/api/v1/auth/github/callback"
    if request and request.headers.get("host"):
        candidate = f"http://{request.headers['host']}/api/v1/auth/github/callback"
        if candidate in _allowed_redirect_uris():
            # Preserve API_BASE_URL (e.g. localhost:8000) when Desktop hits 127.0.0.1:8000 on the same
            # port, since GitHub App OAuth callback URLs require an exact hostname match.
            default_parsed = urlparse(default)
            candidate_parsed = urlparse(candidate)
            same_loopback_port = (
                default_parsed.hostname in ("localhost", "127.0.0.1")
                and candidate_parsed.hostname in ("localhost", "127.0.0.1")
                and default_parsed.port == candidate_parsed.port
            )
            if not same_loopback_port:
                default = candidate
    if not redirect_uri:
        return default
    if redirect_uri not in _allowed_redirect_uris():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OAUTH_REDIRECT_NOT_ALLOWED: redirect_uri is not on the configured allowlist.",
        )
    return redirect_uri


def _repo_consent(r: Repository) -> RepositoryConsentInfo:
    return RepositoryConsentInfo(
        id=r.id,
        installation_id=r.installation_id,
        workspace_id=r.workspace_id,
        github_repo_id=r.github_repo_id,
        full_name=r.full_name,
        default_branch=r.default_branch,
        is_private=r.is_private,
        enabled=r.enabled,
        enable_monitoring=r.enable_monitoring,
        enable_diagnosis=r.enable_diagnosis,
        enable_repair=r.enable_repair,
        enable_draft_pr=r.enable_draft_pr,
        require_approval=r.require_approval,
        model_name=r.model_name,
        max_runtime_minutes=r.max_runtime_minutes,
        max_cost_usd=r.max_cost_usd,
        max_repair_attempts=r.max_repair_attempts,
        allowed_workflows=r.allowed_workflows_json or [],
        allowed_branches=r.allowed_branches_json or [],
        last_synced_at=r.last_synced_at,
    )


async def _resolve_github_oauth_user(
    db: AsyncSession,
    *,
    github_user_id: int,
    display_name: str,
    initiating_user: User | None,
) -> User:
    """Resolve identity only after GitHub code exchange has proved account control."""
    github_user = await db.scalar(select(User).where(User.github_user_id == github_user_id))
    if initiating_user is None:
        if github_user is not None:
            return github_user
        user = User(id=str(uuid4()), github_user_id=github_user_id, display_name=display_name)
        db.add(user)
        await db.flush()
        return user

    if initiating_user.github_user_id not in (None, github_user_id):
        raise HTTPException(
            status_code=409,
            detail="GITHUB_ACCOUNT_CONFLICT: This ORION account is linked to a different GitHub account.",
        )

    if github_user is not None and github_user.id != initiating_user.id:
        if github_user.supabase_user_id:
            raise HTTPException(
                status_code=409,
                detail="GITHUB_ACCOUNT_CONFLICT: This GitHub account is linked to another cloud account.",
            )

        # Repair the legacy split identity only after proving both the current
        # ORION login and GitHub ownership. Keep historical users and resources.
        target_memberships = {
            member.workspace_id: member
            for member in (
                await db.scalars(
                    select(WorkspaceMember).where(WorkspaceMember.user_id == initiating_user.id)
                )
            ).all()
        }
        old_memberships = (
            await db.scalars(select(WorkspaceMember).where(WorkspaceMember.user_id == github_user.id))
        ).all()
        for member in old_memberships:
            existing = target_memberships.get(member.workspace_id)
            if existing is None:
                member.user_id = initiating_user.id
            else:
                if ROLE_HIERARCHY.get(member.role, 0) > ROLE_HIERARCHY.get(existing.role, 0):
                    existing.role = member.role
                await db.delete(member)

        await db.execute(
            update(AuthSession)
            .where(AuthSession.user_id == github_user.id, AuthSession.revoked_at.is_(None))
            .values(revoked_at=datetime.utcnow())
        )
        github_user.github_user_id = None
        # Release the unique GitHub identity before assigning it to the cloud user.
        await db.flush()

    initiating_user.github_user_id = github_user_id
    await db.flush()
    return initiating_user


@router.get("/api/v1/auth/github/start", response_model=GitHubOAuthStartResponse)
async def github_oauth_start(
    response: Response,
    request: Request,
    redirect_uri: str | None = None,
    desktop: bool = False,
    db: AsyncSession = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional),
) -> GitHubOAuthStartResponse:
    """Initiates GitHub OAuth flow with server-side state and PKCE code challenge."""
    settings = get_settings()
    if current_user is None and (
        desktop or request.headers.get("authorization") or request.cookies.get("orion_session")
    ):
        raise HTTPException(status_code=401, detail="Sign in again before connecting GitHub.")
    client_id = settings.github_client_id or settings.github_oauth_client_id

    if settings.app_env != "test" and (
        not configured(client_id) or not configured(settings.github_client_secret)
    ):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "GITHUB_NOT_CONFIGURED: GitHub connection is not available yet. "
                "The ORION administrator needs to complete the one-time GitHub App setup."
            ),
        )

    if settings.app_env != "test" and not settings.credential_encryption_key and not load_credentials():
        raise HTTPException(
            status_code=503,
            detail="GITHUB_TOKEN_STORAGE_NOT_CONFIGURED: The ORION administrator needs to enable secure credential storage before GitHub can be connected.",
        )

    state = f"desktop_{secrets.token_hex(24)}" if desktop else secrets.token_hex(24)
    code_verifier = secrets.token_urlsafe(64)
    code_challenge = _generate_code_challenge(code_verifier)

    cb_url = _validate_redirect_uri(redirect_uri, request)
    await create_oauth_state(
        db,
        state=state,
        code_verifier=code_verifier,
        redirect_uri=cb_url,
        initiating_user_id=current_user.id if current_user else None,
    )

    auth_url = "https://github.com/login/oauth/authorize?" + urlencode(
        {
            "client_id": client_id,
            "redirect_uri": cb_url,
            "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
    )

    # Store state and code_verifier in secure HttpOnly cookie for callback verification
    cookie_payload = f"{state}:{code_verifier}"
    response.set_cookie(
        key="orion_oauth_state",
        value=cookie_payload,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="lax",
        max_age=600,
    )

    return GitHubOAuthStartResponse(
        authorization_url=auth_url,
        state=state,
    )


@router.get("/api/v1/auth/github/callback")
async def github_oauth_callback(
    code: str = Query(...),
    state: str = Query(...),
    response: Response = Response(),
    request: Request = None,  # type: ignore
    orion_oauth_state: str | None = Cookie(None),
    db: AsyncSession = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional),
) -> Any:
    """Exchanges authorization code with GitHub and links GitHub account to ORION user."""
    settings = get_settings()

    # 1. Verify state and retrieve PKCE verifier
    code_verifier: str | None = None
    if orion_oauth_state:
        parts = orion_oauth_state.split(":", 1)
        if len(parts) != 2:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="OAUTH_STATE_INVALID: Corrupted OAuth state cookie.",
            )
        expected_state, cookie_verifier = parts
        if not secrets.compare_digest(state, expected_state):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="OAUTH_STATE_MISMATCH: Forged or expired OAuth state parameter.",
            )
        code_verifier = cookie_verifier

    # 2. Validate and consume server-side state (single use, expiring).
    try:
        oauth_record = await consume_oauth_state(
            db,
            state=state,
            cookie_verifier=code_verifier,
            require_server_state=True,
        )
    except HTTPException as exc:
        if not orion_oauth_state and "OAUTH_STATE_UNKNOWN" in str(exc.detail):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="OAUTH_STATE_MISSING: Missing or expired OAuth state cookie.",
            ) from exc
        raise
    code_verifier = oauth_record.code_verifier
    is_desktop_oauth = oauth_record.state.startswith("desktop_")
    initiating_user: User | None = None

    if oauth_record.initiating_user_id:
        if is_desktop_oauth:
            initiating_user = await db.get(User, oauth_record.initiating_user_id)
            if initiating_user is None:
                raise HTTPException(
                    status_code=403,
                    detail="OAUTH_ACCOUNT_CHANGED: Initiating account no longer exists.",
                )
        else:
            if current_user is None or current_user.id != oauth_record.initiating_user_id:
                raise HTTPException(
                    status_code=403,
                    detail="OAUTH_ACCOUNT_CHANGED: Sign in to the account that started this connection and try again.",
                )
            initiating_user = current_user

    # Clear OAuth state cookie
    response.delete_cookie(key="orion_oauth_state")

    # 2. Server-side code exchange with GitHub
    client_id = settings.github_client_id or settings.github_oauth_client_id
    client_secret = settings.github_client_secret or os.getenv("GITHUB_CLIENT_SECRET", "")

    token_url = "https://github.com/login/oauth/access_token"
    token_payload = {
        "client_id": client_id,
        "client_secret": client_secret,
        "code": code,
        "code_verifier": code_verifier,
        "redirect_uri": oauth_record.redirect_uri,
    }
    headers = {"Accept": "application/json"}

    access_token = ""
    token_scope = "read:user,user:email"
    user_data: dict[str, Any] = {}

    # Synthetic identities are only permitted in the automated test environment.
    # Development, staging and production must perform a real GitHub code exchange.
    if settings.app_env == "test" and (not client_secret or client_secret == "dummy-secret"):
        access_token = f"ghu_mock_token_{secrets.token_hex(16)}"
        user_data = {
            "id": 99887766,
            "login": "github-verified-dev",
            "name": "GitHub Verified User",
        }
    else:
        if not client_secret:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="GITHUB_OAUTH_NOT_CONFIGURED: GITHUB_CLIENT_SECRET is required.",
            )
        async with httpx.AsyncClient(timeout=20.0) as http_client:
            token_resp = await http_client.post(token_url, json=token_payload, headers=headers)
            if token_resp.status_code != 200:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail=f"GitHub token exchange failed (HTTP {token_resp.status_code}).",
                )
            token_json = token_resp.json()
            if "error" in token_json:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"GitHub OAuth error: {token_json.get('error_description') or token_json.get('error')}",
                )
            access_token = token_json.get("access_token", "")
            token_scope = token_json.get("scope", token_scope)

            # Fetch authentic user profile from GitHub
            user_resp = await http_client.get(
                "https://api.github.com/user",
                headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
            )
            if user_resp.status_code != 200:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Failed to retrieve authentic GitHub user identity.",
                )
            user_data = user_resp.json()

    github_user_id = int(user_data["id"])
    github_username = str(user_data.get("login") or f"user-{github_user_id}")
    display_name = str(user_data.get("name") or github_username)

    # 3. Link to the identity that initiated OAuth; anonymous flows remain sign-in.
    user = await _resolve_github_oauth_user(
        db,
        github_user_id=github_user_id,
        display_name=display_name,
        initiating_user=initiating_user,
    )

    membership = await db.scalar(select(WorkspaceMember).where(WorkspaceMember.user_id == user.id))
    if not membership:
        ws = Workspace(id=str(uuid4()), name=f"{github_username}'s Workspace")
        db.add(ws)
        await db.flush()

        member = WorkspaceMember(
            workspace_id=ws.id,
            user_id=user.id,
            role="owner",
        )
        db.add(member)

    # 4. Save/update encrypted GitHubAccountConnection
    enc_token = encrypt_token(access_token)
    conn_stmt = select(GitHubAccountConnection).where(
        GitHubAccountConnection.github_user_id == github_user_id,
    )
    conn_res = await db.execute(conn_stmt)
    connection = conn_res.scalar_one_or_none()

    if connection:
        connection.user_id = user.id
        connection.access_token_encrypted = enc_token
        connection.github_username = github_username
        connection.scope = token_scope
        connection.revoked_at = None
        connection.connected_at = datetime.utcnow()
    else:
        connection = GitHubAccountConnection(
            id=str(uuid4()),
            user_id=user.id,
            github_user_id=github_user_id,
            github_username=github_username,
            access_token_encrypted=enc_token,
            scope=token_scope,
            connected_at=datetime.utcnow(),
        )
        db.add(connection)

    await db.commit()

    # 5. Issue revocable server-side session cookie and CSRF token.
    auth_session = await create_auth_session(
        db,
        user_id=user.id,
        method="oauth",
        user_agent=request.headers.get("user-agent") if request else None,
        ip_address=request.client.host if request and request.client else None,
    )
    token = sign_token({"user_id": user.id, "sid": auth_session.id}, settings.session_secret)
    csrf_token = generate_csrf_token(auth_session.id, settings.csrf_secret)
    await db.commit()

    accept = request.headers.get("accept", "") if request else ""
    is_browser = "text/html" in accept

    if is_browser:
        if is_desktop_oauth:
            safe_login = html.escape(github_username)
            return HTMLResponse(
                content=f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>GitHub Connected — ORION</title>
  <style>
    body {{ background:#121212; color:#ECECEC; font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif; display:flex; align-items:center; justify-content:center; min-height:100vh; margin:0; padding:16px; }}
    .card {{ background:#1E1E1E; border:1px solid #303030; border-radius:14px; padding:28px; max-width:420px; text-align:center; box-shadow:0 16px 40px rgba(0,0,0,.45); }}
    h1 {{ font-size:18px; margin:0 0 8px; color:#4ADE80; }}
    p {{ font-size:13px; color:#B0B0B0; margin:0 0 18px; line-height:1.5; }}
    button {{ background:#238636; color:#fff; border:none; border-radius:8px; padding:9px 18px; font-size:13px; cursor:pointer; }}
  </style>
</head>
<body>
  <div class="card">
    <h1>GitHub Account Connected</h1>
    <p><strong>@{safe_login}</strong> is now linked to your ORION Desktop account. You may close this tab and return to ORION Desktop.</p>
    <button onclick="window.close()">Close Tab</button>
  </div>
</body>
</html>""",
                headers={"Cache-Control": "no-store"},
            )
        redirect_url = f"{settings.web_base_url.rstrip('/')}/integrations?github_connected=true"
        redirect_res = RedirectResponse(url=redirect_url, status_code=status.HTTP_303_SEE_OTHER)
        redirect_res.delete_cookie(key="orion_oauth_state")
        redirect_res.headers["Cache-Control"] = "no-store"
        redirect_res.set_cookie(
            key="orion_session",
            value=token,
            httponly=True,
            secure=settings.session_cookie_secure,
            samesite="lax",
        )
        redirect_res.set_cookie(
            key="orion_csrf",
            value=csrf_token,
            httponly=False,
            secure=settings.session_cookie_secure,
            samesite="lax",
        )
        return redirect_res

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

    # Never return the session token in a JSON body: it is delivered only via
    # the HttpOnly cookie to keep it out of browser history and logs.
    return {
        "status": "connected",
        "user_id": user.id,
        "github_user_id": github_user_id,
        "github_username": github_username,
        "csrf_token": csrf_token,
    }


@router.get("/api/v1/github/connections", response_model=list[GitHubConnectionSummary])
async def list_github_connections(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[GitHubConnectionSummary]:
    """Lists GitHub account connections for the authenticated user."""
    stmt = select(GitHubAccountConnection).where(
        GitHubAccountConnection.user_id == current_user.id,
        GitHubAccountConnection.revoked_at.is_(None),
    )
    result = await db.execute(stmt)
    conns = result.scalars().all()

    return [
        GitHubConnectionSummary(
            id=c.id,
            github_user_id=c.github_user_id,
            github_username=c.github_username,
            scope=c.scope,
            connected_at=c.connected_at,
            active=c.revoked_at is None,
        )
        for c in conns
    ]


@router.post("/api/v1/github/connections/{connection_id}/disconnect", status_code=status.HTTP_200_OK)
async def disconnect_github_connection(
    connection_id: UUID,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Revokes a linked GitHub account, purges its token, and revokes live sessions."""
    stmt = select(GitHubAccountConnection).where(
        GitHubAccountConnection.id == str(connection_id),
        GitHubAccountConnection.user_id == current_user.id,
    )
    result = await db.execute(stmt)
    conn = result.scalar_one_or_none()
    if not conn:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="GitHub connection not found")

    conn.revoked_at = datetime.utcnow()
    conn.access_token_encrypted = ""  # Purge token
    await db.commit()

    # A revoked provider identity must not leave usable ORION sessions behind.
    await revoke_user_sessions(db, current_user.id)
    response.delete_cookie(key="orion_session")
    response.delete_cookie(key="orion_csrf")

    return {"status": "disconnected"}


@router.get("/api/v1/github/installations", response_model=list[InstallationSummary])
async def list_github_installations(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[InstallationSummary]:
    """Lists GitHub App installations accessible to the user's workspaces."""
    user_ws_ids = await get_user_workspace_ids(current_user.id, db)
    if not user_ws_ids:
        return []

    stmt = select(Installation).where(
        Installation.workspace_id.in_(user_ws_ids),
        Installation.active.is_(True),
    )
    result = await db.execute(stmt)
    installations = result.scalars().all()

    return [
        InstallationSummary(
            id=i.id,
            workspace_id=i.workspace_id,
            github_installation_id=i.github_installation_id,
            installation_owner=i.installation_owner,
            account_type=i.account_type,
            permissions=i.permissions_json or {},
            active=i.active,
            verified=i.verified_at is not None,
        )
        for i in installations
    ]


@router.get(
    "/api/v1/automation/repositories",
    response_model=list[RepositoryConsentInfo],
)
async def list_automation_repositories(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[RepositoryConsentInfo]:
    """Lists repositories with their full automation consent configuration.

    This is the read model for the Repository Automation operator screen; it never
    exposes installation tokens or account credentials.
    """
    user_ws_ids = await get_user_workspace_ids(current_user.id, db)
    if not user_ws_ids:
        return []

    stmt = select(Repository).where(Repository.workspace_id.in_(user_ws_ids)).order_by(Repository.full_name)
    result = await db.execute(stmt)
    return [_repo_consent(r) for r in result.scalars().all()]


@router.get(
    "/api/v1/github/installations/{installation_id}/repositories",
    response_model=list[RepositoryConsentInfo],
)
async def list_installation_repositories(
    installation_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[RepositoryConsentInfo]:
    """Lists repositories accessible under a specific authorized installation."""
    stmt = select(Installation).where(Installation.id == str(installation_id))
    result = await db.execute(stmt)
    inst = result.scalar_one_or_none()
    if not inst:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Installation not found")

    await verify_workspace_access(inst.workspace_id, current_user, db, min_role=UserRole.VIEWER)

    # Fetch tracked repositories under this installation
    repos_stmt = select(Repository).where(Repository.installation_id == inst.id)
    repos_res = await db.execute(repos_stmt)
    repos = repos_res.scalars().all()

    return [_repo_consent(r) for r in repos]


@router.post("/api/v1/repos/{repo_id}/enroll", response_model=RepositoryConsentInfo)
async def enroll_repository(
    repo_id: UUID,
    body: EnrollRepositoryRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RepositoryConsentInfo:
    """Enrolls a repository with explicit, separate consent for CI monitoring and Draft PR automation (Maintainer+)."""
    # 1. Authorize workspace maintainer role
    await verify_workspace_access(str(body.workspace_id), current_user, db, min_role=UserRole.MAINTAINER)

    stmt = select(Repository).where(Repository.id == str(repo_id))
    result = await db.execute(stmt)
    repo = result.scalar_one_or_none()
    if not repo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repository not found")

    if repo.workspace_id != str(body.workspace_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Repository does not belong to specified workspace",
        )

    # Consent can only be granted on top of a verified, active installation.
    inst_stmt = select(Installation).where(
        Installation.id == repo.installation_id,
        Installation.workspace_id == repo.workspace_id,
    )
    inst_res = await db.execute(inst_stmt)
    installation = inst_res.scalar_one_or_none()
    if (
        not installation
        or not installation.active
        or installation.suspended_at is not None
        or installation.verified_at is None
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "INSTALLATION_NOT_VERIFIED: Enroll repositories only after the GitHub App "
                "installation ownership has been verified."
            ),
        )

    # 2. Update consent settings
    repo.enabled = True
    repo.enable_monitoring = body.enable_monitoring
    repo.enable_diagnosis = body.enable_diagnosis
    repo.enable_repair = body.enable_repair
    repo.enable_draft_pr = body.enable_draft_pr
    repo.require_approval = body.require_approval
    repo.model_name = body.model_name
    repo.max_runtime_minutes = body.max_runtime_minutes
    repo.max_cost_usd = body.max_cost_usd
    repo.max_repair_attempts = body.max_repair_attempts
    if body.allowed_workflows is not None:
        repo.allowed_workflows_json = body.allowed_workflows
    if body.allowed_branches is not None:
        repo.allowed_branches_json = body.allowed_branches
    repo.last_synced_at = datetime.utcnow()

    # 3. Record audit event
    audit = AuditEvent(
        workspace_id=repo.workspace_id,
        repo_id=repo.id,
        actor_type="user",
        actor_id=current_user.id,
        action="repo.enroll",
        decision="allowed",
        metadata_json={
            "repo_full_name": repo.full_name,
            "enable_monitoring": body.enable_monitoring,
            "enable_diagnosis": body.enable_diagnosis,
            "enable_repair": body.enable_repair,
            "enable_draft_pr": body.enable_draft_pr,
            "require_approval": body.require_approval,
            "allowed_workflows": body.allowed_workflows,
            "allowed_branches": body.allowed_branches,
        },
    )
    db.add(audit)
    await db.commit()
    await db.refresh(repo)

    return _repo_consent(repo)


@router.patch("/api/v1/repos/{repo_id}/automation", response_model=RepositoryConsentInfo)
async def update_repository_automation(
    repo_id: UUID,
    body: UpdateAutomationRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RepositoryConsentInfo:
    """Toggles CI monitoring and Draft PR automation consent separately (Admin+)."""
    stmt = select(Repository).where(Repository.id == str(repo_id))
    result = await db.execute(stmt)
    repo = result.scalar_one_or_none()
    if not repo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repository not found")

    await verify_workspace_access(repo.workspace_id, current_user, db, min_role=UserRole.ADMIN)

    if body.enable_monitoring is not None:
        repo.enable_monitoring = body.enable_monitoring
    if body.enable_diagnosis is not None:
        repo.enable_diagnosis = body.enable_diagnosis
    if body.enable_repair is not None:
        repo.enable_repair = body.enable_repair
    if body.enable_draft_pr is not None:
        repo.enable_draft_pr = body.enable_draft_pr
    if body.require_approval is not None:
        repo.require_approval = body.require_approval
    if body.model_name is not None:
        repo.model_name = body.model_name
    if body.max_runtime_minutes is not None:
        repo.max_runtime_minutes = body.max_runtime_minutes
    if body.max_cost_usd is not None:
        repo.max_cost_usd = body.max_cost_usd
    if body.max_repair_attempts is not None:
        repo.max_repair_attempts = body.max_repair_attempts
    if body.allowed_workflows is not None:
        repo.allowed_workflows_json = body.allowed_workflows
    if body.allowed_branches is not None:
        repo.allowed_branches_json = body.allowed_branches

    audit = AuditEvent(
        workspace_id=repo.workspace_id,
        repo_id=repo.id,
        actor_type="user",
        actor_id=current_user.id,
        action="repo.automation_policy_updated",
        decision="allowed",
        metadata_json={
            "repo_full_name": repo.full_name,
            "enable_monitoring": repo.enable_monitoring,
            "enable_diagnosis": repo.enable_diagnosis,
            "enable_repair": repo.enable_repair,
            "enable_draft_pr": repo.enable_draft_pr,
            "require_approval": repo.require_approval,
            "model_name": repo.model_name,
            "max_runtime_minutes": repo.max_runtime_minutes,
            "max_cost_usd": repo.max_cost_usd,
            "max_repair_attempts": repo.max_repair_attempts,
            "allowed_workflows": repo.allowed_workflows_json,
            "allowed_branches": repo.allowed_branches_json,
        },
    )
    db.add(audit)
    await db.commit()
    await db.refresh(repo)

    return _repo_consent(repo)


class StartInstallationSetupRequest(BaseModel):
    workspace_id: UUID
    expected_account_login: str | None = Field(default=None, max_length=255)
    desktop: bool = False


class SyncOwnedInstallationsRequest(BaseModel):
    workspace_id: UUID


class StartInstallationSetupResponse(BaseModel):
    state: str
    install_url: str
    expires_at: datetime


class BindInstallationRequest(BaseModel):
    # The state is generated server-side and single-use; the installation ID alone
    # is never sufficient to bind.
    setup_state: str = Field(..., min_length=16, max_length=128)


async def _list_accessible_app_installations(
    client: httpx.AsyncClient,
    headers: dict[str, str],
) -> list[dict[str, Any]]:
    settings = get_settings()
    found: list[dict[str, Any]] = []
    page = 1
    while True:
        inst_resp = await client.get(
            "https://api.github.com/user/installations",
            params={"per_page": 100, "page": page},
            headers=headers,
        )
        if inst_resp.status_code != 200:
            raise HTTPException(
                status_code=502,
                detail="GITHUB_INSTALLATION_LOOKUP_FAILED: GitHub could not verify installation access.",
            )
        candidates = inst_resp.json().get("installations", [])
        for item in candidates:
            if settings.github_app_id and str(item.get("app_id")) != str(settings.github_app_id):
                continue
            found.append(item)
        if len(candidates) < 100:
            break
        page += 1
    return found


async def _fetch_installation_with_user_token(
    user_token: str,
    installation_id: int,
) -> Any:
    """Proves installation access using the authenticated user's GitHub token.

    Returns ``{"user_login", "installation", "repositories"}``. Raises when GitHub
    does not confirm that the user can access the installation.
    """
    headers = {
        "Authorization": f"Bearer {user_token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "ORION-Autonomous-Platform",
    }
    async with httpx.AsyncClient(timeout=20.0) as client:
        user_resp = await client.get("https://api.github.com/user", headers=headers)
        if user_resp.status_code != 200:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="GITHUB_USER_TOKEN_INVALID: Could not authenticate the linked GitHub account.",
            )
        user_login = str(user_resp.json().get("login") or "")

        installation = None
        page = 1
        while True:
            inst_resp = await client.get(
                "https://api.github.com/user/installations",
                params={"per_page": 100, "page": page},
                headers=headers,
            )
            if inst_resp.status_code != 200:
                raise HTTPException(
                    status_code=502,
                    detail="GITHUB_INSTALLATION_LOOKUP_FAILED: GitHub could not verify installation access.",
                )
            candidates = inst_resp.json().get("installations", [])
            installation = next((item for item in candidates if item.get("id") == installation_id), None)
            if installation or len(candidates) < 100:
                break
            page += 1
        if installation is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "INSTALLATION_NOT_OWNED: The authenticated GitHub user cannot access this installation."
                ),
            )
        # Verify installation belongs to the configured GitHub App if app ID is configured
        settings = get_settings()
        app_id = installation.get("app_id")
        if settings.github_app_id and str(app_id) != str(settings.github_app_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="INSTALLATION_APP_MISMATCH: Installation belongs to a different GitHub App.",
            )

        if installation.get("suspended_at"):
            raise HTTPException(
                status_code=409, detail="INSTALLATION_SUSPENDED: Resume the App installation on GitHub first."
            )
        repositories: list[dict[str, Any]] = []
        page = 1
        while True:
            repos_resp = await client.get(
                f"https://api.github.com/user/installations/{installation_id}/repositories",
                params={"per_page": 100, "page": page},
                headers=headers,
            )
            if repos_resp.status_code != 200:
                raise HTTPException(
                    status_code=502,
                    detail="GITHUB_REPOSITORY_LOOKUP_FAILED: Repository discovery was incomplete. Retry synchronization.",
                )
            page_repos = repos_resp.json()["repositories"]
            repositories.extend(page_repos)
            total_count = int(repos_resp.json().get("total_count", len(repositories)))
            if len(page_repos) < 100:
                if len(repositories) < total_count:
                    raise HTTPException(
                        status_code=502, detail="GITHUB_REPOSITORY_LOOKUP_INCOMPLETE: Retry synchronization."
                    )
                break
            page += 1

    if int(installation.get("id") or 0) != int(installation_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="INSTALLATION_ID_MISMATCH: GitHub returned a different installation.",
        )
    return {
        "user_login": user_login,
        "github_user_id": int(user_resp.json()["id"]),
        "installation": installation,
        "repositories": repositories,
    }


async def _create_setup_state(
    db: AsyncSession,
    *,
    user_id: str,
    workspace_id: str,
    expected_account_login: str | None,
    desktop: bool = False,
) -> InstallationSetupState:
    now = datetime.utcnow()
    raw_state = secrets.token_urlsafe(32)
    setup = InstallationSetupState(
        id=str(uuid4()),
        state=f"desktop_{raw_state}" if desktop else raw_state,
        user_id=user_id,
        workspace_id=workspace_id,
        expected_account_login=expected_account_login,
        created_at=now,
        expires_at=now + timedelta(minutes=10),
    )
    db.add(setup)
    await db.commit()
    return setup


async def _verify_setup_state_record(
    db: AsyncSession,
    *,
    setup_state: str,
    expected_user_id: str | None = None,
) -> InstallationSetupState:
    stmt = select(InstallationSetupState).where(InstallationSetupState.state == setup_state)
    result = await db.execute(stmt)
    setup = result.scalar_one_or_none()
    if not setup:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="INSTALLATION_SETUP_STATE_INVALID: Unknown or already-used setup state.",
        )
    if expected_user_id is not None and setup.user_id != expected_user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="INSTALLATION_SETUP_STATE_FOREIGN: Setup state belongs to another user.",
        )
    if setup.consumed_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="INSTALLATION_SETUP_STATE_REPLAYED: Setup state has already been consumed.",
        )
    if setup.expires_at <= datetime.utcnow():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="INSTALLATION_SETUP_STATE_EXPIRED: Setup state has expired.",
        )
    return setup


async def _verify_and_consume_setup_state(
    db: AsyncSession,
    *,
    user: User,
    installation_id: int,
    setup_state: str,
) -> InstallationSetupState:
    return await _verify_setup_state_record(
        db,
        setup_state=setup_state,
        expected_user_id=user.id,
    )


async def _bind_verified_installation(
    db: AsyncSession,
    *,
    user: User,
    setup: InstallationSetupState,
    installation_id: int,
) -> Installation:
    """Verifies GitHub ownership and binds exactly one tenant atomically."""
    await verify_workspace_access(setup.workspace_id, user, db, min_role=UserRole.ADMIN)

    connection_stmt = select(GitHubAccountConnection).where(
        GitHubAccountConnection.user_id == user.id,
        GitHubAccountConnection.revoked_at.is_(None),
    )
    connection_res = await db.execute(connection_stmt)
    connection = connection_res.scalars().first()
    if not connection or not connection.access_token_encrypted:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="GITHUB_ACCOUNT_NOT_LINKED: Link a GitHub account before binding an installation.",
        )
    try:
        user_token = decrypt_token(connection.access_token_encrypted)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="GITHUB_ACCOUNT_TOKEN_UNREADABLE: Re-link the GitHub account.",
        ) from exc
    if not user_token:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="GITHUB_ACCOUNT_NOT_LINKED: The linked GitHub token is empty.",
        )

    proof = await _fetch_installation_with_user_token(user_token, installation_id)
    if proof.get("github_user_id") != user.github_user_id:
        raise HTTPException(status_code=403, detail="GITHUB_ACCOUNT_MISMATCH: Reconnect your GitHub account.")
    installation = proof["installation"]
    account = installation.get("account") or {}
    account_login = str(account.get("login") or "")
    account_type = str(account.get("type") or "User")
    permissions = installation.get("permissions") or {}

    if setup.expected_account_login and account_login.lower() != setup.expected_account_login.lower():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "INSTALLATION_ACCOUNT_MISMATCH: Installation belongs to "
                f"'{account_login}', not the expected account."
            ),
        )

    existing_stmt = select(Installation).where(Installation.github_installation_id == installation_id)
    existing_res = await db.execute(existing_stmt)
    existing = existing_res.scalar_one_or_none()
    if existing and existing.workspace_id != setup.workspace_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="INSTALLATION_ALREADY_BOUND: Installation belongs to another workspace.",
        )

    if existing:
        bound = existing
        bound.active = True
        bound.suspended_at = None
    else:
        bound = Installation(
            id=str(uuid4()),
            workspace_id=setup.workspace_id,
            github_installation_id=installation_id,
            active=True,
        )
        db.add(bound)

    # Authoritative values from GitHub; request-body guesses are ignored.
    bound.installation_owner = account_login or None
    bound.account_type = account_type
    bound.target_type = account_type
    bound.permissions_json = permissions if isinstance(permissions, dict) else {}
    bound.verified_at = datetime.utcnow()
    bound.verified_by_user_id = user.id

    consumed = await db.execute(
        update(InstallationSetupState)
        .where(
            InstallationSetupState.id == setup.id,
            InstallationSetupState.consumed_at.is_(None),
            InstallationSetupState.expires_at > datetime.utcnow(),
        )
        .values(consumed_at=datetime.utcnow(), consumed_installation_id=installation_id)
        .returning(InstallationSetupState.id)
    )
    if consumed.scalar_one_or_none() is None:
        await db.rollback()
        raise HTTPException(
            status_code=409, detail="INSTALLATION_SETUP_STATE_REPLAYED: Restart installation setup."
        )
    db.add(
        AuditEvent(
            workspace_id=setup.workspace_id,
            repo_id="",
            actor_type="user",
            actor_id=user.id,
            action="github.installation_bound",
            decision="allowed",
            metadata_json={
                "github_installation_id": installation_id,
                "account_login": account_login,
                "account_type": account_type,
            },
        )
    )
    try:
        await db.commit()
    except Exception as exc:  # noqa: BLE001 - unique constraint race
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="INSTALLATION_BIND_RACE: Installation was bound concurrently.",
        ) from exc
    await db.refresh(bound)
    return bound


@router.post(
    "/api/v1/github/installations/start",
    response_model=StartInstallationSetupResponse,
)
async def start_installation_setup(
    body: StartInstallationSetupRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> StartInstallationSetupResponse:
    """Starts a stateful GitHub App installation flow for one workspace."""
    await verify_workspace_access(str(body.workspace_id), current_user, db, min_role=UserRole.ADMIN)
    settings = get_settings()
    if settings.app_env != "test":
        configuration = github_configuration(settings)
        if not configuration.app_configured or not configuration.oauth_configured:
            raise HTTPException(
                status_code=503,
                detail="GITHUB_APP_NOT_CONFIGURED: Configure the existing GitHub App before installation.",
            )
    connection = await db.scalar(
        select(GitHubAccountConnection).where(
            GitHubAccountConnection.user_id == current_user.id,
            GitHubAccountConnection.revoked_at.is_(None),
        )
    )
    if not connection:
        raise HTTPException(
            status_code=403, detail="GITHUB_ACCOUNT_NOT_LINKED: Connect GitHub before installing the App."
        )
    setup = await _create_setup_state(
        db,
        user_id=current_user.id,
        workspace_id=str(body.workspace_id),
        expected_account_login=body.expected_account_login,
        desktop=body.desktop,
    )
    install_url = f"https://github.com/apps/{settings.github_app_slug}/installations/new?state={setup.state}"
    return StartInstallationSetupResponse(
        state=setup.state,
        install_url=install_url,
        expires_at=setup.expires_at,
    )


@router.get("/api/v1/github/installations/callback")
async def installation_setup_callback(
    request: Request,
    installation_id: int = Query(...),
    state: str = Query(...),
    setup_action: str | None = Query(default=None),
    redirect: bool = Query(default=False),
    current_user: User | None = Depends(get_current_user_optional),
    db: AsyncSession = Depends(get_db),
) -> Any:
    """GitHub App setup callback: prove ownership, then bind the installation."""
    if setup_action not in (None, "install", "update"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="UNSUPPORTED_SETUP_ACTION: Only install/update callbacks are accepted.",
        )
    is_desktop_setup = state.startswith("desktop_")
    if is_desktop_setup:
        setup = await _verify_setup_state_record(db, setup_state=state)
        acting_user = await db.get(User, setup.user_id)
        if acting_user is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="INSTALLATION_SETUP_STATE_FOREIGN: Initiating account no longer exists.",
            )
    else:
        if current_user is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication credentials were not provided",
            )
        acting_user = current_user
        setup = await _verify_and_consume_setup_state(
            db, user=acting_user, installation_id=installation_id, setup_state=state
        )

    bound = await _bind_verified_installation(
        db, user=acting_user, setup=setup, installation_id=installation_id
    )
    repos = await sync_installation_repositories(UUID(bound.id), acting_user, db)
    if is_desktop_setup:
        safe_owner = html.escape(bound.installation_owner or "GitHub")
        return HTMLResponse(
            content=f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>GitHub App Installed — ORION</title>
  <style>
    body {{ background:#121212; color:#ECECEC; font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif; display:flex; align-items:center; justify-content:center; min-height:100vh; margin:0; padding:16px; }}
    .card {{ background:#1E1E1E; border:1px solid #303030; border-radius:14px; padding:28px; max-width:440px; text-align:center; box-shadow:0 16px 40px rgba(0,0,0,.45); }}
    h1 {{ font-size:18px; margin:0 0 8px; color:#4ADE80; }}
    p {{ font-size:13px; color:#B0B0B0; margin:0 0 18px; line-height:1.5; }}
    button {{ background:#238636; color:#fff; border:none; border-radius:8px; padding:9px 18px; font-size:13px; cursor:pointer; }}
  </style>
</head>
<body>
  <div class="card">
    <h1>GitHub App Installed</h1>
    <p>Installation for <strong>@{safe_owner}</strong> is now verified and synced ({len(repos)} repositories). You may close this tab and return to ORION Desktop.</p>
    <button onclick="window.close()">Close Tab</button>
  </div>
</body>
</html>""",
            headers={"Cache-Control": "no-store"},
        )
    if redirect or "text/html" in request.headers.get("accept", ""):
        # GitHub sends the user's browser here, so send them back to the UI after
        # the server has proven ownership and bound the installation.
        target = (
            f"{get_settings().web_base_url.rstrip('/')}/integrations"
            f"?installation=bound&workspace={bound.workspace_id}"
        )
        return RedirectResponse(url=target, status_code=status.HTTP_303_SEE_OTHER)
    return {
        "status": "bound",
        "installation_id": bound.id,
        "workspace_id": bound.workspace_id,
        "github_installation_id": bound.github_installation_id,
    }


@router.post("/api/v1/github/installations/{github_installation_id}/bind")
async def bind_installation(
    github_installation_id: int,
    body: BindInstallationRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Any:
    """Binds a GitHub App installation after proving ownership with a setup state."""
    setup = await _verify_and_consume_setup_state(
        db,
        user=current_user,
        installation_id=github_installation_id,
        setup_state=body.setup_state,
    )
    bound = await _bind_verified_installation(
        db,
        user=current_user,
        setup=setup,
        installation_id=github_installation_id,
    )
    return {"status": "bound", "installation_id": bound.id}


@router.post("/api/v1/github/installations/sync-owned")
async def sync_owned_installations(
    body: SyncOwnedInstallationsRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Discovers and binds active GitHub App installations owned by the linked GitHub account."""
    ws_id = str(body.workspace_id)
    await verify_workspace_access(ws_id, current_user, db, min_role=UserRole.ADMIN)

    connection = await db.scalar(
        select(GitHubAccountConnection).where(
            GitHubAccountConnection.user_id == current_user.id,
            GitHubAccountConnection.revoked_at.is_(None),
        )
    )
    if not connection or not connection.access_token_encrypted:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="GITHUB_ACCOUNT_NOT_LINKED: Connect GitHub before syncing installations.",
        )

    user_token = decrypt_token(connection.access_token_encrypted)
    headers = {
        "Authorization": f"Bearer {user_token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "ORION-Autonomous-Platform",
    }
    async with httpx.AsyncClient(timeout=20.0) as client:
        user_resp = await client.get("https://api.github.com/user", headers=headers)
        if user_resp.status_code != 200:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="GITHUB_USER_TOKEN_INVALID: Reconnect your GitHub account before syncing installations.",
            )
        gh_user_id = int(user_resp.json()["id"])
        if gh_user_id != current_user.github_user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="GITHUB_ACCOUNT_MISMATCH: Reconnect your GitHub account.",
            )
        candidates = await _list_accessible_app_installations(client, headers)

    bound_count = 0
    repos_count = 0
    for item in candidates:
        if item.get("suspended_at"):
            continue
        inst_id = item.get("id")
        if not inst_id:
            continue
        existing = await db.scalar(
            select(Installation).where(Installation.github_installation_id == int(inst_id))
        )
        if existing and existing.workspace_id != ws_id:
            continue
        setup = await _create_setup_state(
            db,
            user_id=current_user.id,
            workspace_id=ws_id,
            expected_account_login=None,
            desktop=True,
        )
        bound = await _bind_verified_installation(
            db,
            user=current_user,
            setup=setup,
            installation_id=int(inst_id),
        )
        bound_count += 1
        repos = await sync_installation_repositories(UUID(bound.id), current_user, db)
        repos_count += len(repos)

    if bound_count == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="NO_OWNED_INSTALLATION_FOUND: No unbound ORION GitHub App installation was found for your GitHub account. Click 'Install GitHub App' to install it first.",
        )

    return {
        "status": "synced",
        "bound_installations": bound_count,
        "repositories_synced": repos_count,
    }


@router.post(
    "/api/v1/github/installations/{installation_id}/sync",
    response_model=list[RepositoryConsentInfo],
)
async def sync_installation_repositories(
    installation_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[RepositoryConsentInfo]:
    """Reconciles tracked repositories with GitHub's installation repository list.

    Uses a short-lived installation token; no long-lived PAT is accepted for this
    operation. Repositories that disappear from the installation are disabled,
    never silently deleted.
    """
    stmt = select(Installation).where(Installation.id == str(installation_id))
    result = await db.execute(stmt)
    inst = result.scalar_one_or_none()
    if not inst:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Installation not found")

    await verify_workspace_access(inst.workspace_id, current_user, db, min_role=UserRole.ADMIN)

    if not inst.active or inst.suspended_at is not None or inst.verified_at is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Installation is suspended or deleted; repository sync is disabled",
        )

    from orion_worker.github_broker import RealGitHubBroker

    connection = await db.scalar(
        select(GitHubAccountConnection).where(
            GitHubAccountConnection.user_id == current_user.id,
            GitHubAccountConnection.revoked_at.is_(None),
        )
    )
    if not connection or not connection.access_token_encrypted:
        raise HTTPException(
            status_code=403, detail="GITHUB_ACCOUNT_NOT_LINKED: Reconnect GitHub before synchronization."
        )
    proof = await _fetch_installation_with_user_token(
        decrypt_token(connection.access_token_encrypted),
        inst.github_installation_id,
    )
    if proof.get("github_user_id") != current_user.github_user_id:
        raise HTTPException(status_code=403, detail="GITHUB_ACCOUNT_MISMATCH: Reconnect your GitHub account.")
    authorized_repo_ids = {int(repo["id"]) for repo in proof["repositories"]}
    broker = RealGitHubBroker(installation_id=inst.github_installation_id)
    try:
        await broker.authenticate_as_installation(inst.github_installation_id)
        remote_repos = await broker.list_repositories()
    except Exception as exc:  # pragma: no cover - network failure path
        logger.warning("GitHub installation repository sync failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="GITHUB_SYNC_FAILED: Could not list repositories for this installation.",
        ) from exc

    existing_stmt = select(Repository).where(Repository.installation_id == inst.id)
    existing_res = await db.execute(existing_stmt)
    existing = {r.github_repo_id: r for r in existing_res.scalars().all()}

    seen: set[int] = set()
    for remote in remote_repos:
        github_repo_id = remote.get("id")
        full_name = remote.get("full_name")
        if not github_repo_id or not full_name or int(github_repo_id) not in authorized_repo_ids:
            continue
        seen.add(int(github_repo_id))
        repo = existing.get(int(github_repo_id))
        if repo is None:
            repo = Repository(
                id=str(uuid4()),
                workspace_id=inst.workspace_id,
                installation_id=inst.id,
                github_repo_id=int(github_repo_id),
                full_name=str(full_name),
                default_branch=str(remote.get("default_branch") or "main"),
                is_private=bool(remote.get("private", False)),
                enabled=False,
            )
            db.add(repo)
        else:
            repo.full_name = str(full_name)
            repo.default_branch = str(remote.get("default_branch") or repo.default_branch)
            repo.is_private = bool(remote.get("private", repo.is_private))
        repo.last_synced_at = datetime.utcnow()

    for github_repo_id, repo in existing.items():
        if github_repo_id not in seen:
            repo.enabled = False

    db.add(
        AuditEvent(
            workspace_id=inst.workspace_id,
            repo_id="",
            actor_type="user",
            actor_id=current_user.id,
            action="github.repositories_synced",
            decision="allowed",
            metadata_json={
                "installation_id": inst.id,
                "repository_count": len(seen),
            },
        )
    )
    await db.commit()

    repos_stmt = select(Repository).where(Repository.installation_id == inst.id)
    repos_res = await db.execute(repos_stmt)
    return [_repo_consent(r) for r in repos_res.scalars().all()]
