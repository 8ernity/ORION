"""Shared, evidence-oriented helpers for workflow specialists.

These helpers exist so every specialist applies the same rules: verification
commands must come from the repository (or an explicit ingestion payload), and
repairs may never target protected paths.
"""

from __future__ import annotations

import re
import sys

from orion_worker.sandbox import SandboxAdapter

# Check that GitHub Actions runs on the draft PR when ORION_REPAIR_VERIFICATION=github_actions.
CI_PENDING_CHECK = "ci_regression"

PROHIBITED_PATCH_PREFIXES = (
    ".github/workflows/",
    ".github/CODEOWNERS",
    "secrets/",
    "infra/prod/",
)


def is_prohibited_patch_path(path: str) -> bool:
    """Returns True when a repair path is traversal-unsafe or policy-prohibited."""
    normalized = path.replace("\\", "/").lstrip("/")
    if not normalized or normalized.startswith("..") or "/../" in normalized:
        return True
    if normalized.startswith(".env"):
        return True
    return any(normalized.startswith(prefix) for prefix in PROHIBITED_PATCH_PREFIXES)


async def read_optional(sandbox: SandboxAdapter, sandbox_id: str, rel_path: str) -> str:
    """Reads a repository file, returning an empty string when it is absent."""
    try:
        return str(await sandbox.collect_artifact(sandbox_id, rel_path))
    except Exception:
        return ""


async def discover_test_command(
    sandbox: SandboxAdapter,
    sandbox_id: str,
    supplied: object,
) -> list[str]:
    """Discovers a genuine verification command from the checked-out repository.

    ``supplied`` is only honoured when it is an explicit argv list or string from
    the ingestion path. Otherwise common project manifests are inspected. When no
    real command can be found an empty list is returned; callers must fail closed
    instead of inventing a no-op command.
    """
    if isinstance(supplied, list) and supplied and all(isinstance(item, str) for item in supplied):
        return supplied
    if isinstance(supplied, str) and supplied.strip():
        return supplied.split()

    pyproject = await read_optional(sandbox, sandbox_id, "pyproject.toml")
    package_json = await read_optional(sandbox, sandbox_id, "package.json")
    setup_cfg = await read_optional(sandbox, sandbox_id, "setup.cfg")
    requirements = await read_optional(sandbox, sandbox_id, "requirements.txt")
    pytest_ini = await read_optional(sandbox, sandbox_id, "pytest.ini")

    if package_json and '"test"' in package_json:
        return ["npm", "test", "--", "--runInBand"]
    if "pytest" in pyproject.lower() or "pytest" in setup_cfg.lower() or pytest_ini.strip():
        return [sys.executable, "-m", "pytest", "-q"]
    if requirements and "pytest" in requirements.lower():
        return [sys.executable, "-m", "pytest", "-q"]
    return []


def replace_requirement(
    manifest_content: str,
    package: str,
    version: str,
) -> str:
    """Pins ``package`` to ``version`` while preserving every other manifest line."""
    normalized_package = package.strip().lower().replace("_", "-")
    replacement = f"{package}=={version}"
    lines = manifest_content.splitlines() if manifest_content else []
    replaced = False
    pattern = re.compile(r"^\s*([A-Za-z0-9_.\-]+)(\[[^\]]*\])?\s*([<>=!~].*)?$")
    for index, line in enumerate(lines):
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("-"):
            continue
        match = pattern.match(line)
        if match and match.group(1).lower().replace("_", "-") == normalized_package:
            lines[index] = replacement
            replaced = True
            break
    if not replaced:
        lines.append(replacement)
    return "\n".join(lines).rstrip() + "\n"
