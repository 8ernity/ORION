"""Unit tests for Phase 1 security boundaries and negative authorization cases."""

from pathlib import Path
from unittest.mock import MagicMock

import pytest
from orion_contracts.policy import RepoPolicySpec
from orion_orchestrator.agent_runtime import AgentExecutionRuntime
from orion_worker.sandbox import LocalIsolatedSandboxAdapter


@pytest.mark.asyncio
async def test_sandbox_path_traversal_rejection(tmp_path: Path) -> None:
    """Verifies that relative path traversal escaping sandbox root raises PermissionError."""
    adapter = LocalIsolatedSandboxAdapter(base_dir=tmp_path)
    sbx_id = await adapter.create("test-run-1", "test-img", {})

    with pytest.raises(PermissionError, match="Path traversal detected"):
        adapter._resolve_safe_path(sbx_id, "../../../etc/passwd")

    with pytest.raises(PermissionError, match="Path traversal detected"):
        adapter._resolve_safe_path(sbx_id, "..\\..\\windows\\system32")


@pytest.mark.asyncio
async def test_agent_runtime_plan_only_mode_blocks_mutations() -> None:
    """Verifies that session mode 'plan_only' blocks write_file and terminal_exec."""
    mock_sandbox = MagicMock()
    runtime = AgentExecutionRuntime(sandbox_service=mock_sandbox)

    # Attempt write_file in plan_only mode
    out, meta = await runtime.execute_tool(
        sandbox_id="sbx-123",
        tool_name="write_file",
        args={"path": "src/app.py", "content": "print('hello')"},
        execution_mode="plan_only",
    )
    assert meta["status"] == "blocked"
    assert meta["error"] == "ExecutionModeProhibited"
    assert "plan_only" in out

    # Attempt terminal_exec in plan_only mode
    out, meta = await runtime.execute_tool(
        sandbox_id="sbx-123",
        tool_name="terminal_exec",
        args={"command": "rm -rf /"},
        execution_mode="plan_only",
    )
    assert meta["status"] == "blocked"
    assert meta["error"] == "ExecutionModeProhibited"


@pytest.mark.asyncio
async def test_agent_runtime_code_review_mode_blocks_write_file() -> None:
    """Verifies that session mode 'code_review' blocks file writes."""
    mock_sandbox = MagicMock()
    runtime = AgentExecutionRuntime(sandbox_service=mock_sandbox)

    out, meta = await runtime.execute_tool(
        sandbox_id="sbx-123",
        tool_name="write_file",
        args={"path": "src/app.py", "content": "print('hello')"},
        execution_mode="code_review",
    )
    assert meta["status"] == "blocked"
    assert meta["error"] == "ExecutionModeProhibited"
    assert "code_review" in out


@pytest.mark.asyncio
async def test_agent_runtime_blocks_prohibited_paths() -> None:
    """Verifies that modifying prohibited paths like .github/workflows or .env is blocked."""
    mock_sandbox = MagicMock()
    runtime = AgentExecutionRuntime(sandbox_service=mock_sandbox)

    policy = RepoPolicySpec(prohibited_paths=[".github/workflows/**", ".env*", "secrets/**"])

    # Attempt to write to github workflow
    out, meta = await runtime.execute_tool(
        sandbox_id="sbx-123",
        tool_name="write_file",
        args={"path": ".github/workflows/deploy.yml", "content": "bad"},
        execution_mode="autonomous",
        policy=policy,
    )
    assert meta["status"] == "blocked"
    assert meta["error"] == "ProhibitedPath"

    # Attempt to write to .env
    out2, meta2 = await runtime.execute_tool(
        sandbox_id="sbx-123",
        tool_name="write_file",
        args={"path": ".env.production", "content": "KEY=val"},
        execution_mode="autonomous",
        policy=policy,
    )
    assert meta2["status"] == "blocked"
    assert meta2["error"] == "ProhibitedPath"
