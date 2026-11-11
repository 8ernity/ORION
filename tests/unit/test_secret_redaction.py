"""Unit tests verifying secret redaction and canary masking (Deliverable P0-04)."""

import json
import logging
from io import StringIO

from orion_api.logging import RedactingJSONFormatter, redact_data, redact_string


def test_redact_github_tokens() -> None:
    """Ensures GitHub personal and App tokens are masked."""
    raw = "Cloning with token ghp_123456789012345678901234567890123456 on repo"
    redacted = redact_string(raw)
    assert "ghp_" not in redacted
    assert "[REDACTED]" in redacted


def test_redact_model_api_keys() -> None:
    """Ensures OpenAI and Anthropic format API keys are masked."""
    raw_openai = "Connecting with sk-abcdefghijklmnopqrstuvwxyz012345"
    raw_anthropic = "Connecting with sk-ant-abcdefghijklmnopqrstuvwxyz012345"

    assert "sk-abcdef" not in redact_string(raw_openai)
    assert "sk-ant-abcdef" not in redact_string(raw_anthropic)


def test_redact_aws_access_keys() -> None:
    """Ensures AWS AKIA key IDs are masked."""
    raw = "AWS key is AKIAIOSFODNN7EXAMPLE"
    redacted = redact_string(raw)
    assert "AKIAIOSFODNN7EXAMPLE" not in redacted
    assert "[REDACTED]" in redacted


def test_redact_private_key_pem() -> None:
    """Ensures PEM encoded private keys are completely masked."""
    pem = "-----BEGIN RSA PRIVATE KEY-----\nMIIEowIBAAKCAQEA04qL\n-----END RSA PRIVATE KEY-----"
    redacted = redact_string(pem)
    assert "MIIEowIBAAKCAQEA04qL" not in redacted
    assert "[REDACTED]" in redacted


def test_redact_seeded_test_canaries() -> None:
    """Ensures seeded canaries (ORION_TEST_CANARY_*) are masked."""
    canary = "Leaking ORION_TEST_CANARY_987654321_SUPER_SECRET into output"
    redacted = redact_string(canary)
    assert "ORION_TEST_CANARY_987654321_SUPER_SECRET" not in redacted
    assert "[REDACTED]" in redacted


def test_recursive_redact_data() -> None:
    """Ensures nested dictionaries and lists are recursively scrubbed."""
    data = {
        "user": "developer",
        "env": {
            "SECRET_KEY": "ORION_TEST_CANARY_ENV_CANARY",
            "TOKENS": ["ghs_123456789012345678901234567890123456", "safe_value"],
        },
    }
    redacted = redact_data(data)
    assert redacted["env"]["SECRET_KEY"] == "[REDACTED]"
    assert redacted["env"]["TOKENS"][0] == "[REDACTED]"
    assert redacted["env"]["TOKENS"][1] == "safe_value"


def test_json_formatter_masks_canaries() -> None:
    """Verifies RedactingJSONFormatter produces valid JSON with zero canaries in message or extra."""
    logger = logging.getLogger("test_canary_logger")
    logger.setLevel(logging.INFO)

    stream = StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(RedactingJSONFormatter())
    logger.addHandler(handler)

    canary = "ORION_TEST_CANARY_AUDIT_LOG_CANARY"
    logger.info("Executing task with canary: %s", canary, extra={"secret_token": canary})

    log_output = stream.getvalue()
    assert canary not in log_output
    assert "[REDACTED]" in log_output

    parsed = json.loads(log_output)
    assert parsed["level"] == "INFO"
    assert canary not in parsed["message"]
    assert parsed["extra"]["secret_token"] == "[REDACTED]"
