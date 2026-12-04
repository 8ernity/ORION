"""Health and readiness check endpoints."""

import asyncio
import shutil
import subprocess
import sys
import time

import httpx
from cryptography.fernet import InvalidToken
from fastapi import APIRouter, Depends, Response, status
from orion_api.auth.crypto import decrypt_token
from orion_api.auth.dependencies import get_current_user_optional, get_user_workspace_ids
from orion_api.config import get_settings
from orion_api.db.models import GitHubAccountConnection, Installation, User
from orion_api.db.session import get_db, get_engine
from orion_api.services.github_configuration import GitHubHealth, github_configuration, read_app_private_key
from orion_contracts.health import DependencyStatus, HealthResponse, ReadinessResponse
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(tags=["health"])


@router.get("/health/live", response_model=HealthResponse)
async def liveness_probe() -> HealthResponse:
    """Public liveness check; reports process status with zero secrets."""
    return HealthResponse(status="ok")


@router.get("/api/v1/github/health", response_model=GitHubHealth)
async def github_app_health(
    response: Response,
    user: User | None = Depends(get_current_user_optional),
    db: AsyncSession = Depends(get_db),
) -> GitHubHealth:
    """Report configuration separately from live App and caller authentication."""
    response.headers["Cache-Control"] = "no-store"
    settings = get_settings()
    health = github_configuration(settings)
    if not user or not health.app_configured or not health.oauth_configured:
        return health
    from orion_worker.github_broker import generate_github_app_jwt

    try:
        jwt_token = generate_github_app_jwt(str(settings.github_app_id), read_app_private_key(settings))
        async with httpx.AsyncClient(timeout=15.0) as client:
            app_response = await client.get(
                "https://api.github.com/app",
                headers={"Accept": "application/vnd.github+json", "Authorization": f"Bearer {jwt_token}"},
            )
            if app_response.status_code != 200:
                health.status = "error"
                health.message = f"GitHub rejected App authentication (HTTP {app_response.status_code})."
                return health
            app = app_response.json()
            if app.get("slug") != settings.github_app_slug or app.get("client_id") != (
                settings.github_client_id or settings.github_oauth_client_id
            ):
                health.status = "error"
                health.message = "GITHUB_APP_SLUG and GITHUB_CLIENT_ID must match the App authenticated by the private key."
                return health
            health.app_verified = True
            health.app_name = app.get("name")
            permissions = app.get("permissions") or {}
            for permission in ("contents", "actions"):
                if permissions.get(permission) not in ("read", "write"):
                    health.diagnostics.append(
                        f"The GitHub App needs {permission}:read for repository and CI access."
                    )
            if settings.enable_github_write_actions:
                for permission in ("contents", "pull_requests"):
                    if permissions.get(permission) != "write":
                        health.diagnostics.append(
                            f"The GitHub App needs {permission}:write for the enabled repair workflow."
                        )
            connection = await db.scalar(
                select(GitHubAccountConnection).where(
                    GitHubAccountConnection.user_id == user.id,
                    GitHubAccountConnection.revoked_at.is_(None),
                )
            )
            if connection and connection.access_token_encrypted:
                token = decrypt_token(connection.access_token_encrypted)
                identity = await client.get(
                    "https://api.github.com/user", headers={"Authorization": f"Bearer {token}"}
                )
                health.account_connected = (
                    identity.status_code == 200 and identity.json().get("id") == user.github_user_id
                )
            if not health.account_connected:
                health.status = "not_authenticated"
                health.message = "App verified. Connect GitHub again to authorize your account."
                return health
    except (httpx.HTTPError, ValueError, OSError, TypeError, InvalidToken):
        health.status = "error"
        health.message = "GitHub verification failed. Check connectivity and App credentials, then reconnect."
        return health
    workspace_ids = await get_user_workspace_ids(user.id, db)
    installations = (
        await db.scalars(
            select(Installation).where(
                Installation.workspace_id.in_(workspace_ids),
                Installation.active.is_(True),
                Installation.verified_at.is_not(None),
                Installation.suspended_at.is_(None),
            )
        )
    ).all()
    health.installations_count = len(installations)
    health.status = "connected"
    health.message = "GitHub account and App verified. " + (
        f"{len(installations)} installation(s) linked to your workspaces."
        if installations
        else "Select a workspace and install the App to grant repository access."
    )
    return health


@router.get("/health/ready", response_model=ReadinessResponse)
async def readiness_probe(response: Response) -> ReadinessResponse:
    """Readiness probe checking core dependencies (DB and Redis)."""
    settings = get_settings()
    deps: list[DependencyStatus] = []
    all_ready = True

    # 1. Check Database connectivity
    db_status = "ok"
    db_latency: float | None = None
    try:
        t0 = time.perf_counter()
        engine = get_engine()
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        db_latency = (time.perf_counter() - t0) * 1000.0
    except Exception as e:
        db_status = "down"
        all_ready = False
        deps.append(DependencyStatus(name="database", status=db_status, details={"error": str(e)}))
    else:
        deps.append(DependencyStatus(name="database", status=db_status, latency_ms=round(db_latency, 2)))

    # 2. Check Redis connectivity (optional / non-fatal in dev mode if redis not running locally)
    # We report dependency status accurately
    if settings.embedded_worker:
        # Local background mode runs jobs inside this process; there is no broker to probe.
        deps.append(
            DependencyStatus(name="job_queue", status="ok", details={"mode": "embedded", "broker": "none"})
        )
    else:
        try:
            import redis.asyncio as aioredis

            t0 = time.perf_counter()
            r = aioredis.from_url(settings.redis_url, socket_connect_timeout=1.0)
            await r.ping()
            redis_latency = (time.perf_counter() - t0) * 1000.0
            await r.close()
            deps.append(DependencyStatus(name="redis", status="ok", latency_ms=round(redis_latency, 2)))
        except Exception:
            # In development, Redis might be local/optional; in prod it would be down
            status_label = "down" if settings.app_env == "production" else "degraded"
            if settings.app_env == "production":
                all_ready = False
            deps.append(
                DependencyStatus(name="redis", status=status_label, details={"error": "Redis unreachable"})
            )

    overall_status = "ready" if all_ready else "not_ready"
    if not all_ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    # 3. Check Sandbox Docker availability (informational in readiness response)
    docker_exe = shutil.which("docker")
    docker_ok = False
    if docker_exe:
        try:
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
            res = await asyncio.to_thread(
                subprocess.run,
                [docker_exe, "info"],
                capture_output=True,
                timeout=2.0,
                creationflags=creationflags,
            )
            docker_ok = res.returncode == 0
        except Exception:
            docker_ok = False
    deps.append(
        DependencyStatus(
            name="sandbox_docker",
            status="ok" if docker_ok else "unavailable",
            details={"docker_available": docker_ok},
        )
    )

    return ReadinessResponse(status=overall_status, dependencies=deps)
