#!/usr/bin/env python3
"""Cross-platform development runner for ORION (equivalent to Makefile targets)."""

import subprocess
import sys


def run_cmd(cmd: list[str], cwd: str | None = None) -> None:
    print(f"==> Running: {' '.join(cmd)}")
    result = subprocess.run(cmd, cwd=cwd, shell=sys.platform == "win32")
    if result.returncode != 0:
        print(f"Error: command failed with exit code {result.returncode}")
        sys.exit(result.returncode)


def lint() -> None:
    print("Running linters...")
    run_cmd(["uv", "run", "ruff", "check", "."])
    run_cmd(["uv", "run", "ruff", "format", "--check", "."])


def typecheck() -> None:
    print("Running typecheckers...")
    run_cmd(["uv", "run", "mypy", "packages", "services", "scripts", "tests"])
    run_cmd(["npm", "run", "typecheck"], cwd="apps/web")


def test() -> None:
    print("Running pytest test suite...")
    run_cmd(["uv", "run", "pytest", "-v"])


def openapi() -> None:
    print("Exporting OpenAPI contract...")
    run_cmd(["uv", "run", "python", "scripts/export_openapi.py"])


def check_all() -> None:
    lint()
    typecheck()
    test()
    print("\n[SUCCESS] All lint, typecheck, and test checks passed!")


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else "check"
    targets = {
        "lint": lint,
        "typecheck": typecheck,
        "test": test,
        "openapi": openapi,
        "check": check_all,
    }
    if target not in targets:
        print(f"Unknown target: {target}. Available: {', '.join(targets.keys())}")
        sys.exit(1)
    targets[target]()
