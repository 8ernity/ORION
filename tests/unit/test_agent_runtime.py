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


@pytest.mark.asyncio
async def test_pseudo_action_stripped_and_retried_and_history_cleaned() -> None:
    """Pseudo '[Action: ...]' text is stripped from history and nudged once if returned alone."""
    from orion_orchestrator.providers.base import ModelResponse
    from orion_orchestrator.providers.registry import ProviderRegistry

    registry = ProviderRegistry()
    seen_histories: list[list[dict[str, Any]]] = []

    class PseudoActionAdapter:
        name = "mock_model"

        async def complete(self, **kwargs: Any) -> ModelResponse:
            msgs = kwargs.get("messages", [])
            seen_histories.append(msgs)
            if len(seen_histories) == 1:
                return ModelResponse(
                    content='[Action: github_read_file({"path": "README.md"})]',
                    tool_calls=[],
                    provider="mock_model",
                    model="mock-v1",
                )
            return ModelResponse(
                content="Hey! I checked the repository—how can I help next?",
                tool_calls=[],
                provider="mock_model",
                model="mock-v1",
            )

        def discover_models(self) -> list[str]:
            return ["mock-v1"]

    registry.register(PseudoActionAdapter())  # type: ignore[arg-type]
    runtime = AgentExecutionRuntime(registry=registry)
    runtime._has_active_provider_keys = lambda: True  # type: ignore[method-assign]
    runtime._resolve_provider_and_model = lambda *_a: ("mock_model", "mock-v1", [])  # type: ignore[method-assign]

    res = await runtime.run_turn(
        session_id="pseudo-action-test",
        user_prompt="Hello",
        history=[
            {"role": "assistant", "content": '[Action: github_read_file({"path": "x.py"})]'},
        ],
        model="mock-v1",
    )

    assert not any(
        "[Action:" in str(m.get("content", ""))
        for m in seen_histories[0]
        if m.get("role") != "system"
    )
    assert res.turns_executed == 2
    assert "Hey! I checked the repository" in res.content


@pytest.mark.asyncio
async def test_sticky_fallback_pins_working_model_across_turns() -> None:
    """Once Turn 1 falls back to a working model, Turn 2+ skips the failed primary model."""
    from orion_orchestrator.providers.base import ErrorCategory, ModelProviderError, ModelResponse, ToolCall
    from orion_orchestrator.providers.registry import ProviderRegistry

    registry = ProviderRegistry()
    seen_calls: list[str] = []

    class StickyAdapter:
        name = "gemini"

        async def complete(self, **kwargs: Any) -> ModelResponse:
            model = str(kwargs.get("model"))
            seen_calls.append(model)
            if model == "slow-model":
                raise ModelProviderError(
                    "Timed out",
                    category=ErrorCategory.NETWORK_TIMEOUT,
                    retryable=True,
                    cooldown_seconds=5.0,
                )
            if len([c for c in seen_calls if c == "fast-model"]) == 1:
                return ModelResponse(
                    content="",
                    tool_calls=[ToolCall(id="t1", name="list_directory", arguments={"path": "."})],
                    provider="gemini",
                    model="fast-model",
                )
            return ModelResponse(
                content="Completed cleanly using fast-model.",
                tool_calls=[],
                provider="gemini",
                model="fast-model",
            )

        def discover_models(self) -> list[str]:
            return ["slow-model", "fast-model"]

    registry.register(StickyAdapter())  # type: ignore[arg-type]
    runtime = AgentExecutionRuntime(registry=registry)
    runtime._has_active_provider_keys = lambda: True  # type: ignore[method-assign]
    runtime._resolve_provider_and_model = lambda *_a: ("gemini", "slow-model", [("gemini", "fast-model")])  # type: ignore[method-assign]

    res = await runtime.run_turn(session_id="sticky-fb", user_prompt="List workspace files", model="slow-model")

    assert res.model_used == "fast-model"
    assert seen_calls == ["slow-model", "fast-model", "fast-model"]
    assert "Completed cleanly" in res.content


def test_workflow_exclusion_and_history_sanitization(tmp_path: Path) -> None:
    from orion_orchestrator.agent_runtime import _EXCLUDE_WORKFLOWS_RE, _sanitize_history_assistant
    from orion_worker.security_scanner import SecurityScanningEngine

    assert _EXCLUDE_WORKFLOWS_RE.search(
        "Fix the application code or dependency vulnerabilities (without editing .github/workflows/) and create a Draft PR."
    )
    assert _EXCLUDE_WORKFLOWS_RE.search("ask ORION to fix application/dependency files only")
    assert not _EXCLUDE_WORKFLOWS_RE.search("Fix workflow vulnerabilities in .github/workflows/ci.yml")

    stale = (
        "Checked backend auth.\n\n### **Draft PR Summary**\n- Branch: `orion/fix-pin-gh-actions`\n\n"
        "**Approve & Open Draft PR**"
    )
    sanitized = _sanitize_history_assistant(stale)
    assert "Draft PR Summary" not in sanitized
    assert "Approve & Open Draft PR" not in sanitized
    assert "Checked backend auth." in sanitized

    (tmp_path / "app.py").write_text("x = 1\n", encoding="utf-8")
    cov: dict[str, Any] = {}
    SecurityScanningEngine().scan_directory(
        tmp_path,
        "repo-1",
        coverage=cov,
        run_external_tools=True,
        external_tools={"npm-audit"},
    )
    assert cov["tools"]["pip-audit"]["reason"] == "interactive_chat_fast_mode"
    assert cov["tools"]["semgrep"]["reason"] == "interactive_chat_fast_mode"
    assert cov["tools"]["npm-audit"]["reason"] == "no_package_lockfile"


@pytest.mark.asyncio
async def test_sandbox_collect_git_changes_ignores_node_compile_cache(tmp_path: Path) -> None:
    import subprocess

    from orion_api.services.sandbox_service import SandboxService
    from orion_worker.sandbox import LocalIsolatedSandboxAdapter

    adapter = LocalIsolatedSandboxAdapter(tmp_path / "sbx")
    svc = SandboxService(adapter)
    sbx_id = await svc.ensure_session_sandbox("sess-cache-test")
    root = svc.get_sandbox_root(sbx_id)

    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "orion@example.com"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "ORION"], cwd=root, check=True, capture_output=True)
    (root / "frontend").mkdir(parents=True, exist_ok=True)
    (root / "frontend" / "package-lock.json").write_text('{"version": 1}\n', encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=root, check=True, capture_output=True)

    # Real modification + binary node-compile-cache files in worktree
    (root / "frontend" / "package-lock.json").write_text('{"version": 2}\n', encoding="utf-8")
    cache_dir = root / "frontend" / "node-compile-cache" / "v26"
    cache_dir.mkdir(parents=True, exist_ok=True)
    (cache_dir / "deadbeef").write_bytes(b"\x00\x01\x02\x03")

    changes = await svc.collect_git_changes(sbx_id)
    assert list(changes["changed_files"].keys()) == ["frontend/package-lock.json"]
    assert "node-compile-cache" not in changes["diff"]


@pytest.mark.asyncio
async def test_dependency_prompt_prioritizes_package_json_and_lockfile_timeout_reverts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from orion_api.services.sandbox_service import SandboxService
    from orion_orchestrator.source_inspection import source_candidates
    from orion_worker.sandbox import LocalIsolatedSandboxAdapter

    candidates = source_candidates(
        ["backend/app/core/auth.py", "frontend/package.json"],
        "Fix the application code or dependency vulnerabilities (without editing .github/workflows/) and create a Draft PR.",
        ["backend/app/core/auth.py"],
    )
    assert candidates[0] == "frontend/package.json"

    sbx_svc = SandboxService(LocalIsolatedSandboxAdapter(tmp_path / "sbx"))
    sbx_id = await sbx_svc.ensure_session_sandbox("sess-lockfile-to")
    root = sbx_svc.get_sandbox_root(sbx_id)
    (root / "frontend").mkdir(parents=True, exist_ok=True)
    (root / "frontend" / "package-lock.json").write_text('{"name":"web"}\n', encoding="utf-8")

    monkeypatch.setattr("orion_orchestrator.agent_runtime.shutil.which", lambda name: "/usr/bin/npm" if name == "npm" else None)

    async def fake_timeout_exec(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        return {"exit_code": -1, "stdout": "", "stderr": "Command timed out after 45s", "timed_out": True}

    monkeypatch.setattr(sbx_svc.adapter, "exec", fake_timeout_exec)
    rt = AgentExecutionRuntime(sandbox_service=sbx_svc)
    out, meta = await rt.execute_tool(
        sbx_id, "fix_lockfile_vulnerabilities", {"directory": "frontend"}, allow_lockfile_fixes=True
    )
    assert meta["status"] == "timed_out"
    assert "package.json" in out

    monkeypatch.setenv("ENABLE_MODEL_FALLBACK", "true")
    prov, mod, fallbacks = rt._resolve_provider_and_model("gemini-4-hydrogen")
    assert prov == "gemini"
    assert mod == "gemini-4-hydrogen"
    assert ("gemini", "gemini-3.1-flash-lite") in fallbacks
