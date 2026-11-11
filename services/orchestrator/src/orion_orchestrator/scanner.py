"""Deterministic-first scanner orchestrator with grouped findings (Deliverable 6.4)."""

import hashlib
import logging
from pathlib import Path
from typing import Any

from orion_api.logging import SECRET_PATTERNS, redact_string
from orion_contracts.policy import RepoPolicySpec

logger = logging.getLogger(__name__)


class DeterministicScanner:
    """Orchestrates deterministic static analysis, secret detection, and prohibited path validation."""

    def scan_directory(
        self,
        directory: Path,
        policy: RepoPolicySpec | None = None,
    ) -> list[dict[str, Any]]:
        """Scans directory files for secrets, prohibited paths, and security violations."""
        findings: list[dict[str, Any]] = []
        if not directory.exists():
            return findings

        prohibited_patterns = (
            policy.prohibited_paths if policy else [".github/workflows/**", "secrets/**", ".env*"]
        )

        for file_path in directory.rglob("*"):
            if not file_path.is_file():
                continue

            rel_path = str(file_path.relative_to(directory)).replace("\\", "/")

            # Skip caches, git, and virtual environments
            ignored_dirs = {
                ".git",
                ".venv",
                "node_modules",
                "__pycache__",
                ".mypy_cache",
                ".pytest_cache",
                ".next",
                ".turbo",
                "dist",
                "build",
            }
            if any(part in ignored_dirs for part in file_path.parts):
                continue

            # Check 1: Prohibited Path Enforcement
            for pattern in prohibited_patterns:
                clean_p = pattern.replace("/**", "").replace("*", "")
                if clean_p and clean_p in rel_path:
                    fp = hashlib.sha256(f"prohibited:{rel_path}".encode("utf-8")).hexdigest()[:16]
                    findings.append(
                        {
                            "rule_id": "ORION_SEC_PROHIBITED_PATH",
                            "file_path": rel_path,
                            "line": 1,
                            "fingerprint": fp,
                            "severity": "high",
                            "description": f"File touches prohibited path policy pattern '{pattern}'",
                            "evidence": rel_path,
                        }
                    )

            # Check 2: Secret Scanning on file contents
            try:
                content = file_path.read_text(encoding="utf-8", errors="replace")
                for line_idx, line in enumerate(content.splitlines(), start=1):
                    for pat in SECRET_PATTERNS:
                        match = pat.search(line)
                        if match:
                            raw_val = match.group(0)
                            fp = hashlib.sha256(
                                f"secret:{rel_path}:{line_idx}:{raw_val}".encode("utf-8")
                            ).hexdigest()[:16]
                            findings.append(
                                {
                                    "rule_id": "ORION_SEC_EXPOSED_SECRET",
                                    "file_path": rel_path,
                                    "line": line_idx,
                                    "fingerprint": fp,
                                    "severity": "critical",
                                    "description": "Exposed credential or sensitive API key pattern detected",
                                    "evidence": redact_string(line.strip()),  # MASKED!
                                }
                            )
            except Exception as e:
                logger.debug("Failed reading file for secret scan", extra={"path": rel_path, "error": str(e)})

        # Group and deduplicate findings by fingerprint
        unique_findings: dict[str, dict[str, Any]] = {}
        for f in findings:
            fp = f["fingerprint"]
            if fp not in unique_findings:
                unique_findings[fp] = f

        return list(unique_findings.values())
