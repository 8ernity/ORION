"""One-time, server-owner-authorized GitHub App Manifest registration."""

from __future__ import annotations

import logging
import secrets
from collections.abc import Callable, Coroutine
from typing import Any
from urllib.parse import urlsplit

import httpx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey
from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.routing import APIRoute
from orion_api.config import get_settings
from orion_api.services.github_configuration import configured
from orion_api.services.github_setup_store import (
    begin_setup,
    consume_setup,
    load_credentials,
    save_credentials,
)
from pydantic import BaseModel, Field, SecretStr


class SetupRoute(APIRoute):
    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handler = super().get_route_handler()

        async def safe_handler(request: Request) -> Response:
            try:
                response = await handler(request)
            except RequestValidationError:
                # FastAPI's default validation body echoes submitted input, including secrets.
                response = JSONResponse(
                    status_code=422,
                    content={
                        "detail": "Invalid setup fields. Check the App ID, client ID, secret, and PEM file."
                    },
                )
            response.headers["Cache-Control"] = "no-store"
            return response

        return safe_handler


router = APIRouter(prefix="/api/v1/admin/github/setup", tags=["github-setup"], route_class=SetupRoute)
COOKIE = "orion_github_setup"
COOKIE_PATH = "/api/v1/admin/github/setup"
logger = logging.getLogger(__name__)


class GitHubSetupRequest(BaseModel):
    token: str = Field(min_length=40, max_length=128)


class GitHubSetupResponse(BaseModel):
    registration_url: str
    manifest: dict[str, Any]
    webhook_active: bool


class GitHubImportRequest(GitHubSetupRequest):
    app_id: str = Field(pattern="^[0-9]+$", max_length=30)
    client_id: str = Field(min_length=1, max_length=100)
    client_secret: SecretStr = Field(min_length=1, max_length=256)
    private_key: SecretStr = Field(min_length=100, max_length=32768)
    webhook_secret: SecretStr = Field(default=SecretStr(""), max_length=256)


class GitHubImportResponse(BaseModel):
    app_slug: str


def _ensure_available() -> None:
    settings = get_settings()
    if load_credentials() or configured(settings.github_app_id) or configured(settings.github_client_secret):
        raise HTTPException(409, "A shared GitHub App is already configured. Setup cannot replace it.")


def _validated_origins(request: Request) -> tuple[str, str, bool]:
    settings = get_settings()
    api = settings.api_base_url.rstrip("/")
    web = settings.web_base_url.rstrip("/")
    if request.headers.get("origin") != web:
        raise HTTPException(403, "Administrator setup must be started from the ORION dashboard.")
    api_url, web_url = urlsplit(api), urlsplit(web)
    local = api_url.hostname in ("localhost", "127.0.0.1", "::1")
    if (
        api_url.hostname != web_url.hostname
        or api_url.scheme != web_url.scheme
        or web not in settings.allowed_origins
    ):
        raise HTTPException(
            409,
            "The dashboard and API must use the same hostname and scheme, with the dashboard allowed by CORS.",
        )
    if (not local and (api_url.scheme != "https" or not settings.session_cookie_secure)) or (
        settings.session_cookie_secure and api_url.scheme != "https"
    ):
        raise HTTPException(
            409,
            "Use HTTPS and secure cookies for hosted administrator setup; HTTP is supported only on localhost.",
        )
    return api, web, local


@router.post("/start", response_model=GitHubSetupResponse)
def start_setup(body: GitHubSetupRequest, request: Request, response: Response) -> GitHubSetupResponse:
    _ensure_available()
    settings = get_settings()
    api, web, local = _validated_origins(request)
    browser = secrets.token_urlsafe(32)
    try:
        state = begin_setup(body.token, browser)
    except ValueError as exc:
        raise HTTPException(403, str(exc)) from None
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.set_cookie(
        COOKIE,
        browser,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="lax",
        max_age=1800,
        path=COOKIE_PATH,
    )
    return GitHubSetupResponse(
        registration_url=f"https://github.com/settings/apps/new?state={state}",
        webhook_active=not local,
        manifest={
            "name": "ORION",
            "url": web,
            "redirect_url": f"{api}{COOKIE_PATH}/callback",
            "callback_urls": [f"{api}/api/v1/auth/github/callback"],
            "setup_url": f"{api}/api/v1/github/installations/callback?redirect=true",
            "public": True,
            "request_oauth_on_install": False,
            "setup_on_update": True,
            # GitHub validates a supplied hook URL even when active is false.
            # Omit the optional hook configuration entirely for local installs.
            **({"hook_attributes": {"url": f"{api}/webhooks/github", "active": True}} if not local else {}),
            "default_permissions": {
                "contents": "write" if settings.enable_github_write_actions else "read",
                "pull_requests": "write" if settings.enable_github_write_actions else "read",
                "actions": "read",
                "checks": "read",
                "metadata": "read",
            },
            "default_events": []
            if local
            else ["workflow_run", "check_run", "check_suite", "pull_request", "push"],
        },
    )


@router.post("/import", response_model=GitHubImportResponse)
async def import_existing_app(body: GitHubImportRequest, request: Request) -> GitHubImportResponse:
    """Recover an existing App after a failed manifest exchange, without recreating it."""
    _ensure_available()
    _validated_origins(request)
    nonce = secrets.token_urlsafe(32)
    try:
        state = begin_setup(body.token, nonce)
        consume_setup(state, nonce)
    except ValueError as exc:
        raise HTTPException(403, str(exc)) from None
    pem = body.private_key.get_secret_value()
    if not body.client_secret.get_secret_value().strip():
        raise HTTPException(400, "Enter the GitHub App client secret.")
    try:
        key = serialization.load_pem_private_key(pem.encode(), password=None)
        if not isinstance(key, RSAPrivateKey):
            raise ValueError("RSA required")
        from orion_worker.github_broker import generate_github_app_jwt

        jwt_token = generate_github_app_jwt(body.app_id, pem)
    except (ValueError, TypeError):
        raise HTTPException(
            400, "Choose an unencrypted RSA private-key PEM generated for this GitHub App."
        ) from None
    try:
        async with httpx.AsyncClient(timeout=20.0, follow_redirects=False) as client:
            result = await client.get(
                "https://api.github.com/app",
                headers={"Authorization": f"Bearer {jwt_token}", "Accept": "application/vnd.github+json"},
            )
            if result.status_code in (401, 403):
                raise HTTPException(
                    400, "GitHub rejected this App ID/private key. Confirm they belong to the same App."
                )
            result.raise_for_status()
            app = result.json()
    except (httpx.HTTPError, ValueError):
        raise HTTPException(
            502, "Could not verify the App with GitHub. Check the API server's network connection and retry."
        ) from None
    if (
        not isinstance(app, dict)
        or str(app.get("id")) != body.app_id
        or app.get("client_id") != body.client_id
        or not isinstance(app.get("slug"), str)
        or not app["slug"]
    ):
        raise HTTPException(400, "The App ID and client ID must match the App verified by GitHub.")
    try:
        save_credentials(
            {
                "GITHUB_APP_ID": body.app_id,
                "GITHUB_APP_SLUG": app["slug"],
                "GITHUB_CLIENT_ID": body.client_id,
                "GITHUB_CLIENT_SECRET": body.client_secret.get_secret_value(),
                "GITHUB_APP_PRIVATE_KEY": pem,
                "GITHUB_WEBHOOK_SECRET": body.webhook_secret.get_secret_value(),
            }
        )
    except FileExistsError:
        raise HTTPException(409, "A shared App has already been saved. It was not replaced.") from None
    except OSError:
        raise HTTPException(
            503,
            "The API could not save credentials securely. Check its service account and credential-directory permissions.",
        ) from None
    return GitHubImportResponse(app_slug=app["slug"])


@router.get("/callback")
async def complete_setup(
    request: Request,
    code: str = Query(..., min_length=1, max_length=256, pattern="^[a-zA-Z0-9_\\-]+$"),
    state: str = Query(..., min_length=40, max_length=128),
) -> RedirectResponse:
    _ensure_available()
    browser = request.cookies.get(COOKIE)
    if not browser:
        raise HTTPException(
            400, "The setup browser cookie is missing. Restart administrator setup in the same browser."
        )
    try:
        consume_setup(state, browser)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    settings = get_settings()
    outcome = "complete"
    stage = "exchange"
    try:
        async with httpx.AsyncClient(timeout=20.0, follow_redirects=False) as client:
            result = await client.post(
                f"https://api.github.com/app-manifests/{code}/conversions",
                headers={"Accept": "application/vnd.github+json"},
            )
            result.raise_for_status()
            data = result.json()
        stage = "response"
        required = ("client_id", "client_secret", "pem", "slug")
        if not isinstance(data, dict) or any(
            not isinstance(data.get(k), str) or not data[k].strip() for k in required
        ):
            raise ValueError("Incomplete GitHub response")
        webhook_secret = data.get("webhook_secret") or ""
        local = urlsplit(settings.api_base_url).hostname in ("localhost", "127.0.0.1", "::1")
        if not isinstance(webhook_secret, str) or (not local and not webhook_secret.strip()):
            raise ValueError("Missing secret for enabled webhooks")
        app_id = str(data.get("id", ""))
        if not app_id.isdigit() or int(app_id) <= 0:
            raise ValueError("Invalid GitHub App ID")
        key = serialization.load_pem_private_key(data["pem"].encode(), password=None)
        if not isinstance(key, RSAPrivateKey):
            raise ValueError("Invalid GitHub App private key")
        stage = "storage"
        save_credentials(
            {
                "GITHUB_APP_ID": app_id,
                "GITHUB_APP_SLUG": data["slug"],
                "GITHUB_CLIENT_ID": data["client_id"],
                "GITHUB_CLIENT_SECRET": data["client_secret"],
                "GITHUB_APP_PRIVATE_KEY": data["pem"],
                "GITHUB_WEBHOOK_SECRET": webhook_secret,
            }
        )
    except (httpx.HTTPError, ValueError, TypeError, OSError):
        # Never include GitHub response bodies, temporary codes, or credentials in logs/URLs.
        outcome = f"failed_{stage}"
        logger.warning("GitHub App setup failed during %s", stage)
    response = RedirectResponse(
        f"{settings.web_base_url.rstrip('/')}/setup/github?setup={outcome}", status_code=303
    )
    response.delete_cookie(
        COOKIE, path=COOKIE_PATH, secure=settings.session_cookie_secure, httponly=True, samesite="lax"
    )
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response
