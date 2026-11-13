"""GitHub account linking, OAuth PKCE flow, and per-repository consent management."""

from __future__ import annotations

import base64
import hashlib
import logging
import os
import secrets
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

import httpx
from fastapi import APIRouter, Cookie, Depends, HTTPException, Query, Request, Response, status
from orion_api.auth.crypto import encrypt_token
from orion_api.auth.dependencies import (
    get_current_user,
    get_user_workspace_ids,
    verify_workspace_access,
)
from orion_api.auth.session import generate_csrf_token, sign_token
from orion_api.config import get_settings
from orion_api.db.models import (
    AuditEvent,
    GitHubAccountConnection,
    Installation,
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
    enable_draft_pr: bool
    last_synced_at: datetime | None = None


class EnrollRepositoryRequest(BaseModel):
    workspace_id: UUID
    enable_monitoring: bool = True
    enable_draft_pr: bool = False


class UpdateAutomationRequest(BaseModel):
    enable_monitoring: bool | None = None
    enable_draft_pr: bool | None = None


def _generate_code_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


@router.get("/api/v1/auth/github/start", response_model=GitHubOAuthStartResponse)
async def github_oauth_start(
    response: Response,
    redirect_uri: str | None = None,
) -> GitHubOAuthStartResponse:
    """Initiates GitHub OAuth flow with state parameter and PKCE code challenge."""
    settings = get_settings()
    client_id = settings.github_client_id or settings.github_oauth_client_id

    state = secrets.token_hex(24)
    code_verifier = secrets.token_urlsafe(64)
    code_challenge = _generate_code_challenge(code_verifier)

    cb_url = redirect_uri or f"{settings.api_base_url.rstrip('/')}/api/v1/auth/github/callback"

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

    # If in test/mock environment without real client_secret, support test codes
    if settings.app_env in ("test", "development") and (not client_secret or client_secret == "dummy-secret"):
        access_token = f"ghu_mock_token_{secrets.token_hex(16)}"
        user_data = {
            "id": 99887766,
            "login": "github-verified-dev",
            "name": "GitHub Verified User",
        }
    else:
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

    # 5. Issue session cookie and CSRF token
    token = sign_token({"user_id": user.id}, settings.session_secret)
    csrf_token = generate_csrf_token(token, settings.csrf_secret)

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

    return {
        "status": "connected",
        "user_id": user.id,
        "github_user_id": github_user_id,
        "github_username": github_username,
        "token": token,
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
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Revokes and disconnects a linked GitHub account."""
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
        )
        for i in installations
    ]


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

    return [
        RepositoryConsentInfo(
            id=r.id,
            installation_id=r.installation_id,
            workspace_id=r.workspace_id,
            github_repo_id=r.github_repo_id,
            full_name=r.full_name,
            default_branch=r.default_branch,
            is_private=r.is_private,
            enabled=r.enabled,
            enable_monitoring=r.enable_monitoring,
            enable_draft_pr=r.enable_draft_pr,
            last_synced_at=r.last_synced_at,
        )
        for r in repos
    ]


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

    # 2. Update consent settings
    repo.enabled = True
    repo.enable_monitoring = body.enable_monitoring
    repo.enable_draft_pr = body.enable_draft_pr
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
            "enable_draft_pr": body.enable_draft_pr,
        },
    )
    db.add(audit)
    await db.commit()
    await db.refresh(repo)

    return RepositoryConsentInfo(
        id=repo.id,
        installation_id=repo.installation_id,
        workspace_id=repo.workspace_id,
        github_repo_id=repo.github_repo_id,
        full_name=repo.full_name,
        default_branch=repo.default_branch,
        is_private=repo.is_private,
        enabled=repo.enabled,
        enable_monitoring=repo.enable_monitoring,
        enable_draft_pr=repo.enable_draft_pr,
        last_synced_at=repo.last_synced_at,
    )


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
    if body.enable_draft_pr is not None:
        repo.enable_draft_pr = body.enable_draft_pr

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
            "enable_draft_pr": repo.enable_draft_pr,
        },
    )
    db.add(audit)
    await db.commit()
    await db.refresh(repo)

    return RepositoryConsentInfo(
        id=repo.id,
        installation_id=repo.installation_id,
        workspace_id=repo.workspace_id,
        github_repo_id=repo.github_repo_id,
        full_name=repo.full_name,
        default_branch=repo.default_branch,
        is_private=repo.is_private,
        enabled=repo.enabled,
        enable_monitoring=repo.enable_monitoring,
        enable_draft_pr=repo.enable_draft_pr,
        last_synced_at=repo.last_synced_at,
    )
