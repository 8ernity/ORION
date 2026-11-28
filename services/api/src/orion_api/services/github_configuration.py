"""One source of truth for GitHub onboarding configuration (never returns secrets)."""

from pathlib import Path
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey
from orion_api.config import Settings
from orion_api.services.github_setup_store import load_credentials
from pydantic import BaseModel, Field


class GitHubHealth(BaseModel):
    contract_version: str = "github-v1"
    status: str
    auth_type: str = "app"
    message: str
    app_configured: bool = False
    oauth_configured: bool = False
    app_verified: bool = False
    account_connected: bool = False
    installations_count: int = 0
    app_slug: str | None = None
    app_name: str | None = None
    diagnostics: list[str] = Field(default_factory=list)
    homepage_url: str
    callback_url: str
    setup_url: str
    webhook_url: str


def read_app_private_key(settings: Settings) -> str:
    if settings.github_app_private_key:
        return str(settings.github_app_private_key)
    if settings.github_private_key_path:
        return Path(settings.github_private_key_path).read_text(encoding="utf-8")
    return ""


def configured(value: str | None) -> bool:
    return bool(value and value.strip() and not value.startswith(("dummy", "your_", "SET_", "<")))


def github_configuration(settings: Settings) -> GitHubHealth:
    api = settings.api_base_url.rstrip("/")
    web = settings.web_base_url.rstrip("/")
    diagnostics: list[str] = []
    client_id = settings.github_client_id or settings.github_oauth_client_id
    oauth_ready = configured(client_id) and configured(settings.github_client_secret)
    for name, value in (
        ("GITHUB_CLIENT_ID", client_id),
        ("GITHUB_CLIENT_SECRET", settings.github_client_secret),
    ):
        if not configured(value):
            diagnostics.append(f"{name} is missing or a placeholder.")
    app_ready = bool(settings.github_app_id and settings.github_app_id.isdigit())
    if not app_ready:
        diagnostics.append("GITHUB_APP_ID must be the numeric ID of the same GitHub App used for OAuth.")
    if not settings.github_app_slug:
        diagnostics.append("GITHUB_APP_SLUG is missing.")
        app_ready = False
    try:
        key = read_app_private_key(settings)
        if not key or not isinstance(
            serialization.load_pem_private_key(key.encode(), password=None), RSAPrivateKey
        ):
            raise ValueError("RSA private key required")
    except (OSError, ValueError, TypeError):
        diagnostics.append(
            "Set GITHUB_APP_PRIVATE_KEY or a readable GITHUB_PRIVATE_KEY_PATH containing an unencrypted RSA private key."
        )
        app_ready = False
    if (
        settings.github_webhook_secret == "test-webhook-secret-do-not-use-in-prod"
        or not settings.github_webhook_secret
    ):
        diagnostics.append("GITHUB_WEBHOOK_SECRET is missing or uses the development default.")
    if not settings.credential_encryption_key and not load_credentials():
        diagnostics.append("Set a persistent CREDENTIAL_ENCRYPTION_KEY before storing GitHub account tokens.")
    if (
        settings.session_secret == "dev-session-secret-change-in-prod"
        or settings.csrf_secret == "dev-csrf-secret-change-in-prod"
    ):
        diagnostics.append(
            "SESSION_SECRET and CSRF_SECRET still use development defaults; configure private random values."
        )
    if web not in settings.allowed_origins:
        diagnostics.append("WEB_BASE_URL must be included in ALLOWED_ORIGINS for credentialed requests.")
    api_url, web_url = urlsplit(api), urlsplit(web)
    if api_url.hostname != web_url.hostname or api_url.scheme != web_url.scheme:
        diagnostics.append(
            "Use the same scheme and hostname for API_BASE_URL and WEB_BASE_URL so session and CSRF cookies work."
        )
    if settings.session_cookie_secure and api_url.scheme != "https":
        diagnostics.append("SESSION_COOKIE_SECURE requires HTTPS; use false only for local HTTP development.")
    if api_url.hostname in ("localhost", "127.0.0.1", "::1"):
        diagnostics.append(
            "GitHub cannot deliver webhooks to localhost; use a public HTTPS webhook forwarder for CI events."
        )
    return GitHubHealth(
        status="not_authenticated" if app_ready and oauth_ready else "not_configured",
        message="Connect GitHub to verify your account and App access."
        if app_ready and oauth_ready
        else "GitHub connection is not available yet. Ask the ORION administrator to complete the one-time GitHub App setup.",
        app_configured=app_ready,
        oauth_configured=oauth_ready,
        app_slug=settings.github_app_slug,
        diagnostics=diagnostics,
        homepage_url=web,
        callback_url=f"{api}/api/v1/auth/github/callback",
        setup_url=f"{api}/api/v1/github/installations/callback?redirect=true",
        webhook_url=f"{api}/webhooks/github",
    )
