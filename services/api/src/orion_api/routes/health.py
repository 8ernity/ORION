"""Health and readiness check endpoints."""

import time

from fastapi import APIRouter, Response, status
from orion_api.config import get_settings
from orion_api.db.session import get_engine
from orion_contracts.health import DependencyStatus, HealthResponse, ReadinessResponse
from sqlalchemy import text

router = APIRouter(tags=["health"])


@router.get("/health/live", response_model=HealthResponse)
async def liveness_probe() -> HealthResponse:
    """Public liveness check; reports process status with zero secrets."""
    return HealthResponse(status="ok")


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
