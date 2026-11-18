"""ORION Auth Package."""

from orion_api.auth.dependencies import (
    ROLE_HIERARCHY,
    get_current_user,
    get_current_user_optional,
    has_sufficient_role,
    require_role,
    verify_csrf_middleware,
)
from orion_api.auth.session import (
    generate_csrf_token,
    sign_token,
    verify_csrf_token,
    verify_token,
)

__all__ = [
    "sign_token",
    "verify_token",
    "generate_csrf_token",
    "verify_csrf_token",
    "get_current_user",
    "get_current_user_optional",
    "require_role",
    "has_sufficient_role",
    "verify_csrf_middleware",
    "ROLE_HIERARCHY",
]
