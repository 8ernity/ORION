"""GitHub account linking, OAuth PKCE flow, and per-repository consent management."""

from __future__ import annotations

import base64
import hashlib
import logging
import os
import secrets
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import httpx
from fastapi import APIRouter, Cookie, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import RedirectResponse
from orion_api.auth.crypto import decrypt_token, encrypt_token
from orion_api.auth.dependencies import (
    get_current_user,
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
    GitHubAccountConnection,
    Installation,
    InstallationSetupState,
    Repository,
    User,
    Workspace,
    WorkspaceMember,
)
from orion_api.db.session import get_db
from orion_contracts.models import UserRole
from pydantic import BaseModel, Field
from sqlalchemy import select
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
    return {
        f"{settings.api_base_url.rstrip('/')}/api/v1/auth/github/callback",
        f"{settings.api_base_url.rstrip('/')}/auth/github/callback",
    }


def _validate_redirect_uri(redirect_uri: str | None) -> str:
    settings = get_settings()
    default = f"{settings.api_base_url.rstrip('/')}/api/v1/auth/github/callback"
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


@router.get("/api/v1/auth/github/start", response_model=GitHubOAuthStartResponse)
async def github_oauth_start(
    response: Response,
    redirect_uri: str | None = None,
    db: AsyncSession = Depends(get_db),
) -> GitHubOAuthStartResponse:
    """Initiates GitHub OAuth flow with server-side state and PKCE code challenge."""
    settings = get_settings()
    client_id = settings.github_client_id or settings.github_oauth_client_id

    state = secrets.token_hex(24)
    code_verifier = secrets.token_urlsafe(64)
    code_challenge = _generate_code_challenge(code_verifier)

    cb_url = _validate_redirect_uri(redirect_uri)
    await create_oauth_state(
        db,
        state=state,
        code_verifier=code_verifier,
        redirect_uri=cb_url,
    )

    auth_url = (
        f"https://github.com/login/oauth/authorize"
        f"?client_id={client_id}"
        f"&redirect_uri={cb_url}"
        f"&state={state}"
        f"&code_challenge={code_challenge}"
        f"&code_challenge_method=S256"
        f"&scope=read:user%20user:email"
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
) -> dict[str, Any]:
    """Exchanges authorization code with GitHub and links GitHub account to ORION user."""
    settings = get_settings()

    # 1. Verify state and retrieve PKCE verifier
    if not orion_oauth_state:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OAUTH_STATE_MISSING: Missing or expired OAuth state cookie.",
        )

    parts = orion_oauth_state.split(":", 1)
    if len(parts) != 2:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OAUTH_STATE_INVALID: Corrupted OAuth state cookie.",
        )
    expected_state, code_verifier = parts

    if not secrets.compare_digest(state, expected_state):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OAUTH_STATE_MISMATCH: Forged or expired OAuth state parameter.",
        )

    # 2. Validate and consume server-side state (single use, expiring).
    oauth_record = await consume_oauth_state(
        db,
        state=state,
        cookie_verifier=code_verifier,
        require_server_state=settings.app_env == "production",
    )
    code_verifier = oauth_record.code_verifier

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
                    detail=f"GitHub token exchange failed: {token_resp.text}",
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

    # 3. Resolve or create ORION User
    user_stmt = select(User).where(User.github_user_id == github_user_id)
    user_res = await db.execute(user_stmt)
    user = user_res.scalar_one_or_none()

    if not user:
        user = User(
            id=str(uuid4()),
            github_user_id=github_user_id,
            display_name=display_name,
        )
        db.add(user)
        await db.flush()

        # Create personal workspace for new user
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
        GitHubAccountConnection.user_id == user.id,
        GitHubAccountConnection.github_user_id == github_user_id,
    )
    conn_res = await db.execute(conn_stmt)
    connection = conn_res.scalar_one_or_none()

    if connection:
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


class StartInstallationSetupResponse(BaseModel):
    state: str
    install_url: str
    expires_at: datetime


class BindInstallationRequest(BaseModel):
    # The state is generated server-side and single-use; the installation ID alone
    # is never sufficient to bind.
    setup_state: str = Field(..., min_length=16, max_length=128)


async def _fetch_installation_with_user_token(
    user_token: str,
    installation_id: int,
) -> dict[str, Any]:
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

        inst_resp = await client.get(
            f"https://api.github.com/user/installations/{installation_id}",
            headers=headers,
        )
        if inst_resp.status_code == 404:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "INSTALLATION_NOT_OWNED: The authenticated GitHub user cannot access this installation."
                ),
            )
        if inst_resp.status_code != 200:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="GITHUB_INSTALLATION_LOOKUP_FAILED: GitHub could not verify the installation.",
            )
        installation = inst_resp.json().get("installation") or {}

        repos_resp = await client.get(
            f"https://api.github.com/user/installations/{installation_id}/repositories",
            params={"per_page": 100},
            headers=headers,
        )
        repositories = repos_resp.json().get("repositories", []) if repos_resp.status_code == 200 else []

    if int(installation.get("id") or 0) != int(installation_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="INSTALLATION_ID_MISMATCH: GitHub returned a different installation.",
        )
    return {
        "user_login": user_login,
        "installation": installation,
        "repositories": repositories,
    }


async def _create_setup_state(
    db: AsyncSession,
    *,
    user_id: str,
    workspace_id: str,
    expected_account_login: str | None,
) -> InstallationSetupState:
    now = datetime.utcnow()
    setup = InstallationSetupState(
        id=str(uuid4()),
        state=secrets.token_urlsafe(32),
        user_id=user_id,
        workspace_id=workspace_id,
        expected_account_login=expected_account_login,
        created_at=now,
        expires_at=now + timedelta(minutes=10),
    )
    db.add(setup)
    await db.commit()
    return setup


async def _verify_and_consume_setup_state(
    db: AsyncSession,
    *,
    user: User,
    installation_id: int,
    setup_state: str,
) -> InstallationSetupState:
    stmt = select(InstallationSetupState).where(InstallationSetupState.state == setup_state)
    result = await db.execute(stmt)
    setup = result.scalar_one_or_none()
    if not setup:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="INSTALLATION_SETUP_STATE_INVALID: Unknown or already-used setup state.",
        )
    if setup.user_id != user.id:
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

    setup.consumed_at = datetime.utcnow()
    setup.consumed_installation_id = installation_id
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
    setup = await _create_setup_state(
        db,
        user_id=current_user.id,
        workspace_id=str(body.workspace_id),
        expected_account_login=body.expected_account_login,
    )
    install_url = f"https://github.com/apps/{settings.github_app_slug}/installations/new?state={setup.state}"
    return StartInstallationSetupResponse(
        state=setup.state,
        install_url=install_url,
        expires_at=setup.expires_at,
    )


@router.get("/api/v1/github/installations/callback")
async def installation_setup_callback(
    installation_id: int = Query(...),
    state: str = Query(...),
    setup_action: str | None = Query(default=None),
    redirect: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Any:
    """GitHub App setup callback: prove ownership, then bind the installation."""
    if setup_action not in (None, "install", "update"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="UNSUPPORTED_SETUP_ACTION: Only install/update callbacks are accepted.",
        )
    setup = await _verify_and_consume_setup_state(
        db, user=current_user, installation_id=installation_id, setup_state=state
    )
    bound = await _bind_verified_installation(
        db, user=current_user, setup=setup, installation_id=installation_id
    )
    if redirect:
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
) -> dict[str, Any]:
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

    if not inst.active:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Installation is suspended or deleted; repository sync is disabled",
        )

    settings = get_settings()
    if settings.app_env == "production":
        permissions = inst.permissions_json or {}
        required = {"contents": "write", "pull_requests": "write"}
        if not all(permissions.get(k) == v for k, v in required.items()):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "INSTALLATION_PERMISSIONS_INSUFFICIENT: The GitHub App installation "
                    "requires contents:write and pull_requests:write for autonomous repair."
                ),
            )

    from orion_worker.github_broker import RealGitHubBroker

    broker = RealGitHubBroker()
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
        if not github_repo_id or not full_name:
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
