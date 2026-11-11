"""Unit tests for deterministic static and secret scanner (Deliverable 6.4)."""

import tempfile
from pathlib import Path

from orion_contracts.policy import RepoPolicySpec
from orion_orchestrator.scanner import DeterministicScanner


def test_scanner_detects_prohibited_paths() -> None:
    """Verifies that prohibited path policy patterns are flagged."""
    scanner = DeterministicScanner()
    with tempfile.TemporaryDirectory() as tmp_dir:
        root = Path(tmp_dir)
        wf_dir = root / ".github" / "workflows"
        wf_dir.mkdir(parents=True)
        ci_file = wf_dir / "deploy.yml"
        ci_file.write_text("name: Deploy\non: push\n", encoding="utf-8")

        policy = RepoPolicySpec(prohibited_paths=[".github/workflows/**"])
        findings = scanner.scan_directory(root, policy=policy)

        assert len(findings) >= 1
        prohibited_findings = [f for f in findings if f["rule_id"] == "ORION_SEC_PROHIBITED_PATH"]
        assert len(prohibited_findings) == 1
        assert ".github/workflows/deploy.yml" in prohibited_findings[0]["file_path"]


def test_scanner_detects_and_masks_exposed_secrets() -> None:
    """Verifies that credentials matching secret patterns are detected and masked."""
    scanner = DeterministicScanner()
    with tempfile.TemporaryDirectory() as tmp_dir:
        root = Path(tmp_dir)
        secret_file = root / "config.py"
        raw_token = "ghp_SECRETTOKEN123456789012345678901234"
        secret_file.write_text(f"API_KEY = '{raw_token}'\n", encoding="utf-8")

        findings = scanner.scan_directory(root)

        secret_findings = [f for f in findings if f["rule_id"] == "ORION_SEC_EXPOSED_SECRET"]
        assert len(secret_findings) == 1
        finding = secret_findings[0]
        assert finding["severity"] == "critical"
        assert raw_token not in finding["evidence"]  # MASKED!
        assert "[REDACTED]" in finding["evidence"]
        assert finding["fingerprint"] is not None
