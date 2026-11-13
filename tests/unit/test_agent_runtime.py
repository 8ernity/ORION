"""Unit tests for AgentExecutionRuntime and tool execution."""

from pathlib import Path
from typing import Any

import pytest
from orion_orchestrator.agent_runtime import AgentExecutionRuntime
from orion_orchestrator.providers.base import ModelResponse, ToolCall
from orion_orchestrator.providers.registry import ProviderRegistry


@pytest.mark.asyncio
async def test_agent_runtime_tool_execution(tmp_path: Path) -> None:
    """Test all sandbox tools through the agent runtime."""
    runtime = AgentExecutionRuntime()
    session_id = f"test-sess-{tmp_path.name}"
    sandbox_id = await runtime.sandbox_service.ensure_session_sandbox(session_id)

    # 1. write_file
    out, meta = await runtime.execute_tool(
        sandbox_id,
        "write_file",
        {"path": "hello.py", "content": "def greet():\n    return 'Hello ORION'\n"},
    )
    assert meta["status"] == "ok"
    assert "Successfully wrote" in out

    # 2. read_file
    out, meta = await runtime.execute_tool(sandbox_id, "read_file", {"path": "hello.py"})
    assert meta["status"] == "ok"
    assert "Hello ORION" in out

    # 3. search_code
    out, meta = await runtime.execute_tool(sandbox_id, "search_code", {"query": "Hello ORION"})
    assert meta["status"] == "ok"
    assert "hello.py:2" in out

    # 4. list_directory
    out, meta = await runtime.execute_tool(sandbox_id, "list_directory", {"path": "."})
    assert meta["status"] == "ok"
    assert "hello.py" in out

    # 5. git_diff
    out, meta = await runtime.execute_tool(sandbox_id, "git_diff", {})
    assert meta["status"] == "ok"


@pytest.mark.asyncio
async def test_agent_multi_turn_reasoning_loop() -> None:
    """Test multi-turn reasoning loop: Model calls write_file -> then finishes."""
    registry = ProviderRegistry()

    turn_counter = 0

    class MockMultiTurnAdapter:
        name = "mock_model"

        async def complete(self, **kwargs: Any) -> Any:
            nonlocal turn_counter
            turn_counter += 1
            if turn_counter == 1:
                # Turn 1: Model issues tool call to write fix
                return ModelResponse(
                    content="Writing bugfix into math_utils.py",
                    tool_calls=[
                        ToolCall(
                            id="tc_1",
                            name="write_file",
                            arguments={"path": "math_utils.py", "content": "def add(a, b): return a + b\n"},
                        )
                    ],
                    provider="mock_model",
                    model="mock-v1",
                    input_tokens=100,
                    output_tokens=50,
                )
            else:
                # Turn 2: Model finishes with conclusion
                return ModelResponse(
                    content="Fix applied and verified successfully.",
                    tool_calls=[],
                    provider="mock_model",
                    model="mock-v1",
                    input_tokens=150,
                    output_tokens=40,
                )

        def discover_models(self) -> list[str]:
            return ["mock-v1"]

    registry.register(MockMultiTurnAdapter())  # type: ignore[arg-type]

    runtime = AgentExecutionRuntime(registry=registry)

    # Override provider resolution for offline test
    runtime._has_active_provider_keys = lambda: True  # type: ignore[method-assign]

    def mock_resolve(
        model_spec: str, explicit_provider: str | None = None
    ) -> tuple[str, str, list[tuple[str, str]]]:
        return ("mock_model", "mock-v1", [])

    runtime._resolve_provider_and_model = mock_resolve  # type: ignore[method-assign]

    result = await runtime.run_turn(
        session_id="multi-turn-test",
        user_prompt="Fix the addition bug",
        model="mock-v1",
    )

    assert result.turns_executed == 2
    assert "Fix applied and verified successfully." in result.content
    assert len(result.tool_calls) == 1
    assert result.tool_calls[0]["tool"] == "write_file"
    assert result.input_tokens == 250
