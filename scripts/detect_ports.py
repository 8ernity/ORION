"""Detect and allocate available ports for ORION API Server and Web Dashboard.

Provides robust multi-port resolution to avoid collisions when other applications
(such as VisiProof AI or Probe) are running on ports 8000 or 3000.
"""

from __future__ import annotations

import contextlib
import json
import socket
import sys
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
WEB_ENV_LOCAL = REPO_ROOT / "apps" / "web" / ".env.local"


def is_port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.8)
        return s.connect_ex(("127.0.0.1", port)) == 0


def is_orion_api(port: int) -> bool:
    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/openapi.json",
            headers={"User-Agent": "ORION-PortCheck"},
        )
        with urllib.request.urlopen(req, timeout=1.5) as resp:
            if resp.status == 200:
                data = json.loads(resp.read().decode("utf-8", errors="ignore"))
                paths = data.get("paths", {})
                required_routes = {
                    "/api/v1/auth/me": "get",
                    "/api/v1/github/health": "get",
                    "/api/v1/security/monitoring/status": "get",
                    "/api/v1/sessions": "post",
                }
                return data.get("info", {}).get("title") == "ORION API" and all(
                    method in paths.get(route, {}) for route, method in required_routes.items()
                )
    except Exception:
        pass
    return False


def is_orion_web(port: int) -> bool:
    for host in ("127.0.0.1", "localhost"):
        try:
            req = urllib.request.Request(
                f"http://{host}:{port}",
                headers={"User-Agent": "ORION-PortCheck"},
            )
            with urllib.request.urlopen(req, timeout=4.0) as resp:
                content = resp.read().decode("utf-8", errors="ignore")
                if "ORION" in content or "orion-web" in content or "Orchestrated Repository" in content:
                    return True
        except Exception:
            pass
    return False


def resolve_api_port() -> tuple[int, str]:
    """Resolve API port.

    Returns (port, status) where status is 'active' (ORION API already running)
    or 'launch' (free port to start ORION API).
    """
    # 1. Check if ORION API is already running on candidate ports
    for p in (8000, 8001, 8002):
        if is_port_in_use(p) and is_orion_api(p):
            return p, "active"

    # 2. Check if default port 8000 is completely free
    if not is_port_in_use(8000):
        return 8000, "launch"

    # 3. Port 8000 is occupied by foreign app; find lowest free fallback port
    for p in range(8001, 8020):
        if not is_port_in_use(p):
            return p, "launch"

    return 8001, "launch"


def resolve_web_port() -> tuple[int, str]:
    """Resolve Web port.

    Returns (port, status) where status is 'active' or 'launch' or 'conflict'.
    """
    # 1. Check if ORION Web is already running on candidate ports
    for p in (3000, 3001, 3002):
        if is_port_in_use(p) and is_orion_web(p):
            return p, "active"

    # 2. Check if default port 3000 is completely free
    if not is_port_in_use(3000):
        return 3000, "launch"

    # 3. Port 3000 is occupied by foreign app; find lowest free fallback port
    for p in range(3001, 3020):
        if not is_port_in_use(p):
            return p, "conflict"

    return 3001, "conflict"


def sync_web_env_local(api_port: int) -> None:
    """Ensure apps/web/.env.local points to the active API port."""
    api_url = f"http://127.0.0.1:{api_port}"
    lines: list[str] = []
    if WEB_ENV_LOCAL.exists():
        try:
            lines = WEB_ENV_LOCAL.read_text(encoding="utf-8").splitlines()
        except Exception:
            lines = []

    # Preserve existing configuration like Supabase keys, removing old API overrides
    filtered = [
        line
        for line in lines
        if not line.startswith("NEXT_PUBLIC_API_BASE_URL=")
        and not line.startswith("BACKEND_INTERNAL_URL=")
    ]

    filtered.append(f"NEXT_PUBLIC_API_BASE_URL={api_url}")
    filtered.append(f"BACKEND_INTERNAL_URL={api_url}")

    WEB_ENV_LOCAL.parent.mkdir(parents=True, exist_ok=True)
    WEB_ENV_LOCAL.write_text("\n".join(filtered) + "\n", encoding="utf-8")


def main() -> None:
    api_port, api_status = resolve_api_port()
    web_port, web_status = resolve_web_port()

    # Synchronize web environment config
    with contextlib.suppress(Exception):
        sync_web_env_local(api_port)

    if "--api-only" in sys.argv:
        print(f"{api_port}:{api_status}")
    elif "--web-only" in sys.argv:
        print(f"{web_port}:{web_status}")
    else:
        print(f"{api_port}:{api_status}:{web_port}:{web_status}")


if __name__ == "__main__":
    main()
