"""Settings, preferences, active sessions, notifications, audit logs, exports, devices, and usage API."""

from __future__ import annotations

import hashlib
import json
import re
from copy import deepcopy
from datetime import datetime
from typing import Any, Literal
from uuid import uuid4

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Query, Response, status
from orion_api.auth.dependencies import (
    get_current_user,
    get_user_workspace_ids,
    verify_workspace_access,
)
from orion_api.auth.server_sessions import revoke_auth_session
from orion_api.auth.session import token_session_id
from orion_api.config import get_settings
from orion_api.db.models import (
    Approval,
    AuditEvent,
    AuthSession,
    DataExportJob,
    DeviceRegistration,
    GitHubAccountConnection,
    KeyboardShortcutPreference,
    Message,
    NotificationPreference,
    NotificationRecord,
    Run,
    SecurityScan,
    Session,
    Task,
    User,
    UserPreference,
    Workspace,
    WorkspaceMember,
    WorkspacePreference,
)
from orion_api.db.session import get_db
from orion_contracts.models import ApprovalStatus, UserRole
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/api/v1", tags=["settings"])

# ---------------------------------------------------------------------------
# Authoritative defaults (immutable templates)
# ---------------------------------------------------------------------------

ALLOWED_PRESETS = {
    "orion-dark",
    "orion-light",
    "chatgpt-neutral",
    "linear",
    "github-dark",
    "catppuccin",
    "dracula",
    "gruvbox",
}

HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
SECRET_META_KEY_RE = re.compile(r"(token|secret|password|api_key|private_key|encrypted)", re.I)

DEFAULT_USER_PREFERENCES: dict[str, Any] = {
    "general": {
        "default_mode": "chat",
        "default_workspace_id": None,
        "default_repo_id": None,
        "language": "en",
        "timestamp_format": "relative",
        "auto_save_editor": True,
        "restore_last_session": True,
        "confirm_destructive": True,
        "default_execution_location": "hosted",
    },
    "appearance": {
        "color_mode": "dark",
        "preset": "orion-dark",
        "accent_color": "#10A37F",
        "background_color": "#0F0F11",
        "foreground_color": "#EDEDED",
        "font_family": "inter",
        "font_size": "md",
        "density": "comfortable",
        "reduced_motion": False,
        "custom_overrides": {},
    },
    "personalization": {
        "custom_instructions": "",
        "coding_languages": ["Python", "TypeScript"],
        "framework_conventions": "",
        "coding_style": "clean_modular",
        "test_before_change": True,
        "response_verbosity": "balanced",
        "reasoning_effort": "medium",
        "default_model": "",
        "model_fallback_order": ["openrouter", "cloudflare", "gemini", "groq"],
    },
    "data_retention": {
        "retention_days": 90,
        "archive_inactive_days": 30,
        "include_reasoning_in_exports": True,
    },
}

DEFAULT_WORKSPACE_PREFERENCES: dict[str, Any] = {
    "agent": {
        "default_autonomy_level": "approval_controlled",
        "allow_read_only_analysis": True,
        "allow_file_modification": True,
        "allow_terminal_execution": True,
        "max_concurrent_tasks": 2,
        "max_runtime_minutes": 45,
        "ai_cost_budget_usd": 10.0,
        "retry_limits": 3,
        "allowed_workflows": ["ISSUE_TO_PR", "CI_REPAIR", "PR_REVIEW", "SECURITY_REMEDIATION"],
        "require_github_approval": True,
        "allow_chat_security_fixes": True,
        "allow_chat_draft_prs": True,
        "allow_workflow_and_lockfile_fixes": True,
        "auto_investigate_ci": False,
        "auto_generate_patches": False,
    },
    "personalization": {
        "shared_instructions": "",
        "shared_provider_order": ["openrouter", "cloudflare", "gemini", "groq"],
    },
    "sandbox": {
        "default_runtime": "docker",
        "max_cpu_cores": 2,
        "max_memory_mb": 1024,
        "task_timeout_seconds": 300,
        "network_restricted": True,
        "auto_cleanup_sandboxes": True,
        "auto_cleanup_snapshots": True,
        "workspace_base_path": "",
    },
}

DEFAULT_NOTIFICATION_PREFERENCES: dict[str, Any] = {
    "channels": {
        "in_app": True,
        "desktop_native": False,
        "email": False,
    },
    "events": {
        "agent_task_completed": True,
        "agent_failed": True,
        "human_approval_required": True,
        "ci_pipeline_failure": True,
        "critical_vulnerability": True,
        "security_scan_completed": True,
        "repo_connection_lost": True,
        "monitoring_failure": True,
        "draft_pr_created": True,
    },
    "min_severity": "info",
    "frequency": "realtime",
    "quiet_hours": {"enabled": False, "start": "22:00", "end": "07:00"},
    "repo_overrides": {},
}

DEFAULT_KEYBOARD_SHORTCUTS: dict[str, str] = {
    "new_task": "Alt+N",
    "open_settings": "Mod+,",
    "search_repositories": "Alt+R",
    "switch_chat_work": "Alt+M",
    "open_command_palette": "Mod+K",
    "open_repo_explorer": "Alt+E",
    "navigate_sessions_prev": "Alt+ArrowUp",
    "navigate_sessions_next": "Alt+ArrowDown",
    "focus_prompt_editor": "Alt+/",
    "toggle_sidebar": "Mod+B",
    "open_approval_queue": "Alt+A",
}

RESERVED_SYSTEM_SHORTCUTS = {
    "mod+w",
    "mod+t",
    "mod+n",
    "mod+q",
    "mod+r",
    "mod+l",
    "alt+f4",
    "ctrl+w",
    "ctrl+t",
    "ctrl+n",
    "ctrl+r",
    "ctrl+shift+i",
    "f5",
    "f12",
}


# ---------------------------------------------------------------------------
# Helpers: Deep merge, contrast validation, sanitization, audit helper
# ---------------------------------------------------------------------------


def _deep_merge(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    merged = deepcopy(base)
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def _relative_luminance(hex_color: str) -> float:
    r = int(hex_color[1:3], 16) / 255.0
    g = int(hex_color[3:5], 16) / 255.0
    b = int(hex_color[5:7], 16) / 255.0
    channels = []
    for c in (r, g, b):
        channels.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def _contrast_ratio(c1: str, c2: str) -> float:
    l1 = _relative_luminance(c1)
    l2 = _relative_luminance(c2)
    lighter, darker = max(l1, l2), min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def _validate_appearance_patch(appearance: dict[str, Any], current: dict[str, Any]) -> None:
    color_mode = appearance.get("color_mode")
    if color_mode is not None and color_mode not in ("light", "dark", "system"):
        raise HTTPException(status_code=422, detail="Invalid color_mode; expected light, dark, or system.")
    preset = appearance.get("preset")
    if preset is not None and preset not in ALLOWED_PRESETS:
        raise HTTPException(status_code=422, detail=f"Unknown theme preset '{preset}'.")
    font_size = appearance.get("font_size")
    if font_size is not None and font_size not in ("sm", "md", "lg"):
        raise HTTPException(status_code=422, detail="Invalid font_size; expected sm, md, or lg.")
    density = appearance.get("density")
    if density is not None and density not in ("compact", "comfortable", "spacious"):
        raise HTTPException(status_code=422, detail="Invalid density; expected compact, comfortable, or spacious.")
    font_family = appearance.get("font_family")
    if font_family is not None and font_family not in ("inter", "system", "mono"):
        raise HTTPException(status_code=422, detail="Invalid font_family; expected inter, system, or mono.")

    for color_key in ("accent_color", "background_color", "foreground_color"):
        val = appearance.get(color_key)
        if val is not None and (not isinstance(val, str) or not HEX_COLOR_RE.fullmatch(val)):
            raise HTTPException(status_code=422, detail=f"Invalid hex color for '{color_key}'.")

    effective_bg = appearance.get("background_color", current.get("background_color", "#0F0F11"))
    effective_fg = appearance.get("foreground_color", current.get("foreground_color", "#EDEDED"))
    if HEX_COLOR_RE.fullmatch(str(effective_bg)) and HEX_COLOR_RE.fullmatch(str(effective_fg)):
        ratio = _contrast_ratio(str(effective_bg), str(effective_fg))
        if ratio < 4.5:
            raise HTTPException(
                status_code=422,
                detail=f"UNREADABLE_THEME_CONTRAST: Background/foreground contrast ratio ({ratio:.2f}:1) must be at least 4.5:1.",
            )


def _sanitize_metadata(data: dict[str, Any]) -> dict[str, Any]:
    cleaned: dict[str, Any] = {}
    for k, v in data.items():
        if SECRET_META_KEY_RE.search(k):
            cleaned[k] = "***REDACTED***"
        elif isinstance(v, dict):
            cleaned[k] = _sanitize_metadata(v)
        else:
            cleaned[k] = v
    return cleaned


def _current_sid_from_request(
    authorization: str | None,
    orion_session: str | None,
) -> str | None:
    settings = get_settings()
    token = None
    if authorization and authorization.startswith("Bearer "):
        token = authorization[7:].strip()
    elif orion_session:
        token = orion_session.strip('"')
    if not token:
        return None
    sid = token_session_id(token, settings.session_secret)
    return str(sid) if sid is not None else None


async def _primary_workspace_id(user_id: str, db: AsyncSession) -> str | None:
    ws_ids = await get_user_workspace_ids(user_id, db)
    return sorted(ws_ids)[0] if ws_ids else None


async def _record_audit(
    db: AsyncSession,
    *,
    user: User,
    action: str,
    decision: str = "allowed",
    workspace_id: str | None = None,
    repo_id: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    ws_id = workspace_id or await _primary_workspace_id(user.id, db)
    db.add(
        AuditEvent(
            workspace_id=ws_id,
            repo_id=repo_id,
            actor_type="user",
            actor_id=user.id,
            action=action,
            decision=decision,
            metadata_json=_sanitize_metadata(metadata or {}),
        )
    )


# ---------------------------------------------------------------------------
# Request & Response Schemas
# ---------------------------------------------------------------------------


class ProfileUpdateRequest(BaseModel):
    display_name: str = Field(..., min_length=1, max_length=120)
    avatar_url: str | None = Field(default=None, max_length=350000)

    @field_validator("avatar_url")
    @classmethod
    def validate_avatar(cls, val: str | None) -> str | None:
        if val is None or val == "":
            return None
        cleaned = val.strip()
        if cleaned.startswith("https://"):
            if len(cleaned) > 1024:
                raise ValueError("Avatar URL must be <= 1024 characters.")
            return cleaned
        if re.fullmatch(r"data:image/(png|jpeg|jpg|webp);base64,[A-Za-z0-9+/=]+", cleaned):
            if len(cleaned) > 350000:
                raise ValueError("Avatar image exceeds 256 KB limit.")
            return cleaned
        raise ValueError("Avatar must be an https:// URL or a PNG/JPEG/WEBP data URI (SVG is not permitted).")


class AccountProfileResponse(BaseModel):
    id: str
    display_name: str
    email: str | None = None
    avatar_url: str | None = None
    github_user_id: int | None = None
    github_username: str | None = None
    supabase_user_id: str | None = None
    sign_in_provider: str
    linked_providers: list[str]
    created_at: datetime
    workspaces: list[dict[str, str]]


class AccountDeleteRequest(BaseModel):
    confirmation: str


class AuthSessionItem(BaseModel):
    id: str
    method: str
    user_agent: str | None = None
    ip_address: str | None = None
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    revoked_at: datetime | None = None
    is_current: bool


class PreferencesEnvelope(BaseModel):
    scope: str
    version: int
    preferences: dict[str, Any]
    updated_at: datetime


class UpdatePreferencesRequest(BaseModel):
    preferences: dict[str, Any]
    expected_version: int | None = None


class ShortcutsEnvelope(BaseModel):
    version: int
    bindings: dict[str, str]
    defaults: dict[str, str]
    updated_at: datetime


class UpdateShortcutsRequest(BaseModel):
    bindings: dict[str, str]
    expected_version: int | None = None


class NotificationItem(BaseModel):
    id: str
    workspace_id: str | None = None
    repo_id: str | None = None
    event_type: str
    severity: str
    title: str
    message: str
    is_read: bool
    read_at: datetime | None = None
    created_at: datetime


class NotificationsResponse(BaseModel):
    items: list[NotificationItem]
    unread_count: int
    email_configured: bool = False


class DeviceRegistrationRequest(BaseModel):
    device_name: str = Field(..., min_length=1, max_length=200)
    platform: str = Field(..., min_length=1, max_length=64)
    app_version: str = Field(default="0.3.0", max_length=64)
    preferences: dict[str, Any] = Field(default_factory=dict)


class DeviceRegistrationItem(BaseModel):
    id: str
    device_id: str
    device_name: str
    platform: str
    app_version: str
    preferences: dict[str, Any]
    last_seen_at: datetime
    created_at: datetime


class ExportCreateRequest(BaseModel):
    kind: Literal["chat_history", "settings", "task_history", "audit_logs"]
    workspace_id: str | None = None


class ExportJobSummary(BaseModel):
    id: str
    kind: str
    status: str
    sha256: str
    size_bytes: int
    created_at: datetime
    completed_at: datetime | None = None


class BulkSessionActionRequest(BaseModel):
    session_ids: list[str] = Field(default_factory=list)
    all_sessions: bool = False
    confirmation: str | None = None


# ---------------------------------------------------------------------------
# A. Profile & Account
# ---------------------------------------------------------------------------


@router.get("/users/me/profile", response_model=AccountProfileResponse)
async def get_my_profile(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AccountProfileResponse:
    mem_rows = (
        await db.execute(
            select(WorkspaceMember, Workspace)
            .join(Workspace, WorkspaceMember.workspace_id == Workspace.id)
            .where(WorkspaceMember.user_id == current_user.id)
        )
    ).all()
    gh_conn = await db.scalar(
        select(GitHubAccountConnection).where(
            GitHubAccountConnection.user_id == current_user.id,
            GitHubAccountConnection.revoked_at.is_(None),
        )
    )
    linked: list[str] = []
    if current_user.supabase_user_id:
        linked.append("supabase")
    if gh_conn or current_user.github_user_id:
        linked.append("github")

    provider = "supabase" if current_user.supabase_user_id else ("github" if current_user.github_user_id else "local")
    return AccountProfileResponse(
        id=current_user.id,
        display_name=current_user.display_name,
        email=current_user.email,
        avatar_url=current_user.avatar_url,
        github_user_id=current_user.github_user_id,
        github_username=gh_conn.github_username if gh_conn else None,
        supabase_user_id=current_user.supabase_user_id,
        sign_in_provider=provider,
        linked_providers=linked,
        created_at=current_user.created_at,
        workspaces=[
            {"workspace_id": ws.id, "workspace_name": ws.name, "role": m.role}
            for m, ws in mem_rows
        ],
    )


@router.patch("/users/me/profile", response_model=AccountProfileResponse)
async def update_my_profile(
    body: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AccountProfileResponse:
    current_user.display_name = body.display_name.strip()
    if "avatar_url" in body.model_fields_set:
        # Data URIs longer than 1024 cannot fit String(1024); allow safe https URL up to 1024
        if body.avatar_url and body.avatar_url.startswith("data:"):
            raise HTTPException(
                status_code=422,
                detail="Inline data URI avatars are stored locally or require an HTTPS avatar URL (<= 1024 chars).",
            )
        current_user.avatar_url = body.avatar_url
    await _record_audit(
        db,
        user=current_user,
        action="user.profile_updated",
        metadata={"display_name_updated": True},
    )
    await db.commit()
    await db.refresh(current_user)
    return await get_my_profile(current_user=current_user, db=db)


@router.delete("/users/me/account")
async def delete_my_account(
    body: AccountDeleteRequest,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    if body.confirmation.strip() != "DELETE MY ACCOUNT":
        raise HTTPException(
            status_code=422,
            detail="Type 'DELETE MY ACCOUNT' exactly to confirm account deletion.",
        )

    sessions = (
        await db.scalars(select(AuthSession).where(AuthSession.user_id == current_user.id))
    ).all()
    now = datetime.utcnow()
    for sess in sessions:
        if sess.revoked_at is None:
            sess.revoked_at = now

    for model_cls in (
        UserPreference,
        NotificationPreference,
        NotificationRecord,
        KeyboardShortcutPreference,
        DeviceRegistration,
        DataExportJob,
    ):
        rows = (await db.scalars(select(model_cls).where(model_cls.user_id == current_user.id))).all()
        for row in rows:
            await db.delete(row)

    # Anonymize user identity cleanly rather than breaking FK history on tasks/audit logs
    current_user.display_name = "Deleted User"
    current_user.email = None
    current_user.avatar_url = None
    current_user.supabase_user_id = None
    current_user.github_user_id = None

    await _record_audit(
        db,
        user=current_user,
        action="user.account_deleted",
        metadata={"sessions_revoked": len(sessions)},
    )
    await db.commit()
    response.delete_cookie(key="orion_session")
    response.delete_cookie(key="orion_csrf")
    return {"status": "deleted", "sessions_revoked": len(sessions)}


# ---------------------------------------------------------------------------
# B. Security & Active Sessions
# ---------------------------------------------------------------------------


@router.get("/users/me/sessions", response_model=list[AuthSessionItem])
async def list_my_auth_sessions(
    authorization: str | None = Header(None, alias="Authorization"),
    orion_session: str | None = Cookie(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[AuthSessionItem]:
    current_sid = _current_sid_from_request(authorization, orion_session)
    rows = (
        await db.scalars(
            select(AuthSession)
            .where(AuthSession.user_id == current_user.id)
            .order_by(desc(AuthSession.last_seen_at))
            .limit(50)
        )
    ).all()
    return [
        AuthSessionItem(
            id=r.id,
            method=r.method,
            user_agent=r.user_agent,
            ip_address=r.ip_address,
            created_at=r.created_at,
            last_seen_at=r.last_seen_at,
            expires_at=r.expires_at,
            revoked_at=r.revoked_at,
            is_current=bool(current_sid and r.id == current_sid),
        )
        for r in rows
    ]


@router.delete("/users/me/sessions/{session_id}")
async def revoke_my_auth_session(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    target = await db.get(AuthSession, session_id)
    if not target or target.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Session not found")
    revoked = await revoke_auth_session(db, session_id)
    await _record_audit(
        db,
        user=current_user,
        action="auth.session_revoked",
        metadata={"target_session_id": session_id, "revoked": revoked},
    )
    await db.commit()
    return {"session_id": session_id, "revoked": revoked}


@router.post("/users/me/sessions/revoke-others")
async def revoke_other_auth_sessions(
    authorization: str | None = Header(None, alias="Authorization"),
    orion_session: str | None = Cookie(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    current_sid = _current_sid_from_request(authorization, orion_session)
    rows = (
        await db.scalars(
            select(AuthSession).where(
                AuthSession.user_id == current_user.id,
                AuthSession.revoked_at.is_(None),
            )
        )
    ).all()
    now = datetime.utcnow()
    revoked_count = 0
    for r in rows:
        if current_sid and r.id == current_sid:
            continue
        r.revoked_at = now
        revoked_count += 1
    await _record_audit(
        db,
        user=current_user,
        action="auth.other_sessions_revoked",
        metadata={"revoked_count": revoked_count},
    )
    await db.commit()
    return {
        "revoked_count": revoked_count,
        "orion_sessions_revoked": True,
        "provider_sessions_revoked": False,
        "notice": "Other active ORION server sessions were revoked. External identity-provider sessions (Supabase/GitHub) remain independent.",
    }


@router.post("/users/me/sessions/revoke-all")
async def revoke_all_auth_sessions(
    response: Response,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    rows = (
        await db.scalars(
            select(AuthSession).where(
                AuthSession.user_id == current_user.id,
                AuthSession.revoked_at.is_(None),
            )
        )
    ).all()
    now = datetime.utcnow()
    for r in rows:
        r.revoked_at = now
    await _record_audit(
        db,
        user=current_user,
        action="auth.all_sessions_revoked",
        metadata={"revoked_count": len(rows)},
    )
    await db.commit()
    response.delete_cookie(key="orion_session")
    response.delete_cookie(key="orion_csrf")
    return {
        "revoked_count": len(rows),
        "orion_sessions_revoked": True,
        "provider_sessions_revoked": False,
        "notice": "All ORION server sessions have been revoked. External Supabase/GitHub provider sessions must be signed out directly at the provider.",
    }


# ---------------------------------------------------------------------------
# C / D / F. User & Workspace Preferences
# ---------------------------------------------------------------------------


@router.get("/users/me/preferences", response_model=PreferencesEnvelope)
async def get_user_preferences(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PreferencesEnvelope:
    row = await db.scalar(select(UserPreference).where(UserPreference.user_id == current_user.id))
    if not row:
        return PreferencesEnvelope(
            scope="user",
            version=1,
            preferences=deepcopy(DEFAULT_USER_PREFERENCES),
            updated_at=datetime.utcnow(),
        )
    merged = _deep_merge(DEFAULT_USER_PREFERENCES, row.preferences_json or {})
    return PreferencesEnvelope(
        scope="user",
        version=row.version,
        preferences=merged,
        updated_at=row.updated_at,
    )


@router.patch("/users/me/preferences", response_model=PreferencesEnvelope)
async def update_user_preferences(
    body: UpdatePreferencesRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PreferencesEnvelope:
    row = await db.scalar(select(UserPreference).where(UserPreference.user_id == current_user.id))
    current_version = row.version if row else 1
    if body.expected_version is not None and body.expected_version != current_version:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"VERSION_CONFLICT: Preferences modified elsewhere (expected v{body.expected_version}, active v{current_version}).",
        )

    existing = _deep_merge(DEFAULT_USER_PREFERENCES, (row.preferences_json if row else {}) or {})
    if "appearance" in body.preferences and isinstance(body.preferences["appearance"], dict):
        _validate_appearance_patch(body.preferences["appearance"], existing.get("appearance", {}))

    if "general" in body.preferences and isinstance(body.preferences["general"], dict):
        gen = body.preferences["general"]
        if gen.get("default_mode") not in (None, "chat", "work"):
            raise HTTPException(status_code=422, detail="default_mode must be 'chat' or 'work'.")
        if gen.get("default_execution_location") not in (None, "hosted", "local"):
            raise HTTPException(status_code=422, detail="default_execution_location must be 'hosted' or 'local'.")
        ws_default = gen.get("default_workspace_id")
        if ws_default:
            ws_ids = await get_user_workspace_ids(current_user.id, db)
            if ws_default not in ws_ids:
                raise HTTPException(status_code=403, detail="Cannot select an inaccessible default workspace.")

    if "personalization" in body.preferences and isinstance(body.preferences["personalization"], dict):
        pers = body.preferences["personalization"]
        ci = pers.get("custom_instructions")
        if ci is not None and len(str(ci)) > 4000:
            raise HTTPException(status_code=422, detail="Custom instructions cannot exceed 4000 characters.")

    merged = _deep_merge(existing, body.preferences)
    if row:
        row.preferences_json = merged
        row.version = row.version + 1
        row.updated_at = datetime.utcnow()
    else:
        row = UserPreference(
            user_id=current_user.id,
            preferences_json=merged,
            version=2 if body.expected_version == 1 else 1,
        )
        db.add(row)

    await db.commit()
    await db.refresh(row)
    return PreferencesEnvelope(
        scope="user",
        version=row.version,
        preferences=row.preferences_json,
        updated_at=row.updated_at,
    )


@router.get("/workspaces/{workspace_id}/preferences", response_model=PreferencesEnvelope)
async def get_workspace_preferences(
    workspace_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PreferencesEnvelope:
    await verify_workspace_access(workspace_id, current_user, db, min_role=UserRole.VIEWER)
    row = await db.scalar(
        select(WorkspacePreference).where(WorkspacePreference.workspace_id == workspace_id)
    )
    if not row:
        return PreferencesEnvelope(
            scope="workspace",
            version=1,
            preferences=deepcopy(DEFAULT_WORKSPACE_PREFERENCES),
            updated_at=datetime.utcnow(),
        )
    merged = _deep_merge(DEFAULT_WORKSPACE_PREFERENCES, row.preferences_json or {})
    return PreferencesEnvelope(
        scope="workspace",
        version=row.version,
        preferences=merged,
        updated_at=row.updated_at,
    )


@router.patch("/workspaces/{workspace_id}/preferences", response_model=PreferencesEnvelope)
async def update_workspace_preferences(
    workspace_id: str,
    body: UpdatePreferencesRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PreferencesEnvelope:
    await verify_workspace_access(workspace_id, current_user, db, min_role=UserRole.ADMIN)
    row = await db.scalar(
        select(WorkspacePreference).where(WorkspacePreference.workspace_id == workspace_id)
    )
    current_version = row.version if row else 1
    if body.expected_version is not None and body.expected_version != current_version:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"VERSION_CONFLICT: Workspace preferences updated elsewhere (expected v{body.expected_version}, active v{current_version}).",
        )

    existing = _deep_merge(DEFAULT_WORKSPACE_PREFERENCES, (row.preferences_json if row else {}) or {})

    # Validate bounds on agent & sandbox controls
    agent_patch = body.preferences.get("agent")
    if isinstance(agent_patch, dict):
        if agent_patch.get("default_autonomy_level") not in (
            None,
            "read_only",
            "suggest_changes",
            "sandbox_execution",
            "approval_controlled",
        ):
            raise HTTPException(status_code=422, detail="Invalid autonomy profile.")
        # Never allow settings to disable GitHub write approval policy silently via non-admin override
        if agent_patch.get("max_concurrent_tasks") is not None:
            mct = int(agent_patch["max_concurrent_tasks"])
            if mct < 1 or mct > 10:
                raise HTTPException(status_code=422, detail="max_concurrent_tasks must be between 1 and 10.")
        if agent_patch.get("ai_cost_budget_usd") is not None:
            budget = float(agent_patch["ai_cost_budget_usd"])
            if budget < 0 or budget > 10000:
                raise HTTPException(status_code=422, detail="ai_cost_budget_usd must be between 0 and 10000.")

    sandbox_patch = body.preferences.get("sandbox")
    if isinstance(sandbox_patch, dict):
        if sandbox_patch.get("default_runtime") not in (None, "docker", "local_isolated"):
            raise HTTPException(status_code=422, detail="Invalid default_runtime.")
        if sandbox_patch.get("task_timeout_seconds") is not None:
            tt = int(sandbox_patch["task_timeout_seconds"])
            if tt < 30 or tt > 3600:
                raise HTTPException(status_code=422, detail="task_timeout_seconds must be between 30 and 3600.")

    merged = _deep_merge(existing, body.preferences)
    if row:
        row.preferences_json = merged
        row.version = row.version + 1
        row.updated_by = current_user.id
        row.updated_at = datetime.utcnow()
    else:
        row = WorkspacePreference(
            workspace_id=workspace_id,
            preferences_json=merged,
            version=2 if body.expected_version == 1 else 1,
            updated_by=current_user.id,
        )
        db.add(row)

    await _record_audit(
        db,
        user=current_user,
        workspace_id=workspace_id,
        action="workspace.preferences_updated",
        metadata={"updated_sections": sorted(body.preferences.keys()), "version": row.version},
    )
    await db.commit()
    await db.refresh(row)
    return PreferencesEnvelope(
        scope="workspace",
        version=row.version,
        preferences=row.preferences_json,
        updated_at=row.updated_at,
    )


# ---------------------------------------------------------------------------
# G. Keyboard Shortcuts
# ---------------------------------------------------------------------------


@router.get("/users/me/shortcuts", response_model=ShortcutsEnvelope)
async def get_my_shortcuts(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ShortcutsEnvelope:
    row = await db.scalar(
        select(KeyboardShortcutPreference).where(KeyboardShortcutPreference.user_id == current_user.id)
    )
    bindings = _deep_merge(DEFAULT_KEYBOARD_SHORTCUTS, (row.bindings_json if row else {}) or {})
    return ShortcutsEnvelope(
        version=row.version if row else 1,
        bindings=bindings,
        defaults=deepcopy(DEFAULT_KEYBOARD_SHORTCUTS),
        updated_at=row.updated_at if row else datetime.utcnow(),
    )


@router.patch("/users/me/shortcuts", response_model=ShortcutsEnvelope)
async def update_my_shortcuts(
    body: UpdateShortcutsRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ShortcutsEnvelope:
    row = await db.scalar(
        select(KeyboardShortcutPreference).where(KeyboardShortcutPreference.user_id == current_user.id)
    )
    current_version = row.version if row else 1
    if body.expected_version is not None and body.expected_version != current_version:
        raise HTTPException(status_code=409, detail="VERSION_CONFLICT: Keyboard shortcuts modified elsewhere.")

    existing = _deep_merge(DEFAULT_KEYBOARD_SHORTCUTS, (row.bindings_json if row else {}) or {})
    for action_id, combo in body.bindings.items():
        if action_id not in DEFAULT_KEYBOARD_SHORTCUTS:
            raise HTTPException(status_code=422, detail=f"Unknown shortcut action '{action_id}'.")
        normalized = combo.strip().lower()
        if normalized in RESERVED_SYSTEM_SHORTCUTS:
            raise HTTPException(
                status_code=422,
                detail=f"SHORTCUT_CONFLICT: '{combo}' conflicts with a reserved browser or OS shortcut.",
            )
    merged = _deep_merge(existing, body.bindings)
    seen: dict[str, str] = {}
    for action_id, combo in merged.items():
        norm = combo.strip().lower()
        if norm in seen:
            raise HTTPException(
                status_code=422,
                detail=f"DUPLICATE_SHORTCUT: '{combo}' is already assigned to '{seen[norm]}'.",
            )
        seen[norm] = action_id

    if row:
        row.bindings_json = merged
        row.version = row.version + 1
        row.updated_at = datetime.utcnow()
    else:
        row = KeyboardShortcutPreference(
            user_id=current_user.id,
            bindings_json=merged,
            version=2 if body.expected_version == 1 else 1,
        )
        db.add(row)

    await db.commit()
    await db.refresh(row)
    return ShortcutsEnvelope(
        version=row.version,
        bindings=row.bindings_json,
        defaults=deepcopy(DEFAULT_KEYBOARD_SHORTCUTS),
        updated_at=row.updated_at,
    )


@router.post("/users/me/shortcuts/reset", response_model=ShortcutsEnvelope)
async def reset_my_shortcuts(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ShortcutsEnvelope:
    row = await db.scalar(
        select(KeyboardShortcutPreference).where(KeyboardShortcutPreference.user_id == current_user.id)
    )
    if row:
        row.bindings_json = deepcopy(DEFAULT_KEYBOARD_SHORTCUTS)
        row.version += 1
        row.updated_at = datetime.utcnow()
    else:
        row = KeyboardShortcutPreference(
            user_id=current_user.id,
            bindings_json=deepcopy(DEFAULT_KEYBOARD_SHORTCUTS),
            version=1,
        )
        db.add(row)
    await db.commit()
    await db.refresh(row)
    return ShortcutsEnvelope(
        version=row.version,
        bindings=row.bindings_json,
        defaults=deepcopy(DEFAULT_KEYBOARD_SHORTCUTS),
        updated_at=row.updated_at,
    )


# ---------------------------------------------------------------------------
# E. Notifications
# ---------------------------------------------------------------------------


async def _sync_real_backend_notifications(
    user: User,
    ws_ids: set[str],
    db: AsyncSession,
) -> None:
    """Materializes NotificationRecord rows from genuine backend approvals, scans, and tasks."""
    if not ws_ids:
        return
    existing_refs = set(
        (
            await db.scalars(
                select(NotificationRecord.source_ref).where(
                    NotificationRecord.user_id == user.id,
                    NotificationRecord.source_ref.is_not(None),
                )
            )
        ).all()
    )

    # 1. Pending human approvals
    pending_approvals = (
        await db.execute(
            select(Approval, Task)
            .join(Run, Approval.run_id == Run.id)
            .join(Task, Run.task_id == Task.id)
            .where(
                Approval.status == ApprovalStatus.PENDING.value,
                Task.workspace_id.in_(ws_ids),
            )
            .order_by(desc(Approval.expires_at))
            .limit(10)
        )
    ).all()
    for appr, task in pending_approvals:
        ref = f"approval:{appr.id}"
        if ref not in existing_refs:
            db.add(
                NotificationRecord(
                    user_id=user.id,
                    workspace_id=task.workspace_id,
                    repo_id=task.repo_id,
                    event_type="human_approval_required",
                    severity="warning",
                    title="Human approval required",
                    message=f"Task '{task.objective[:80]}' requires approval before external execution.",
                    source_ref=ref,
                    metadata_json={"approval_id": appr.id, "task_id": task.id},
                )
            )
            existing_refs.add(ref)

    # 2. Recent terminal security scans
    recent_scans = (
        await db.scalars(
            select(SecurityScan)
            .where(
                SecurityScan.workspace_id.in_(ws_ids),
                SecurityScan.status.in_(["completed", "failed"]),
            )
            .order_by(desc(SecurityScan.created_at))
            .limit(10)
        )
    ).all()
    for scan in recent_scans:
        ref = f"scan:{scan.id}:{scan.status}"
        if ref not in existing_refs:
            is_failed = scan.status == "failed"
            evt = "monitoring_failure" if is_failed else (
                "critical_vulnerability" if scan.critical_count > 0 else "security_scan_completed"
            )
            sev = "critical" if scan.critical_count > 0 else ("high" if is_failed else "info")
            title = (
                f"Critical findings detected ({scan.critical_count})"
                if scan.critical_count > 0
                else ("Security scan failed" if is_failed else "Security scan completed")
            )
            db.add(
                NotificationRecord(
                    user_id=user.id,
                    workspace_id=scan.workspace_id,
                    repo_id=scan.repo_id,
                    event_type=evt,
                    severity=sev,
                    title=title,
                    message=f"Branch '{scan.branch}' @ {scan.commit_sha[:7]} — {scan.findings_count} finding(s).",
                    source_ref=ref,
                    metadata_json={"scan_id": scan.id},
                )
            )
            existing_refs.add(ref)

    # 3. Recent failed or completed tasks
    recent_tasks = (
        await db.scalars(
            select(Task)
            .where(
                Task.workspace_id.in_(ws_ids),
                Task.status.in_(["SUCCEEDED", "FAILED"]),
            )
            .order_by(desc(Task.updated_at))
            .limit(10)
        )
    ).all()
    for t in recent_tasks:
        ref = f"task:{t.id}:{t.status}"
        if ref not in existing_refs:
            failed = t.status == "FAILED"
            db.add(
                NotificationRecord(
                    user_id=user.id,
                    workspace_id=t.workspace_id,
                    repo_id=t.repo_id,
                    event_type="agent_failed" if failed else "agent_task_completed",
                    severity="warning" if failed else "info",
                    title="Agent task failed" if failed else "Agent task completed",
                    message=t.objective[:140],
                    source_ref=ref,
                    metadata_json={"task_id": t.id},
                )
            )
            existing_refs.add(ref)

    await db.commit()


@router.get("/notifications", response_model=NotificationsResponse)
async def list_notifications(
    unread_only: bool = False,
    limit: int = Query(50, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> NotificationsResponse:
    ws_ids = await get_user_workspace_ids(current_user.id, db)
    await _sync_real_backend_notifications(current_user, ws_ids, db)

    stmt = select(NotificationRecord).where(NotificationRecord.user_id == current_user.id)
    if unread_only:
        stmt = stmt.where(NotificationRecord.is_read.is_(False))
    stmt = stmt.order_by(desc(NotificationRecord.created_at)).limit(limit)
    rows = (await db.scalars(stmt)).all()

    unread_count = (
        await db.scalar(
            select(func.count(NotificationRecord.id)).where(
                NotificationRecord.user_id == current_user.id,
                NotificationRecord.is_read.is_(False),
            )
        )
    ) or 0

    return NotificationsResponse(
        items=[
            NotificationItem(
                id=r.id,
                workspace_id=r.workspace_id,
                repo_id=r.repo_id,
                event_type=r.event_type,
                severity=r.severity,
                title=r.title,
                message=r.message,
                is_read=r.is_read,
                read_at=r.read_at,
                created_at=r.created_at,
            )
            for r in rows
        ],
        unread_count=int(unread_count),
        email_configured=False,
    )


@router.post("/notifications/{notification_id}/read")
async def mark_notification_read(
    notification_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    row = await db.get(NotificationRecord, notification_id)
    if not row or row.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Notification not found")
    row.is_read = True
    row.read_at = datetime.utcnow()
    await db.commit()
    return {"id": row.id, "is_read": True}


@router.post("/notifications/read-all")
async def mark_all_notifications_read(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    rows = (
        await db.scalars(
            select(NotificationRecord).where(
                NotificationRecord.user_id == current_user.id,
                NotificationRecord.is_read.is_(False),
            )
        )
    ).all()
    now = datetime.utcnow()
    for row in rows:
        row.is_read = True
        row.read_at = now
    await db.commit()
    return {"marked_read": len(rows)}


@router.get("/notifications/preferences", response_model=PreferencesEnvelope)
async def get_notification_preferences(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PreferencesEnvelope:
    row = await db.scalar(
        select(NotificationPreference).where(NotificationPreference.user_id == current_user.id)
    )
    merged = _deep_merge(DEFAULT_NOTIFICATION_PREFERENCES, (row.preferences_json if row else {}) or {})
    merged["email_configured"] = False
    return PreferencesEnvelope(
        scope="notification",
        version=row.version if row else 1,
        preferences=merged,
        updated_at=row.updated_at if row else datetime.utcnow(),
    )


@router.patch("/notifications/preferences", response_model=PreferencesEnvelope)
async def update_notification_preferences(
    body: UpdatePreferencesRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PreferencesEnvelope:
    row = await db.scalar(
        select(NotificationPreference).where(NotificationPreference.user_id == current_user.id)
    )
    current_version = row.version if row else 1
    if body.expected_version is not None and body.expected_version != current_version:
        raise HTTPException(status_code=409, detail="VERSION_CONFLICT: Notification preferences changed elsewhere.")

    channels = body.preferences.get("channels")
    if isinstance(channels, dict) and channels.get("email") is True:
        raise HTTPException(
            status_code=422,
            detail="EMAIL_NOT_CONFIGURED: Email delivery infrastructure is not configured on this ORION server.",
        )

    existing = _deep_merge(DEFAULT_NOTIFICATION_PREFERENCES, (row.preferences_json if row else {}) or {})
    clean_patch = {k: v for k, v in body.preferences.items() if k != "email_configured"}
    merged = _deep_merge(existing, clean_patch)

    if row:
        row.preferences_json = merged
        row.version += 1
        row.updated_at = datetime.utcnow()
    else:
        row = NotificationPreference(
            user_id=current_user.id,
            preferences_json=merged,
            version=2 if body.expected_version == 1 else 1,
        )
        db.add(row)

    await db.commit()
    await db.refresh(row)
    res_prefs = dict(row.preferences_json)
    res_prefs["email_configured"] = False
    return PreferencesEnvelope(
        scope="notification",
        version=row.version,
        preferences=res_prefs,
        updated_at=row.updated_at,
    )


# ---------------------------------------------------------------------------
# O. Audit Logs (Append-only read & sanitized export)
# ---------------------------------------------------------------------------


@router.get("/audit-events")
async def list_audit_events(
    repo_id: str | None = None,
    actor_id: str | None = None,
    action: str | None = None,
    decision: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    ws_ids = await get_user_workspace_ids(current_user.id, db)
    if not ws_ids:
        return []

    stmt = select(AuditEvent).where(AuditEvent.workspace_id.in_(ws_ids))
    if repo_id:
        stmt = stmt.where(AuditEvent.repo_id == repo_id)
    if actor_id:
        stmt = stmt.where(AuditEvent.actor_id == actor_id)
    if action:
        stmt = stmt.where(AuditEvent.action.ilike(f"%{action.strip()}%"))
    if decision:
        stmt = stmt.where(AuditEvent.decision == decision.strip())
    if date_from:
        try:
            stmt = stmt.where(AuditEvent.occurred_at >= datetime.fromisoformat(date_from))
        except ValueError:
            raise HTTPException(status_code=422, detail="Invalid date_from ISO format.") from None
    if date_to:
        try:
            stmt = stmt.where(AuditEvent.occurred_at <= datetime.fromisoformat(date_to))
        except ValueError:
            raise HTTPException(status_code=422, detail="Invalid date_to ISO format.") from None

    stmt = stmt.order_by(desc(AuditEvent.occurred_at)).offset(offset).limit(limit)
    rows = (await db.scalars(stmt)).all()
    return [
        {
            "id": r.id,
            "workspace_id": r.workspace_id,
            "repo_id": r.repo_id,
            "run_id": r.run_id,
            "actor_type": r.actor_type,
            "actor_id": r.actor_id,
            "action": r.action,
            "decision": r.decision,
            "metadata": _sanitize_metadata(r.metadata_json or {}),
            "occurred_at": r.occurred_at.isoformat(),
        }
        for r in rows
    ]


@router.get("/audit-events/export")
async def export_audit_events(
    repo_id: str | None = None,
    action: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    events = await list_audit_events(
        repo_id=repo_id,
        action=action,
        limit=200,
        offset=0,
        current_user=current_user,
        db=db,
    )
    return {
        "exported_at": datetime.utcnow().isoformat(),
        "exported_by": current_user.id,
        "count": len(events),
        "events": events,
    }


# ---------------------------------------------------------------------------
# M. Data Management & Sanitized Exports
# ---------------------------------------------------------------------------


@router.get("/data/exports", response_model=list[ExportJobSummary])
async def list_data_exports(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ExportJobSummary]:
    rows = (
        await db.scalars(
            select(DataExportJob)
            .where(DataExportJob.user_id == current_user.id)
            .order_by(desc(DataExportJob.created_at))
            .limit(25)
        )
    ).all()
    return [
        ExportJobSummary(
            id=r.id,
            kind=r.kind,
            status=r.status,
            sha256=r.sha256,
            size_bytes=len(r.content_text.encode("utf-8")),
            created_at=r.created_at,
            completed_at=r.completed_at,
        )
        for r in rows
    ]


@router.post("/data/exports", response_model=ExportJobSummary, status_code=status.HTTP_201_CREATED)
async def create_data_export(
    body: ExportCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ExportJobSummary:
    ws_ids = await get_user_workspace_ids(current_user.id, db)
    if body.workspace_id:
        await verify_workspace_access(body.workspace_id, current_user, db, min_role=UserRole.VIEWER)
        scoped_ws_ids = {body.workspace_id}
    else:
        scoped_ws_ids = ws_ids

    payload: dict[str, Any] = {
        "export_kind": body.kind,
        "generated_at": datetime.utcnow().isoformat(),
        "user_id": current_user.id,
    }

    if body.kind == "settings":
        u_pref = await get_user_preferences(current_user=current_user, db=db)
        n_pref = await get_notification_preferences(current_user=current_user, db=db)
        s_pref = await get_my_shortcuts(current_user=current_user, db=db)
        payload["user_preferences"] = u_pref.preferences
        payload["notification_preferences"] = n_pref.preferences
        payload["keyboard_shortcuts"] = s_pref.bindings
    elif body.kind == "chat_history":
        sess_rows = (
            await db.scalars(
                select(Session)
                .where(Session.workspace_id.in_(scoped_ws_ids) if scoped_ws_ids else Session.user_id == current_user.id)
                .order_by(desc(Session.updated_at))
                .limit(100)
            )
        ).all()
        sessions_out: list[dict[str, Any]] = []
        for s in sess_rows:
            msgs = (
                await db.scalars(
                    select(Message).where(Message.session_id == s.id).order_by(Message.created_at)
                )
            ).all()
            sessions_out.append(
                {
                    "id": s.id,
                    "title": s.title,
                    "repo_id": s.repo_id,
                    "model": s.model,
                    "mode": s.mode,
                    "status": s.status,
                    "created_at": s.created_at.isoformat(),
                    "messages": [
                        {
                            "role": m.role,
                            "content": m.content,
                            "created_at": m.created_at.isoformat(),
                        }
                        for m in msgs
                    ],
                }
            )
        payload["sessions"] = sessions_out
    elif body.kind == "task_history":
        tasks = (
            await db.scalars(
                select(Task)
                .where(Task.workspace_id.in_(scoped_ws_ids))
                .order_by(desc(Task.created_at))
                .limit(100)
            )
        ).all() if scoped_ws_ids else []
        payload["tasks"] = [
            {
                "id": t.id,
                "repo_id": t.repo_id,
                "workflow_type": t.workflow_type,
                "status": t.status,
                "objective": t.objective,
                "created_at": t.created_at.isoformat(),
            }
            for t in tasks
        ]
    elif body.kind == "audit_logs":
        payload["events"] = await list_audit_events(
            limit=200, offset=0, current_user=current_user, db=db
        )

    serialized = json.dumps(payload, indent=2)
    digest = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
    now = datetime.utcnow()
    job = DataExportJob(
        id=str(uuid4()),
        user_id=current_user.id,
        workspace_id=body.workspace_id,
        kind=body.kind,
        status="completed",
        sha256=digest,
        content_text=serialized,
        created_at=now,
        completed_at=now,
    )
    db.add(job)
    await _record_audit(
        db,
        user=current_user,
        workspace_id=body.workspace_id,
        action="data.export_created",
        metadata={"export_id": job.id, "kind": body.kind, "sha256": digest},
    )
    await db.commit()
    await db.refresh(job)
    return ExportJobSummary(
        id=job.id,
        kind=job.kind,
        status=job.status,
        sha256=job.sha256,
        size_bytes=len(job.content_text.encode("utf-8")),
        created_at=job.created_at,
        completed_at=job.completed_at,
    )


@router.get("/data/exports/{export_id}")
async def download_data_export(
    export_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    job = await db.get(DataExportJob, export_id)
    if not job or job.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Export job not found")
    return {
        "id": job.id,
        "kind": job.kind,
        "sha256": job.sha256,
        "created_at": job.created_at.isoformat(),
        "data": json.loads(job.content_text),
    }


@router.post("/data/conversations/archive")
async def archive_conversations(
    body: BulkSessionActionRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ws_ids = await get_user_workspace_ids(current_user.id, db)
    if not ws_ids:
        return {"archived_count": 0}
    stmt = select(Session).where(Session.workspace_id.in_(ws_ids))
    if not body.all_sessions:
        if not body.session_ids:
            return {"archived_count": 0}
        stmt = stmt.where(Session.id.in_(body.session_ids))
    sessions = (await db.scalars(stmt)).all()
    for s in sessions:
        await verify_workspace_access(s.workspace_id, current_user, db, min_role=UserRole.MAINTAINER)
        s.status = "archived"
    await _record_audit(
        db,
        user=current_user,
        action="data.conversations_archived",
        metadata={"count": len(sessions)},
    )
    await db.commit()
    return {"archived_count": len(sessions)}


@router.post("/data/conversations/delete")
async def delete_conversations(
    body: BulkSessionActionRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ws_ids = await get_user_workspace_ids(current_user.id, db)
    if not ws_ids:
        return {"deleted_count": 0}
    if body.all_sessions and (body.confirmation or "").strip() != "CLEAR HISTORY":
        raise HTTPException(status_code=422, detail="Confirmation 'CLEAR HISTORY' is required to clear all conversations.")
    stmt = select(Session).where(Session.workspace_id.in_(ws_ids))
    if not body.all_sessions:
        if not body.session_ids:
            return {"deleted_count": 0}
        stmt = stmt.where(Session.id.in_(body.session_ids))
    sessions = (await db.scalars(stmt)).all()
    for s in sessions:
        await verify_workspace_access(s.workspace_id, current_user, db, min_role=UserRole.MAINTAINER)
        await db.delete(s)
    await _record_audit(
        db,
        user=current_user,
        action="data.conversations_deleted",
        metadata={"count": len(sessions)},
    )
    await db.commit()
    return {"deleted_count": len(sessions)}


# ---------------------------------------------------------------------------
# N. Devices & Local Registration
# ---------------------------------------------------------------------------


@router.get("/users/me/devices", response_model=list[DeviceRegistrationItem])
async def list_my_devices(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[DeviceRegistrationItem]:
    rows = (
        await db.scalars(
            select(DeviceRegistration)
            .where(DeviceRegistration.user_id == current_user.id)
            .order_by(desc(DeviceRegistration.last_seen_at))
        )
    ).all()
    return [
        DeviceRegistrationItem(
            id=r.id,
            device_id=r.device_id,
            device_name=r.device_name,
            platform=r.platform,
            app_version=r.app_version,
            preferences=r.preferences_json or {},
            last_seen_at=r.last_seen_at,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.put("/users/me/devices/{device_id}", response_model=DeviceRegistrationItem)
async def upsert_my_device(
    device_id: str,
    body: DeviceRegistrationRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DeviceRegistrationItem:
    if not re.fullmatch(r"[A-Za-z0-9_.:-]{4,128}", device_id):
        raise HTTPException(status_code=422, detail="Invalid device_id format.")
    row = await db.scalar(
        select(DeviceRegistration).where(
            DeviceRegistration.user_id == current_user.id,
            DeviceRegistration.device_id == device_id,
        )
    )
    now = datetime.utcnow()
    if row:
        row.device_name = body.device_name.strip()
        row.platform = body.platform.strip()
        row.app_version = body.app_version.strip()
        row.preferences_json = body.preferences
        row.last_seen_at = now
    else:
        row = DeviceRegistration(
            user_id=current_user.id,
            device_id=device_id,
            device_name=body.device_name.strip(),
            platform=body.platform.strip(),
            app_version=body.app_version.strip(),
            preferences_json=body.preferences,
            last_seen_at=now,
        )
        db.add(row)
    await db.commit()
    await db.refresh(row)
    return DeviceRegistrationItem(
        id=row.id,
        device_id=row.device_id,
        device_name=row.device_name,
        platform=row.platform,
        app_version=row.app_version,
        preferences=row.preferences_json or {},
        last_seen_at=row.last_seen_at,
        created_at=row.created_at,
    )


# ---------------------------------------------------------------------------
# P. Real Measured Usage Summary (No Mock Billing Plans)
# ---------------------------------------------------------------------------


@router.get("/usage/summary")
async def get_usage_summary(
    workspace_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ws_ids = await get_user_workspace_ids(current_user.id, db)
    if workspace_id:
        await verify_workspace_access(workspace_id, current_user, db, min_role=UserRole.VIEWER)
        scoped_ws = {workspace_id}
    else:
        scoped_ws = ws_ids

    if not scoped_ws:
        return {
            "billing_configured": False,
            "plan": None,
            "tasks_total": 0,
            "runs_total": 0,
            "security_scans_total": 0,
            "sessions_total": 0,
            "messages_total": 0,
            "measured_cost_usd": 0.0,
            "token_usage_tracked": False,
            "budget_limit_usd": None,
            "notice": "Billing and subscription plans are not enabled on this deployment. Showing measured local database execution counts only.",
        }

    tasks_count = (await db.scalar(select(func.count(Task.id)).where(Task.workspace_id.in_(scoped_ws)))) or 0
    runs_agg = (
        await db.execute(
            select(func.count(Run.id), func.coalesce(func.sum(Run.cost_usd), 0.0))
            .join(Task, Run.task_id == Task.id)
            .where(Task.workspace_id.in_(scoped_ws))
        )
    ).first()
    runs_count = int(runs_agg[0] or 0) if runs_agg else 0
    measured_cost = round(float(runs_agg[1] or 0.0), 6) if runs_agg else 0.0
    scans_count = (
        await db.scalar(select(func.count(SecurityScan.id)).where(SecurityScan.workspace_id.in_(scoped_ws)))
    ) or 0
    sessions_count = (
        await db.scalar(select(func.count(Session.id)).where(Session.workspace_id.in_(scoped_ws)))
    ) or 0
    messages_count = (
        await db.scalar(
            select(func.count(Message.id))
            .join(Session, Message.session_id == Session.id)
            .where(Session.workspace_id.in_(scoped_ws))
        )
    ) or 0

    budget_limit = None
    first_ws = sorted(scoped_ws)[0]
    ws_pref = await db.scalar(select(WorkspacePreference).where(WorkspacePreference.workspace_id == first_ws))
    if ws_pref and isinstance(ws_pref.preferences_json, dict):
        budget_limit = ws_pref.preferences_json.get("agent", {}).get("ai_cost_budget_usd")

    return {
        "billing_configured": False,
        "plan": None,
        "tasks_total": int(tasks_count),
        "runs_total": runs_count,
        "security_scans_total": int(scans_count),
        "sessions_total": int(sessions_count),
        "messages_total": int(messages_count),
        "measured_cost_usd": measured_cost,
        "token_usage_tracked": False,
        "budget_limit_usd": budget_limit,
        "notice": "Billing and subscription management are not configured on this ORION instance. Figures reflect measured database execution records only.",
    }
