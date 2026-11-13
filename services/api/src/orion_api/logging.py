"""Structured logging and secret redaction engine meeting P0-04 requirements."""

import contextvars
import json
import logging
import re
from typing import Any

# Context variables for request tracing
request_id_ctx: contextvars.ContextVar[str | None] = contextvars.ContextVar("request_id", default=None)
trace_id_ctx: contextvars.ContextVar[str | None] = contextvars.ContextVar("trace_id", default=None)
workspace_id_ctx: contextvars.ContextVar[str | None] = contextvars.ContextVar("workspace_id", default=None)
repo_id_ctx: contextvars.ContextVar[str | None] = contextvars.ContextVar("repo_id", default=None)
task_id_ctx: contextvars.ContextVar[str | None] = contextvars.ContextVar("task_id", default=None)
run_id_ctx: contextvars.ContextVar[str | None] = contextvars.ContextVar("run_id", default=None)

# Regular expressions for known sensitive credential patterns
SECRET_PATTERNS = [
    # GitHub App & Personal Tokens
    re.compile(r"(ghp_[A-Za-z0-9]{36,})", re.IGNORECASE),
    re.compile(r"(ghs_[A-Za-z0-9]{36,})", re.IGNORECASE),
    re.compile(r"(gho_[A-Za-z0-9]{36,})", re.IGNORECASE),
    re.compile(r"(ghu_[A-Za-z0-9]{36,})", re.IGNORECASE),
    re.compile(r"(github_pat_[A-Za-z0-9_]{20,})", re.IGNORECASE),
    # Common Model Provider API Keys
    re.compile(r"(sk-ant-[A-Za-z0-9_\-]{20,})", re.IGNORECASE),
    re.compile(r"(sk-[A-Za-z0-9_\-]{20,})", re.IGNORECASE),
    re.compile(r"(gsk_[A-Za-z0-9_\-]{20,})", re.IGNORECASE),
    re.compile(r"(AIza[0-9A-Za-z\-_]{20,})"),
    # Cloud Provider Keys
    re.compile(r"(AKIA[0-9A-Z]{16})"),
    # Generic Bearer Tokens
    re.compile(r"(Bearer\s+)[A-Za-z0-9\-_\.=]{16,}", re.IGNORECASE),
    # Private Key PEM blocks
    re.compile(r"(-----BEGIN [A-Z\s]+ PRIVATE KEY-----[\s\S]+?-----END [A-Z\s]+ PRIVATE KEY-----)"),
    # Seeded Test Canaries
    re.compile(r"(ORION_TEST_CANARY_[A-Za-z0-9_]+)"),
    # Standard password/secret key-value patterns
    re.compile(
        r'((?:password|secret|token|api_key|private_key|auth_token)\s*[:=]\s*["\']?)([^"\'\s,]+)',
        re.IGNORECASE,
    ),
]


def redact_string(value: str) -> str:
    """Applies regex redaction masks to a string."""
    redacted = value
    for pattern in SECRET_PATTERNS:
        # If pattern has multiple groups (e.g. key=value or Bearer token)
        if pattern.groups == 2:
            redacted = pattern.sub(r"\1[REDACTED]", redacted)
        else:
            redacted = pattern.sub("[REDACTED]", redacted)
    return redacted


def redact_data(obj: Any) -> Any:
    """Recursively walks and redacts strings within dictionaries, lists, and primitives."""
    if isinstance(obj, str):
        return redact_string(obj)
    if isinstance(obj, dict):
        return {k: redact_data(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [redact_data(item) for item in obj]
    if isinstance(obj, tuple):
        return tuple(redact_data(item) for item in obj)
    if isinstance(obj, set):
        return {redact_data(item) for item in obj}
    return obj


class RedactingJSONFormatter(logging.Formatter):
    """Custom JSON log formatter that redacts secrets and enriches with trace context."""

    def format(self, record: logging.LogRecord) -> str:
        log_payload: dict[str, Any] = {
            "timestamp": self.formatTime(record, self.datefmt),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_string(record.getMessage()),
            "request_id": request_id_ctx.get(),
            "trace_id": trace_id_ctx.get(),
            "workspace_id": workspace_id_ctx.get(),
            "repo_id": repo_id_ctx.get(),
            "task_id": task_id_ctx.get(),
            "run_id": run_id_ctx.get(),
        }

        # Include exception info if available
        if record.exc_info:
            log_payload["exception"] = redact_string(self.formatException(record.exc_info))

        # Include extra dictionary fields
        extra_fields = {
            k: v
            for k, v in record.__dict__.items()
            if k
            not in {
                "args",
                "asctime",
                "created",
                "exc_info",
                "exc_text",
                "filename",
                "funcName",
                "id",
                "levelname",
                "levelno",
                "lineno",
                "module",
                "msecs",
                "msg",
                "name",
                "pathname",
                "process",
                "processName",
                "relativeCreated",
                "stack_info",
                "thread",
                "threadName",
            }
        }
        if extra_fields:
            log_payload["extra"] = redact_data(extra_fields)

        return json.dumps(log_payload)


def configure_logging(level: int = logging.INFO) -> None:
    """Configures root logger with RedactingJSONFormatter."""
    root_logger = logging.getLogger()
    root_logger.setLevel(level)

    # Remove existing handlers
    for handler in list(root_logger.handlers):
        root_logger.removeHandler(handler)

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(RedactingJSONFormatter())
    root_logger.addHandler(stream_handler)
