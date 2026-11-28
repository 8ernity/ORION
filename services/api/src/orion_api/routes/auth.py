"""Authentication endpoints for user session and identity resolution."""

import hashlib
import hmac
import html
import json
import secrets
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Query, Request, Response, status
from fastapi.responses import HTMLResponse
from orion_api.auth.dependencies import get_current_user, get_current_user_optional
from orion_api.auth.server_sessions import create_auth_session, revoke_auth_session
from orion_api.auth.session import generate_csrf_token, sign_token
from orion_api.config import get_settings
from orion_api.db.models import OAuthState, User, Workspace, WorkspaceMember
from orion_api.db.session import get_db
from pydantic import BaseModel, Field
from sqlalchemy import select, update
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
    session_token: str | None = None
    user: CurrentUserResponse


class DesktopPairingInitiateRequest(BaseModel):
    client_challenge: str = Field(..., min_length=64, max_length=64, pattern=r"^[0-9a-fA-F]{64}$")


class DesktopPairingInitiateResponse(BaseModel):
    pairing_id: str
    authorize_url: str
    expires_in_seconds: int = 300
    client_secret: str


class DesktopPairingAuthorizeRequest(BaseModel):
    pairing_id: str


class DesktopPairingAuthorizeResponse(BaseModel):
    status: str = "authorized"
    one_time_code: str


class DesktopPairingExchangeRequest(BaseModel):
    pairing_id: str
    client_nonce: str = Field(..., min_length=16, max_length=256)
    code: str = Field(..., min_length=16, max_length=256)
    client_secret: str = Field(..., min_length=16, max_length=256)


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


def _parse_pairing_uuid(pairing_id: str) -> str:
    """Validates and normalizes a desktop pairing identifier as a canonical UUID."""
    try:
        return str(UUID(pairing_id.strip()))
    except (ValueError, AttributeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="INVALID_PAIRING_ID: pairing_id must be a valid UUID.",
        ) from exc


@router.get("/callback", response_class=HTMLResponse)
async def auth_callback() -> HTMLResponse:
    """OAuth callback receiver that processes token fragments and synchronizes session."""
    csp_nonce = secrets.token_urlsafe(16)
    html_body = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>ORION Authentication</title>
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <style>
    body {{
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
    }}
    .card {{
      background: #1C1C1C;
      border: 1px solid #303030;
      border-radius: 20px;
      padding: 36px 32px;
      text-align: center;
      max-width: 440px;
      width: 100%;
      box-shadow: 0 20px 40px rgba(0,0,0,0.6);
    }}
    .icon-wrap {{
      width: 56px;
      height: 56px;
      margin: 0 auto 20px;
      border-radius: 16px;
      background: #1C3625;
      border: 1px solid #235835;
      display: flex;
      align-items: center;
      justify-content: center;
    }}
    .icon-wrap svg {{
      width: 28px;
      height: 28px;
      color: #4ADE80;
    }}
    h2 {{
      font-size: 20px;
      font-weight: 700;
      margin: 0 0 10px;
      color: #F5F5F5;
      letter-spacing: -0.01em;
    }}
    p {{
      font-size: 13px;
      color: #949494;
      line-height: 1.6;
      margin: 0 0 20px;
    }}
    .user-pill {{
      display: inline-block;
      padding: 6px 14px;
      border-radius: 9999px;
      background: #262626;
      border: 1px solid #383838;
      color: #ECECEC;
      font-size: 12px;
      font-weight: 500;
      margin-bottom: 20px;
    }}
    .code-box {{
      display: none;
      margin: 0 0 18px;
      padding: 12px;
      border-radius: 12px;
      background: #141414;
      border: 1px solid #333333;
      text-align: left;
    }}
    .code-box code {{
      display: block;
      font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
      font-size: 12px;
      color: #4ADE80;
      word-break: break-all;
      margin-top: 6px;
    }}
    .btn {{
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
      margin-top: 8px;
    }}
    .btn:hover {{ background: #2EA043; }}
    .btn-secondary {{
      background: #262626;
      border: 1px solid #383838;
      color: #ECECEC;
    }}
    .spinner {{
      border: 3px solid #333333;
      border-top: 3px solid #4CAF74;
      border-radius: 50%;
      width: 32px;
      height: 32px;
      animation: spin 0.8s linear infinite;
      margin: 0 auto 20px;
    }}
    @keyframes spin {{ 0% {{ transform: rotate(0deg); }} 100% {{ transform: rotate(360deg); }} }}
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
      <p id="statusDesc">You can now return to the ORION Desktop App. Your workspace session is active and ready.</p>
      <div id="codeBox" class="code-box">
        <div style="font-size:11px; color:#949494;">One-Time Desktop Verification Code (paste in Desktop if it did not open automatically):</div>
        <code id="oneTimeCodeText"></code>
        <button id="copyCodeBtn" class="btn btn-secondary" type="button">Copy Verification Code</button>
      </div>
      <button id="closeBtn" class="btn" type="button">Close Window</button>
    </div>
  </div>

  <script nonce="{csp_nonce}">
    (async function() {{
      const closeBtn = document.getElementById('closeBtn');
      const copyCodeBtn = document.getElementById('copyCodeBtn');
      if (closeBtn) {{
        closeBtn.addEventListener('click', function() {{ window.close(); }});
      }}
      try {{
        const hash = window.location.hash.startsWith('#') ? window.location.hash.substring(1) : window.location.hash;
        const queryParams = new URLSearchParams(window.location.search);
        const hashParams = new URLSearchParams(hash);
        const accessToken = hashParams.get('access_token') || queryParams.get('access_token');
        const requestedPairingId = queryParams.get('pairing_id');

        if (accessToken) {{
          const res = await fetch('/auth/supabase/sync', {{
            method: 'POST',
            headers: {{
              'Content-Type': 'application/json',
              'Authorization': 'Bearer ' + accessToken
            }},
            body: JSON.stringify({{ access_token: accessToken }})
          }});
          const data = await res.json();
          const name = data?.user?.display_name || data?.user?.email || 'ORION User';
          document.getElementById('loadingState').style.display = 'none';
          document.getElementById('userPill').textContent = 'Signed in as: ' + name;
          document.getElementById('successState').style.display = 'block';

          if (requestedPairingId) {{
            try {{
              const pairRes = await fetch('/auth/desktop/pairing/complete-pending', {{
                method: 'POST',
                credentials: 'include',
                headers: {{
                  'Content-Type': 'application/json',
                  ...(data.csrf_token ? {{ 'X-CSRF-Token': data.csrf_token }} : {{}})
                }},
                body: JSON.stringify({{ pairing_id: requestedPairingId }})
              }});
              if (pairRes.ok) {{
                const pairData = await pairRes.json().catch(() => null);
                if (pairData?.one_time_code && pairData?.pairing_id) {{
                  const codeBox = document.getElementById('codeBox');
                  const codeText = document.getElementById('oneTimeCodeText');
                  if (codeText && codeBox) {{
                    codeText.textContent = pairData.one_time_code;
                    codeBox.style.display = 'block';
                    if (copyCodeBtn) {{
                      copyCodeBtn.addEventListener('click', async function() {{
                        try {{
                          await navigator.clipboard.writeText(pairData.one_time_code);
                          copyCodeBtn.textContent = 'Copied!';
                        }} catch (e) {{}}
                      }});
                    }}
                  }}
                  window.location.href = 'orion://auth/callback?code=' + encodeURIComponent(pairData.one_time_code) + '&state=' + encodeURIComponent(pairData.pairing_id);
                }}
              }} else {{
                const pairErr = await pairRes.json().catch(() => ({{}}));
                document.getElementById('statusDesc').textContent =
                  'Desktop pairing authorization failed: ' + (pairErr.detail || 'Invalid or expired pairing request.');
              }}
            }} catch (e) {{
              document.getElementById('statusDesc').textContent =
                'Network error completing desktop pairing. Please retry from ORION Desktop.';
            }}
          }}
        }} else {{
          document.getElementById('loadingState').style.display = 'none';
          document.getElementById('userPill').textContent = 'Workspace Connected';
          document.getElementById('successState').style.display = 'block';
        }}
      }} catch (err) {{
        document.getElementById('loadingState').style.display = 'none';
        document.getElementById('userPill').textContent = 'Authentication Error';
        document.getElementById('statusDesc').textContent = 'Failed to synchronize session cleanly.';
        document.getElementById('successState').style.display = 'block';
      }}
    }})();
  </script>
</body>
</html>"""
    return HTMLResponse(
        content=html_body,
        headers={
            "Content-Security-Policy": (
                f"default-src 'none'; style-src 'unsafe-inline'; script-src 'nonce-{csp_nonce}'; "
                "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
            ),
            "Cache-Control": "no-store",
        },
    )


@router.post("/desktop/pairing/initiate", response_model=DesktopPairingInitiateResponse)
async def initiate_desktop_pairing(
    req: DesktopPairingInitiateRequest,
    db: AsyncSession = Depends(get_db),
) -> DesktopPairingInitiateResponse:
    """Initiates a cryptographically bound desktop session pairing challenge."""
    pairing_id = str(uuid4())
    state_key = f"pair_{pairing_id}"
    expires_at = datetime.utcnow() + timedelta(seconds=300)

    client_secret = secrets.token_urlsafe(32)
    client_token_hash = hashlib.sha256(client_secret.encode("utf-8")).hexdigest()
    verifier_record = json.dumps(
        {"ch": req.client_challenge.lower(), "cth": client_token_hash},
        separators=(",", ":"),
    )

    state_record = OAuthState(
        id=str(uuid4()),
        state=state_key,
        code_verifier=verifier_record,
        expires_at=expires_at,
    )
    db.add(state_record)
    await db.commit()

    return DesktopPairingInitiateResponse(
        pairing_id=pairing_id,
        authorize_url=f"/auth/desktop/pairing?pairing_id={pairing_id}",
        expires_in_seconds=300,
        client_secret=client_secret,
    )


@router.get("/desktop/pairing", response_class=HTMLResponse)
async def desktop_pairing_page(
    request: Request,
    pairing_id: str = Query(...),
    user: User | None = Depends(get_current_user_optional),
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    """Renders the browser-based desktop pairing approval interface."""
    normalized_pid = _parse_pairing_uuid(pairing_id)
    state_key = f"pair_{normalized_pid}"
    stmt = select(OAuthState).where(OAuthState.state == state_key)
    res = await db.execute(stmt)
    state_record = res.scalar_one_or_none()

    if not state_record or state_record.consumed_at or state_record.expires_at < datetime.utcnow():
        return HTMLResponse(
            content="""<!DOCTYPE html><html><body style="background:#121212;color:#eee;font-family:sans-serif;text-align:center;padding:50px;">
            <h2>Pairing Expired or Invalid</h2><p>This pairing request has expired or is invalid. Please return to ORION Desktop and retry.</p>
            </body></html>""",
            status_code=400,
            headers={"Cache-Control": "no-store"},
        )

    safe_user_name = html.escape(user.display_name) if user else "Not Signed In"
    safe_user_email = html.escape(user.email) if user and user.email else ""
    identity_badge = f"{safe_user_name} ({safe_user_email})" if safe_user_email else safe_user_name
    csrf_token = request.cookies.get("orion_csrf") or ""
    csp_nonce = secrets.token_urlsafe(16)
    safe_context_json = json.dumps(
        {
            "pairingId": normalized_pid,
            "csrfToken": csrf_token,
            "signedIn": user is not None,
        }
    ).replace("</", "<\\/")

    html_body = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title>Authorize ORION Desktop</title>
  <style>
    body {{ background: #121212; color: #ECECEC; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; display: flex; align-items: center; justify-content: center; height: 100vh; margin: 0; }}
    .card {{ background: #1C1C1C; border: 1px solid #303030; border-radius: 16px; padding: 36px 32px; max-width: 440px; width: 100%; box-shadow: 0 20px 40px rgba(0,0,0,0.6); text-align: center; }}
    .btn {{ display: inline-flex; align-items: center; justify-content: center; background: #238636; color: #fff; padding: 12px 24px; border-radius: 12px; font-size: 14px; font-weight: 600; text-decoration: none; cursor: pointer; border: none; width: 100%; box-sizing: border-box; margin-top: 12px; }}
    .btn:hover {{ background: #2EA043; }}
    .btn:disabled {{ opacity: 0.5; cursor: not-allowed; }}
    .btn-secondary {{ background: #262626; border: 1px solid #383838; color: #ECECEC; }}
    .user-pill {{ display: inline-block; padding: 6px 14px; border-radius: 9999px; background: #262626; border: 1px solid #383838; font-size: 12px; margin: 12px 0 20px; }}
    .code-box {{ display: none; margin: 16px 0; padding: 12px; border-radius: 12px; background: #141414; border: 1px solid #333333; text-align: left; }}
    .code-box code {{ display: block; font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 12px; color: #4ADE80; word-break: break-all; margin-top: 6px; }}
  </style>
</head>
<body>
  <div class="card">
    <h2>Authorize ORION Desktop</h2>
    <p style="color:#949494; font-size:13px;">Allow ORION Desktop Application to access your workspaces and repositories.</p>
    <div id="authContent">
      <div class="user-pill">{identity_badge}</div>
      <div id="errorBox" style="display:none;color:#F87171;font-size:12px;margin-bottom:12px;"></div>
      <button class="btn" id="authorizeBtn" type="button" {"disabled" if user is None else ""}>
        {"Sign In via ORION Web First" if user is None else "Authorize Desktop Application"}
      </button>
    </div>
    <div id="resultContent" style="display:none; margin-top:20px;">
      <h3 style="color:#4ADE80;">Desktop Paired Successfully!</h3>
      <p style="color:#949494; font-size:13px;">ORION Desktop has been authorized. You may copy this one-time verification code if the Desktop window did not open automatically.</p>
      <div id="codeBox" class="code-box">
        <div style="font-size:11px; color:#949494;">One-Time Verification Code:</div>
        <code id="oneTimeCodeText"></code>
        <button id="copyCodeBtn" class="btn btn-secondary" type="button">Copy Verification Code</button>
      </div>
      <button class="btn btn-secondary" id="closeWindowBtn" type="button">Close Window</button>
    </div>
  </div>
  <script nonce="{csp_nonce}" id="pairingContext" type="application/json">{safe_context_json}</script>
  <script nonce="{csp_nonce}">
    (function() {{
      const ctxEl = document.getElementById('pairingContext');
      const ctx = JSON.parse(ctxEl ? ctxEl.textContent || '{{}}' : '{{}}');
      const btn = document.getElementById('authorizeBtn');
      const closeBtn = document.getElementById('closeWindowBtn');
      const copyCodeBtn = document.getElementById('copyCodeBtn');
      const errBox = document.getElementById('errorBox');
      if (closeBtn) {{
        closeBtn.addEventListener('click', function() {{ window.close(); }});
      }}
      if (!btn || !ctx.signedIn) return;
      btn.addEventListener('click', async function() {{
        btn.disabled = true;
        btn.textContent = 'Authorizing...';
        if (errBox) errBox.style.display = 'none';
        try {{
          const res = await fetch('/auth/desktop/pairing/authorize', {{
            method: 'POST',
            credentials: 'include',
            headers: {{
              'Content-Type': 'application/json',
              ...(ctx.csrfToken ? {{ 'X-CSRF-Token': ctx.csrfToken }} : {{}})
            }},
            body: JSON.stringify({{ pairing_id: ctx.pairingId }})
          }});
          if (!res.ok) {{
            const err = await res.json().catch(() => ({{ detail: 'Authorization failed' }}));
            if (errBox) {{
              errBox.textContent = err.detail || 'Authorization failed. Please ensure you are logged into ORION in this browser.';
              errBox.style.display = 'block';
            }}
            btn.disabled = false;
            btn.textContent = 'Retry Authorization';
            return;
          }}
          const data = await res.json();
          document.getElementById('authContent').style.display = 'none';
          document.getElementById('resultContent').style.display = 'block';
          if (data.one_time_code) {{
            const codeBox = document.getElementById('codeBox');
            const codeText = document.getElementById('oneTimeCodeText');
            if (codeText && codeBox) {{
              codeText.textContent = data.one_time_code;
              codeBox.style.display = 'block';
              if (copyCodeBtn) {{
                copyCodeBtn.addEventListener('click', async function() {{
                  try {{
                    await navigator.clipboard.writeText(data.one_time_code);
                    copyCodeBtn.textContent = 'Copied!';
                  }} catch (e) {{}}
                }});
              }}
            }}
            try {{
              window.location.href = 'orion://auth/callback?code=' + encodeURIComponent(data.one_time_code) + '&state=' + encodeURIComponent(ctx.pairingId);
            }} catch (e) {{}}
          }}
        }} catch (e) {{
          if (errBox) {{
            errBox.textContent = 'Network error authorizing desktop pairing.';
            errBox.style.display = 'block';
          }}
          btn.disabled = false;
          btn.textContent = 'Retry Authorization';
        }}
      }});
    }})();
  </script>
</body>
</html>"""
    return HTMLResponse(
        content=html_body,
        headers={
            "Content-Security-Policy": (
                f"default-src 'none'; style-src 'unsafe-inline'; script-src 'nonce-{csp_nonce}'; "
                "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
            ),
            "Cache-Control": "no-store",
        },
    )


async def _atomic_authorize_pairing(db: AsyncSession, *, pairing_id: str, user_id: str) -> str:
    """Atomically binds an active, unconsumed pairing challenge to the authorizing user."""
    normalized_pid = _parse_pairing_uuid(pairing_id)
    state_key = f"pair_{normalized_pid}"
    now = datetime.utcnow()
    one_time_code = secrets.token_urlsafe(32)

    upd = (
        update(OAuthState)
        .where(
            OAuthState.state == state_key,
            OAuthState.consumed_at.is_(None),
            OAuthState.initiating_user_id.is_(None),
            OAuthState.expires_at >= now,
        )
        .values(initiating_user_id=user_id, redirect_uri=one_time_code)
        .returning(OAuthState.id)
    )
    updated_id = (await db.execute(upd)).scalar_one_or_none()
    if not updated_id:
        existing = (await db.execute(select(OAuthState).where(OAuthState.state == state_key))).scalar_one_or_none()
        if not existing:
            raise HTTPException(status_code=404, detail="PAIRING_NOT_FOUND: Invalid or expired pairing request.")
        if existing.consumed_at is not None or existing.expires_at < now:
            raise HTTPException(status_code=410, detail="PAIRING_EXPIRED: Pairing request has expired.")
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="PAIRING_ALREADY_AUTHORIZED: Pairing request has already been authorized.",
        )

    await db.commit()
    return one_time_code


@router.post("/desktop/pairing/authorize", response_model=DesktopPairingAuthorizeResponse)
async def authorize_desktop_pairing(
    req: DesktopPairingAuthorizeRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DesktopPairingAuthorizeResponse:
    """Authorizes an active pairing challenge with the authenticated web user identity."""
    one_time_code = await _atomic_authorize_pairing(db, pairing_id=req.pairing_id, user_id=user.id)
    return DesktopPairingAuthorizeResponse(status="authorized", one_time_code=one_time_code)


class CompletePendingPairingRequest(BaseModel):
    pairing_id: str = Field(..., min_length=1)


@router.post("/desktop/pairing/complete-pending")
async def complete_pending_desktop_pairing(
    request: Request,
    req: CompletePendingPairingRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Completes a specific loopback desktop pairing after browser SSO callback."""
    client_host = request.client.host if request.client else "unknown"
    if client_host not in ("127.0.0.1", "::1", "localhost", "testclient", "testserver"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="LOOPBACK_REQUIRED: Pending auto-pairing is restricted to loopback requests.",
        )

    normalized_pid = _parse_pairing_uuid(req.pairing_id)
    one_time_code = await _atomic_authorize_pairing(db, pairing_id=normalized_pid, user_id=user.id)
    return {"status": "authorized", "pairing_id": normalized_pid, "one_time_code": one_time_code}


@router.post("/desktop/pairing/exchange", response_model=LoginResponse)
async def exchange_desktop_pairing(
    req: DesktopPairingExchangeRequest,
    response: Response,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> LoginResponse:
    """Redeems an authorized pairing challenge with proof-of-possession and one-time code."""
    normalized_pid = _parse_pairing_uuid(req.pairing_id)
    state_key = f"pair_{normalized_pid}"
    stmt = select(OAuthState).where(OAuthState.state == state_key)
    res = await db.execute(stmt)
    state_record = res.scalar_one_or_none()

    now = datetime.utcnow()
    if not state_record:
        raise HTTPException(status_code=404, detail="PAIRING_NOT_FOUND: Invalid pairing request.")
    if state_record.consumed_at:
        raise HTTPException(status_code=400, detail="PAIRING_ALREADY_USED: This pairing code has already been redeemed.")
    if state_record.expires_at < now:
        raise HTTPException(status_code=410, detail="PAIRING_EXPIRED: Pairing session has expired.")
    if not state_record.initiating_user_id or not state_record.redirect_uri:
        raise HTTPException(status_code=403, detail="PAIRING_PENDING: Desktop pairing has not yet been approved in the browser.")

    try:
        verifier_data = json.loads(state_record.code_verifier)
        expected_challenge = str(verifier_data["ch"])
        expected_secret_hash = str(verifier_data["cth"])
    except Exception as exc:
        raise HTTPException(status_code=400, detail="PAIRING_CORRUPT: Invalid pairing challenge record.") from exc

    # Verify initiating desktop client binding
    computed_secret_hash = hashlib.sha256(req.client_secret.encode("utf-8")).hexdigest()
    if not hmac.compare_digest(computed_secret_hash.lower(), expected_secret_hash.lower()):
        raise HTTPException(status_code=403, detail="CLIENT_BINDING_FAILED: Invalid initiating desktop client credential.")

    # Cryptographic Proof-of-Possession check
    computed_challenge = hashlib.sha256(req.client_nonce.encode("utf-8")).hexdigest()
    if not hmac.compare_digest(computed_challenge.lower(), expected_challenge.lower()):
        raise HTTPException(status_code=403, detail="PROOF_OF_POSSESSION_FAILED: Invalid client nonce.")

    # Validate single-use browser authorization code
    if not hmac.compare_digest(req.code, state_record.redirect_uri):
        raise HTTPException(status_code=403, detail="INVALID_AUTHORIZATION_CODE: Code mismatch.")

    # Atomic single-use redemption guard against concurrent replay races
    consume_stmt = (
        update(OAuthState)
        .where(
            OAuthState.id == state_record.id,
            OAuthState.consumed_at.is_(None),
            OAuthState.expires_at >= now,
            OAuthState.initiating_user_id == state_record.initiating_user_id,
        )
        .values(consumed_at=now)
        .returning(OAuthState.id)
    )
    consumed_id = (await db.execute(consume_stmt)).scalar_one_or_none()
    if not consumed_id:
        raise HTTPException(status_code=409, detail="PAIRING_ALREADY_USED: Concurrent pairing redemption rejected.")

    # Load authenticated user
    user_stmt = select(User).where(User.id == state_record.initiating_user_id)
    user_res = await db.execute(user_stmt)
    user = user_res.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="USER_NOT_FOUND: User record not found.")

    settings = get_settings()
    auth_session = await create_auth_session(
        db,
        user_id=user.id,
        method="desktop_pairing",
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
        session_token=token,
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
    authorization: str | None = Header(None, alias="Authorization"),
    orion_session: str | None = Cookie(None),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Revokes the server-side session and clears cookies."""
    settings = get_settings()
    from orion_api.auth.session import token_session_id

    raw_token = orion_session
    if authorization and authorization.startswith("Bearer "):
        raw_token = authorization[len("Bearer ") :].strip()
    session_id = token_session_id(raw_token, settings.session_secret)
    if session_id:
        await revoke_auth_session(db, session_id)
    response.delete_cookie(key="orion_session")
    response.delete_cookie(key="orion_csrf")
    return {"status": "logged_out"}
