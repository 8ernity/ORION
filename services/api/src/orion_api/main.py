"""FastAPI Application entrypoint for ORION Control Plane API."""

import asyncio
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager, suppress
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from orion_api.auth.session import token_session_id, verify_csrf_token
from orion_api.config import get_settings
from orion_api.db.session import init_db
from orion_api.logging import configure_logging, request_id_ctx, trace_id_ctx
from orion_api.routes.approvals import router as approvals_router
from orion_api.routes.auth import router as auth_router
from orion_api.routes.ci_runs import router as ci_runs_router
from orion_api.routes.github_auth import router as github_auth_router
from orion_api.routes.github_setup import router as github_setup_router
from orion_api.routes.health import router as health_router
from orion_api.routes.models import router as models_router
from orion_api.routes.policies import router as policies_router
from orion_api.routes.repos import router as repos_router
from orion_api.routes.security import router as security_router
from orion_api.routes.sessions import router as sessions_router
from orion_api.routes.settings import router as settings_router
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


class CSRFMiddleware(BaseHTTPMiddleware):
    """Enforces CSRF token check on state-mutating requests when using cookie authentication."""

    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        # Safe methods bypass CSRF
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return await call_next(request)

        # Requests carrying explicit Bearer token authentication bypass CSRF checks
        # because Authorization headers cannot be automatically attached cross-site by browsers
        auth_header = request.headers.get("Authorization", "")
        if auth_header.lower().startswith("bearer "):
            return await call_next(request)

        # Exempt endpoints: GitHub webhook (HMAC authenticated), dev login, and
        # non-cookie credentialed desktop pairing initiation/exchange handshake.
        path = request.url.path
        if (
            path.startswith("/webhooks/")
            or path in (
                "/auth/desktop/pairing/initiate",
                "/auth/desktop/pairing/exchange",
                "/api/v1/auth/desktop/pairing/initiate",
                "/api/v1/auth/desktop/pairing/exchange",
                "/auth/login/dev",
                "/auth/login",
                "/api/v1/auth/login/dev",
                "/api/v1/auth/login",
                "/auth/supabase/sync",
                "/api/v1/auth/supabase/sync",
                "/auth/supabase/configure",
                "/api/v1/auth/supabase/configure",
            )
        ):
            return await call_next(request)

        session_token = request.cookies.get("orion_session")
        if session_token:
            settings = get_settings()
            csrf_token = request.headers.get("X-CSRF-Token")
            csrf_session_id = token_session_id(session_token, settings.session_secret) or session_token

            if not verify_csrf_token(csrf_token, csrf_session_id, settings.csrf_secret):
                return JSONResponse(
                    status_code=403,
                    content={"detail": "CSRF token validation failed"},
                )

            # Origin check in production
            origin = request.headers.get("origin") or request.headers.get("referer")
            if origin and settings.app_env == "production":
                from urllib.parse import urlparse

                parsed_origin = urlparse(origin)
                origin_base = f"{parsed_origin.scheme}://{parsed_origin.netloc}"
                if origin_base not in settings.allowed_origins:
                    return JSONResponse(
                        status_code=403,
                        content={"detail": "Forbidden origin for state-mutating request"},
                    )

        return await call_next(request)


async def _start_port_forwarder(target_base: str) -> list[asyncio.Server]:
    """Starts dual-stack forwarders on the alternate web port (3001 or 3000) for OAuth redirects.

    Serves an HTML client-side redirect page so OAuth URL fragments (#access_token=...)
    are preserved and carried over to the active Web Dashboard.
    """
    servers: list[asyncio.Server] = []
    listen_port = 3001 if "3000" in target_base else 3000

    async def _handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            line = await reader.readline()
            parts = line.decode("utf-8", errors="ignore").split()
            path = parts[1] if len(parts) > 1 else "/"
            while True:
                h = await reader.readline()
                if not h or h == b"\r\n":
                    break

            import html
            import json
            import secrets

            dest_base = target_base.rstrip("/")
            dest_url = f"{dest_base}{path}"
            safe_dest_url_html = html.escape(dest_url, quote=True)
            safe_dest_base_js = json.dumps(dest_base).replace("</", "<\\/")
            csp_nonce = secrets.token_urlsafe(16)
            html_body = (
                "<!DOCTYPE html>\n"
                "<html>\n"
                "<head>\n"
                '  <meta charset="utf-8">\n'
                "  <title>Redirecting to ORION...</title>\n"
                "</head>\n"
                '<body style="background:#121212;color:#eee;font-family:sans-serif;text-align:center;padding:50px;">\n'
                "  <h2>Redirecting to ORION Web Dashboard...</h2>\n"
                f'  <p>Connecting to {safe_dest_url_html}... If you are not redirected, <a id="destLink" style="color:#4CAF74;" href="{safe_dest_url_html}">click here</a>.</p>\n'
                f'  <script nonce="{csp_nonce}">\n'
                f"    var destBase = {safe_dest_base_js};\n"
                '    var target = destBase + window.location.pathname + window.location.search + window.location.hash;\n'
                '    var link = document.getElementById("destLink");\n'
                "    if (link) link.href = target;\n"
                "    window.location.replace(target);\n"
                "  </script>\n"
                "</body>\n"
                "</html>"
            )
            html_bytes = html_body.encode("utf-8")
            response = (
                f"HTTP/1.1 200 OK\r\n"
                f"Content-Type: text/html; charset=utf-8\r\n"
                f"Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; script-src 'nonce-{csp_nonce}'; base-uri 'none'; form-action 'none'\r\n"
                f"Content-Length: {len(html_bytes)}\r\n"
                f"Connection: close\r\n"
                f"\r\n"
            ).encode("utf-8") + html_bytes
            writer.write(response)
            await writer.drain()
        except Exception:
            pass
        finally:
            writer.close()
            with suppress(Exception):
                await writer.wait_closed()

    for host in ("127.0.0.1", "::1"):
        try:
            srv = await asyncio.start_server(_handle, host, listen_port)
            servers.append(srv)
        except Exception:
            pass

    return servers


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Startup and shutdown lifecycle."""
    configure_logging()
    settings = get_settings()
    forwarders: list[asyncio.Server] = []
    if settings.app_env in ("development", "test"):
        # Auto-create tables in local/test mode
        with suppress(Exception):
            await init_db()
        # The background app has no dashboard of its own; the OAuth redirect forwarder
        # would only occupy a web port and make launchers think the dashboard is running.
        if settings.app_env == "development" and not settings.embedded_worker:
            forwarders = await _start_port_forwarder(settings.web_base_url)
    embedded_worker = None
    if settings.embedded_worker:
        from orion_worker.embedded import EmbeddedWorker

        embedded_worker = EmbeddedWorker()
        await embedded_worker.start()
    try:
        yield
    finally:
        if embedded_worker is not None:
            await embedded_worker.stop()
        for forwarder in forwarders:
            forwarder.close()
            with suppress(Exception):
                await forwarder.wait_closed()


def create_app() -> FastAPI:
    """Builds and configures the FastAPI application instance."""
    settings = get_settings()
    app = FastAPI(
        title="ORION API",
        version="0.2.0",
        description="Orchestrated Repository Intelligence & Operations Network Control Plane",
        lifespan=lifespan,
    )

    # Middleware
    app.add_middleware(CorrelationIdMiddleware)
    app.add_middleware(CSRFMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_origin_regex=(
            r"^https?://(localhost|127\.0\.0\.1)(:[0-9]+)?$"
            if settings.app_env in ("development", "test")
            else None
        ),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "X-Request-ID", "X-Trace-ID", "X-CSRF-Token"],
    )

    # Mount routers
    app.include_router(health_router)
    app.include_router(auth_router, include_in_schema=False)
    app.include_router(auth_router, prefix="/api/v1")
    app.include_router(github_auth_router)
    app.include_router(github_setup_router)
    app.include_router(ci_runs_router)
    app.include_router(repos_router)
    app.include_router(webhooks_router)  # Mounted at /webhooks/github
    app.include_router(tasks_router)
    app.include_router(approvals_router)
    app.include_router(policies_router)
    app.include_router(security_router)
    app.include_router(sessions_router)
    app.include_router(settings_router)
    app.include_router(workspaces_router)
    app.include_router(models_router)

    return app


app = create_app()
