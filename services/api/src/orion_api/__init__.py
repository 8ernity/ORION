"""ORION API Service - Control Plane, Webhooks, REST, SSE, and RBAC."""

from typing import Any

from orion_api.config import Settings, get_settings


def __getattr__(name: str) -> Any:
    if name == "create_app":
        from orion_api.main import create_app

        return create_app
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = ["create_app", "Settings", "get_settings"]
