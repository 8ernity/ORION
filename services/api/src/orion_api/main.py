"""FastAPI Application entrypoint for ORION Control Plane API."""

from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager, suppress
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.base import BaseHTTPMiddleware

from orion_api.config import get_settings
from orion_api.db.session import init_db
from orion_api.logging import configure_logging, request_id_ctx, trace_id_ctx
from orion_api.routes.approvals import router as approvals_router
from orion_api.routes.auth import router as auth_router
from orion_api.routes.health import router as health_router
from orion_api.routes.models import router as models_router
from orion_api.routes.policies import router as policies_router
from orion_api.routes.repos import router as repos_router
from orion_api.routes.sessions import router as sessions_router
from orion_api.routes.tasks import router as tasks_router
from orion_api.routes.webhooks import router as webhooks_router
from orion_api.routes.workspaces import router as workspaces_router


class CorrelationIdMiddleware(BaseHTTPMiddleware):
    """Injects and propagates request_id and trace_id headers and context variables."""

    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        req_id = request.headers.get("X-Request-ID") or str(uuid4())
        trc_id = request.headers.get("X-Trace-ID") or req_id

        request_id_ctx.set(req_id)
        trace_id_ctx.set(trc_id)

        response: Response = await call_next(request)
        response.headers["X-Request-ID"] = req_id
        response.headers["X-Trace-ID"] = trc_id
        return response


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Startup and shutdown lifecycle."""
    configure_logging()
    settings = get_settings()
    if settings.app_env in ("development", "test"):
        # Auto-create tables in local/test mode
        with suppress(Exception):
            await init_db()
    yield


def create_app() -> FastAPI:
    """Builds and configures the FastAPI application instance."""
    app = FastAPI(
        title="ORION API",
        version="0.2.0",
        description="Orchestrated Repository Intelligence & Operations Network Control Plane",
        lifespan=lifespan,
    )

    # Middleware
    app.add_middleware(CorrelationIdMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Mount routers
    app.include_router(health_router)
    app.include_router(auth_router)
    app.include_router(repos_router)
    app.include_router(webhooks_router)  # Mounted at /webhooks/github
    app.include_router(tasks_router)
    app.include_router(approvals_router)
    app.include_router(policies_router)
    app.include_router(sessions_router)
    app.include_router(workspaces_router)
    app.include_router(models_router)

    return app


app = create_app()
