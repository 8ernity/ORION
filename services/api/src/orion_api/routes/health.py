"""Health and readiness check endpoints."""

import os
import time
from typing import Any

import httpx
from fastapi import APIRouter, Depends, Response, status
from orion_api.auth.dependencies import get_current_user
from orion_api.config import get_settings
from orion_api.db.models import User
from orion_api.db.session import get_engine
from orion_contracts.health import DependencyStatus, HealthResponse, ReadinessResponse
from sqlalchemy import text

router = APIRouter(tags=["health"])


@router.get("/health/live", response_model=HealthResponse)
async def liveness_probe() -> HealthResponse:
    """Public liveness check; reports process status with zero secrets."""
    return HealthResponse(status="ok")


@router.get("/api/v1/github/health")
async def github_app_health(
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Inspects genuine GitHub App or token credentials, returning verified connection status without leaking secrets. Requires authenticated user."""
    app_id = os.getenv("GITHUB_APP_ID")
    token = os.getenv("GITHUB_TOKEN") or os.getenv("GITHUB_APP_TOKEN")
    private_key = os.getenv("GITHUB_APP_PRIVATE_KEY")
    key_path = os.getenv("GITHUB_PRIVATE_KEY_PATH")

    if not private_key and key_path and os.path.exists(key_path):
        try:
            with open(key_path, "r", encoding="utf-8") as f:
                private_key = f.read()
        except Exception:
            pass

    # 1. Test GitHub App credentials if configured
    if app_id and private_key:
        try:
            from orion_worker.github_broker import generate_github_app_jwt

            jwt_token = generate_github_app_jwt(app_id, private_key)
            async with httpx.AsyncClient(timeout=15.0) as client:
                res = await client.get(
                    "https://api.github.com/app",
                    headers={
                        "Accept": "application/vnd.github+json",
                        "Authorization": f"Bearer {jwt_token}",
                        "X-GitHub-Api-Version": "2022-11-28",
                    },
                )
                if res.status_code == 200:
                    app_data = res.json()
                    # Check installations count
                    inst_res = await client.get(
                        "https://api.github.com/app/installations",
                        headers={
                            "Accept": "application/vnd.github+json",
                            "Authorization": f"Bearer {jwt_token}",
                            "X-GitHub-Api-Version": "2022-11-28",
                        },
                    )
                    installations = inst_res.json() if inst_res.status_code == 200 else []
                    return {
                        "status": "connected",
                        "auth_type": "app",
                        "app_id": app_id,
                        "app_name": app_data.get("name"),
                        "app_slug": app_data.get("slug"),
                        "installations_count": len(installations) if isinstance(installations, list) else 0,
                        "message": f"GitHub App '{app_data.get('name')}' authenticated successfully",
                    }
                else:
                    return {
                        "status": "error",
                        "auth_type": "app",
                        "app_id": app_id,
                        "message": f"GitHub App authentication failed: HTTP {res.status_code}",
                    }
        except Exception as exc:
            return {
                "status": "error",
                "auth_type": "app",
                "app_id": app_id,
                "message": f"GitHub App verification error: {exc!s}",
            }

    # 2. Test Personal Access Token if configured
    if token:
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                res = await client.get(
                    "https://api.github.com/user",
                    headers={
                        "Accept": "application/vnd.github+json",
                        "Authorization": f"Bearer {token}",
                        "X-GitHub-Api-Version": "2022-11-28",
                    },
                )
                if res.status_code == 200:
                    user_data = res.json()
                    return {
                        "status": "connected",
                        "auth_type": "pat",
                        "login": user_data.get("login"),
                        "message": f"GitHub PAT authenticated for @{user_data.get('login')}",
                    }
                else:
                    return {
                        "status": "error",
                        "auth_type": "pat",
                        "message": f"GitHub token authentication failed: HTTP {res.status_code}",
                    }
        except Exception as exc:
            return {
                "status": "error",
                "auth_type": "pat",
                "message": f"GitHub PAT verification error: {exc!s}",
            }

    return {
        "status": "not_configured",
        "auth_type": "none",
        "message": "GitHub App credentials (GITHUB_APP_ID & GITHUB_APP_PRIVATE_KEY) or GITHUB_TOKEN not configured in environment.",
    }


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

    return ReadinessResponse(status=overall_status, dependencies=deps)
