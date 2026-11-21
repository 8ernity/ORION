"""Autonomous Engineering Agent Runtime.

Executes a multi-turn LLM reasoning and sandbox tool execution loop
with deterministic verification, tool dispatch, and event tracking.
"""

from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import dataclass, field
from typing import Any

from orion_api.services.sandbox_service import SandboxService, get_sandbox_service

from orion_orchestrator.providers.base import ToolDefinition
from orion_orchestrator.providers.registry import ProviderRegistry, get_provider_registry

logger = logging.getLogger("orion.agent_runtime")

AGENT_TOOLS = [
    ToolDefinition(
        name="read_file",
        description="Read UTF-8 content of a file at the specified relative workspace path.",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Relative path to file, e.g. 'src/app.py'"}
            },
            "required": ["path"],
        },
    ),
    ToolDefinition(
        name="write_file",
        description="Write or overwrite content of a file at the specified workspace path.",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Relative path to file"},
                "content": {"type": "string", "description": "Complete file content to write"},
            },
            "required": ["path", "content"],
        },
    ),
    ToolDefinition(
        name="list_directory",
        description="List files and subdirectories at the given workspace path.",
        parameters={
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Relative directory path (defaults to root '.')",
                    "default": ".",
                }
            },
        },
    ),
    ToolDefinition(
        name="search_code",
        description="Search for a text pattern or symbol across workspace files.",
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Text substring or regex to search"},
                "path": {"type": "string", "description": "Subtree to search in", "default": "."},
            },
            "required": ["query"],
        },
    ),
    ToolDefinition(
        name="terminal_exec",
        description="Execute a shell command inside the isolated sandbox workspace (e.g. test runner, compiler).",
        parameters={
            "type": "object",
            "properties": {
                "command": {"type": "string", "description": "Terminal command line to execute"},
                "timeout_s": {
                    "type": "integer",
                    "description": "Maximum seconds before termination",
                    "default": 60,
                },
            },
            "required": ["command"],
        },
    ),
    ToolDefinition(
        name="git_diff",
        description="Return unified git diff of all modifications made in the sandbox workspace.",
        parameters={"type": "object", "properties": {}},
    ),
    ToolDefinition(
        name="run_verification",
        description="Run official verification test suite (e.g. 'pytest', 'npm test', 'ruff') and return structured pass/fail verdict.",
        parameters={
            "type": "object",
            "properties": {
                "check_name": {
                    "type": "string",
                    "description": "Verification check name, e.g. 'pytest', 'ruff', 'mypy'",
                    "default": "pytest",
                }
            },
        },
    ),
]

SYSTEM_PROMPT = """You are ORION, a world-class Autonomous AI Software Engineer.
You have direct, real-time access to the user's workspace inside an isolated execution sandbox.

You operate iteratively using the following workflow:
1. INVESTIGATE: Read relevant files, list directories, and search for symbols to understand the existing implementation and test suite.
2. HYPOTHESIZE: Formulate a precise diagnosis before changing any files.
3. IMPLEMENT: Modify only the necessary files using write_file. Do not rewrite unrelated files or comments.
4. VERIFY: Run tests using terminal_exec or run_verification to verify that your changes resolve the issue without regressions.
5. REPORT: Conclude with a clear, concise summary of changes made, tests passed, and verification evidence.

CRITICAL RULES:
- Never fabricate test results, execution logs, or git commits. Only claim tests passed if you actually executed them and observed exit code 0.
- When finished, summarize your findings factually.
- The authorized repository files are materialized directly in your sandbox workspace. NEVER ask the user to clone or provide a GitHub URL.
"""


def build_system_prompt(repo_context: dict[str, Any] | None = None) -> str:
    """Builds dynamic system prompt with repository awareness."""
    base = SYSTEM_PROMPT
    if repo_context and repo_context.get("full_name"):
        base += (
            f"\n\nCONNECTED REPOSITORY:\n"
            f"- Repository: {repo_context['full_name']}\n"
            f"- Default Branch: {repo_context.get('default_branch', 'main')}\n"
            f"- Pinned SHA: {repo_context.get('pinned_sha', 'HEAD')}\n\n"
            f"The complete repository source code is materialized and checked out directly in your workspace sandbox. "
            f"DO NOT ask the user to supply a clone URL or paste code. "
            f"Use `list_directory`, `read_file`, and `search_code` to inspect and analyze the project immediately."
        )
    else:
        base += (
            "\n\nNO REPOSITORY SELECTED:\n"
            "No specific repository is selected for this session. Guide the user to choose an authorized repository "
            "from the repository selector dropdown at the top of the interface."
        )
    return base



@dataclass
class AgentTurnResult:
    content: str
    reasoning: str
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    verification: dict[str, Any] | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    turns_executed: int = 0


class AgentExecutionRuntime:
    """Executes multi-turn agent reasoning and tool dispatch in sandbox."""

    def __init__(
        self,
        sandbox_service: SandboxService | None = None,
        registry: ProviderRegistry | None = None,
        max_turns: int = 10,
        allow_env_fallback: bool = True,
    ) -> None:
        self.sandbox_service = sandbox_service or get_sandbox_service()
        self.registry = registry or get_provider_registry()
        self.max_turns = max_turns
        self.allow_env_fallback = allow_env_fallback

    def _resolve_provider_and_model(
        self, model_spec: str, explicit_provider: str | None = None
    ) -> tuple[str, str, list[tuple[str, str]]]:
        """Resolves target provider, model, and automatic fallback candidates."""
        provider = explicit_provider
        target_model = model_spec or ""

        if ":" in target_model and not target_model.startswith("http"):
            parts = target_model.split(":", 1)
            provider = parts[0].strip().lower()
            target_model = parts[1].strip()

        if target_model.startswith("@cf/") or (provider and provider.lower() in ("cf", "cloudflare")):
            provider = "cloudflare"

        if provider:
            provider = provider.lower()
            if not target_model:
                defaults = {
                    "gemini": "gemini-3.1-flash-lite",
                    "groq": "qwen/qwen3.8-27b",
                    "openrouter": "anthropic/claude-3.5-sonnet",
                    "cloudflare": "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
                    "openai": "gpt-4o",
                    "anthropic": "claude-3-5-sonnet-20241022",
                    "deepseek": "deepseek-chat",
                }
                target_model = defaults.get(provider, "gemini-3.1-flash-lite")

            fallbacks: list[tuple[str, str]] = []
            if self.allow_env_fallback and os.getenv("ENABLE_MODEL_FALLBACK", "true").lower() in (
                "true",
                "1",
                "yes",
            ):
                if provider != "groq" and os.getenv("GROQ_API_KEY"):
                    fallbacks.append(("groq", "qwen/qwen3.8-27b"))
                if provider != "gemini" and (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")):
                    fallbacks.append(("gemini", "gemini-3.1-flash-lite"))
                if (
                    provider != "cloudflare"
                    and os.getenv("CLOUDFLARE_API_TOKEN")
                    and os.getenv("CLOUDFLARE_ACCOUNT_ID")
                ):
                    fallbacks.append(("cloudflare", "@cf/meta/llama-3.3-70b-instruct-fp8-fast"))
                if provider != "openrouter" and os.getenv("OPENROUTER_API_KEY"):
                    fallbacks.append(("openrouter", "anthropic/claude-3.5-sonnet"))
            return provider, target_model, fallbacks

        spec = target_model.lower()
        if "gemini" in spec:
            return (
                "gemini",
                target_model,
                [("groq", "qwen/qwen3.8-27b"), ("cloudflare", "@cf/meta/llama-3.3-70b-instruct-fp8-fast")],
            )
        if "groq" in spec or "llama-3.3" in spec or "mixtral" in spec or "qwen" in spec:
            actual_groq = (
                target_model if "qwen" in target_model or "oss" in target_model else "qwen/qwen3.8-27b"
            )
            return (
                "groq",
                actual_groq,
                [("gemini", "gemini-3.1-flash-lite"), ("cloudflare", "@cf/meta/llama-3.3-70b-instruct-fp8-fast")],
            )
        if "/" in target_model and not target_model.startswith("@"):
            return (
                "openrouter",
                target_model,
                [("gemini", "gemini-3.1-flash-lite"), ("groq", "qwen/qwen3.8-27b")],
            )
        if "claude" in spec:
            if os.getenv("OPENROUTER_API_KEY") and not os.getenv("ANTHROPIC_API_KEY"):
                return "openrouter", "anthropic/claude-3.5-sonnet", [("gemini", "gemini-3.1-flash-lite")]
            return (
                "anthropic",
                target_model,
                [("gemini", "gemini-3.1-flash-lite"), ("groq", "qwen/qwen3.8-27b")],
            )
        if "gpt" in spec or "o1" in spec or "o3" in spec:
            if os.getenv("GROQ_API_KEY") and "oss" in spec:
                return "groq", target_model, [("gemini", "gemini-3.1-flash-lite")]
            if os.getenv("OPENROUTER_API_KEY") and not os.getenv("OPENAI_API_KEY"):
                return "openrouter", f"openai/{target_model}", [("gemini", "gemini-3.1-flash-lite")]
            return "openai", target_model, [("groq", "qwen/qwen3.8-27b"), ("gemini", "gemini-3.1-flash-lite")]
        if "deepseek" in spec:
            if os.getenv("OPENROUTER_API_KEY") and not os.getenv("DEEPSEEK_API_KEY"):
                return "openrouter", "deepseek/deepseek-chat", [("gemini", "gemini-3.1-flash-lite")]
            return (
                "deepseek",
                target_model,
                [("groq", "qwen/qwen3.8-27b"), ("gemini", "gemini-3.1-flash-lite")],
            )

        # Default fallback
        if os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"):
            return "gemini", target_model or "gemini-3.1-flash-lite", [("groq", "qwen/qwen3.8-27b")]
        if os.getenv("GROQ_API_KEY"):
            return "groq", target_model or "qwen/qwen3.8-27b", [("gemini", "gemini-3.1-flash-lite")]
        if os.getenv("CLOUDFLARE_API_TOKEN") and os.getenv("CLOUDFLARE_ACCOUNT_ID"):
            return "cloudflare", target_model or "@cf/meta/llama-3.3-70b-instruct-fp8-fast", []
        if os.getenv("OPENROUTER_API_KEY"):
            return "openrouter", target_model or "anthropic/claude-3.5-sonnet", []

        return "gemini", target_model or "gemini-3.1-flash-lite", []

    def _has_active_provider_keys(self) -> bool:
        if not self.allow_env_fallback:
            return bool(self.registry.registered_names())
        return any(
            os.getenv(k)
            for k in (
                "GEMINI_API_KEY",
                "GOOGLE_API_KEY",
                "OPENAI_API_KEY",
                "GROQ_API_KEY",
                "ANTHROPIC_API_KEY",
                "DEEPSEEK_API_KEY",
                "OPENROUTER_API_KEY",
            )
        ) or bool(os.getenv("CLOUDFLARE_API_TOKEN") and os.getenv("CLOUDFLARE_ACCOUNT_ID"))

    async def execute_tool(
        self,
        sandbox_id: str,
        tool_name: str,
        args: dict[str, Any],
        execution_mode: str = "autonomous",
        policy: Any = None,
    ) -> tuple[str, dict[str, Any]]:
        """Dispatches tool execution safely to SandboxService with policy and mode enforcement."""
        start = time.perf_counter()
        meta: dict[str, Any] = {"tool": tool_name, "arguments": args}

        # 1. Server-side Execution Mode Gates
        if execution_mode in ("plan_only", "read_only") and tool_name in (
            "write_file",
            "terminal_exec",
            "run_verification",
        ):
            meta["status"] = "blocked"
            meta["error"] = "ExecutionModeProhibited"
            meta["duration_ms"] = 0
            return (
                f"Execution blocked: session is in '{execution_mode}' mode. Mutations and command execution are prohibited.",
                meta,
            )

        if execution_mode == "code_review" and tool_name == "write_file":
            meta["status"] = "blocked"
            meta["error"] = "ExecutionModeProhibited"
            meta["duration_ms"] = 0
            return (
                "Execution blocked: session is in 'code_review' mode. Direct file edits are prohibited.",
                meta,
            )

        # 2. Repository Policy Prohibited Path Gate
        path = args.get("path", "")
        if tool_name in ("write_file", "read_file") and path:
            from orion_policy.evaluator import matches_any_pattern

            prohibited = (
                policy.prohibited_paths
                if policy and getattr(policy, "prohibited_paths", None)
                else [".github/workflows/**", ".env*", "secrets/**"]
            )
            sensitive_patterns = [".env*", "*id_rsa*", "*private_key*", "*orion.db*"]
            if matches_any_pattern(path, sensitive_patterns) or (
                tool_name == "write_file" and matches_any_pattern(path, prohibited)
            ):
                meta["status"] = "blocked"
                meta["error"] = "ProhibitedPath"
                meta["duration_ms"] = 0
                return (
                    f"Execution blocked: accessing path '{path}' is prohibited by security policy.",
                    meta,
                )

        try:
            if tool_name == "read_file":
                path = args.get("path", "")
                res = await self.sandbox_service.read_file(sandbox_id, path)
                meta["size"] = res.get("size", 0)
                meta["status"] = "ok"
                output = res.get("content", "")

            elif tool_name == "write_file":
                path = args.get("path", "")
                content = args.get("content", "")
                res = await self.sandbox_service.write_file(sandbox_id, path, content)
                meta["status"] = "ok"
                output = f"Successfully wrote {len(content)} bytes to {path}"

            elif tool_name == "list_directory":
                root = self.sandbox_service.get_sandbox_root(sandbox_id)
                target_rel = args.get("path", ".")
                clean_rel = str(target_rel).replace("\\", "/").lstrip("/")
                target_dir = (root / clean_rel).resolve()
                try:
                    target_dir.relative_to(root.resolve())
                except ValueError:
                    meta["status"] = "blocked"
                    meta["error"] = "PathTraversalProhibited"
                    return f"Execution blocked: path '{target_rel}' escapes sandbox root.", meta

                if not target_dir.exists() or not target_dir.is_dir():
                    output = f"Directory not found: {target_rel}"
                    meta["status"] = "error"
                else:
                    items = [
                        f"{p.name}/" if p.is_dir() else p.name
                        for p in sorted(target_dir.iterdir())
                        if p.name not in {".git", "__pycache__", ".venv"}
                    ]
                    output = "\n".join(items) if items else "(empty directory)"
                    meta["status"] = "ok"
                    meta["count"] = len(items)

            elif tool_name == "search_code":
                root = self.sandbox_service.get_sandbox_root(sandbox_id)
                query = args.get("query", "")
                matches: list[str] = []
                for p in root.rglob("*"):
                    if p.is_file() and not any(
                        x in p.parts for x in (".git", "__pycache__", ".venv", "node_modules")
                    ):
                        try:
                            text = p.read_text(encoding="utf-8", errors="ignore")
                            for line_idx, line in enumerate(text.splitlines(), start=1):
                                if query in line:
                                    rel = p.relative_to(root).as_posix()
                                    matches.append(f"{rel}:{line_idx}: {line.strip()}")
                                    if len(matches) >= 50:
                                        break
                        except Exception:
                            continue
                output = "\n".join(matches) if matches else f"No matches found for '{query}'"
                meta["status"] = "ok"
                meta["matches_count"] = len(matches)

            elif tool_name == "terminal_exec":
                command = args.get("command", "")
                timeout = args.get("timeout_s", 60)
                exec_res = await self.sandbox_service.exec_command(sandbox_id, command, timeout_s=timeout)
                exit_code = exec_res.get("exit_code", 0)
                stdout = exec_res.get("stdout", "")
                stderr = exec_res.get("stderr", "")
                output = stdout or stderr or f"(Command exited with code {exit_code})"
                meta["exit_code"] = exit_code
                meta["duration_ms"] = exec_res.get("duration_ms", 0)
                meta["status"] = "ok" if exit_code == 0 else "failed"

            elif tool_name == "git_diff":
                diff_text = await self.sandbox_service.get_diff(sandbox_id)
                output = diff_text or "(No uncommitted changes in sandbox)"
                meta["status"] = "ok"
                meta["diff_bytes"] = len(diff_text)

            elif tool_name == "run_verification":
                check = args.get("check_name", "pytest")
                cmd = "pytest -v" if check == "pytest" else check
                exec_res = await self.sandbox_service.exec_command(sandbox_id, cmd, timeout_s=60)
                passed = exec_res.get("exit_code", 0) == 0
                stdout = exec_res.get("stdout", "")
                stderr = exec_res.get("stderr", "")
                output = f"Verification {check}: {'PASSED' if passed else 'FAILED'} (exit code {exec_res.get('exit_code')})\n{stdout or stderr}"
                meta["verification"] = {
                    "check_name": check,
                    "passed": passed,
                    "exit_code": exec_res.get("exit_code"),
                    "stdout": stdout[:2000],
                    "stderr": stderr[:2000],
                }
                meta["status"] = "passed" if passed else "failed"

            else:
                output = f"Unknown tool: {tool_name}"
                meta["status"] = "error"

        except Exception as exc:
            output = f"Error executing {tool_name}: {exc}"
            meta["status"] = "error"
            meta["error"] = str(exc)

        meta["duration_ms"] = int((time.perf_counter() - start) * 1000)
        return output, meta

    async def run_turn(
        self,
        session_id: str,
        user_prompt: str,
        history: list[dict[str, Any]] | None = None,
        model: str = "gemini-2.0-flash",
        repo_ref: str | None = None,
        mode: str = "autonomous",
        policy: Any = None,
        repo_context: dict[str, Any] | None = None,
    ) -> AgentTurnResult:
        """Runs multi-turn autonomous coding loop inside sandbox."""
        sandbox_id = await self.sandbox_service.ensure_session_sandbox(session_id, repo_ref)

        # Check if external inference is available
        if not self._has_active_provider_keys():
            if os.getenv("APP_ENV") == "production":
                raise RuntimeError(
                    "No AI model provider credentials configured in production environment. "
                    "Configure GEMINI_API_KEY, GROQ_API_KEY, OPENROUTER_API_KEY, or CLOUDFLARE_API_TOKEN."
                )
            return await self._run_offline_turn(
                sandbox_id, user_prompt, execution_mode=mode, repo_context=repo_context
            )

        primary_prov, primary_mod, fallback_chain = self._resolve_provider_and_model(model)
        if not self.allow_env_fallback:
            registered = set(self.registry.registered_names())
            fallback_chain = [item for item in fallback_chain if item[0] in registered]
            if primary_prov not in registered:
                if not registered:
                    raise RuntimeError(
                        "NO_WORKSPACE_MODEL_CREDENTIAL: This workspace has no active model "
                        "provider credential. Configure one before running the agent."
                    )
                primary_prov = sorted(registered)[0]
                from orion_orchestrator.providers.scoped import DEFAULT_MODELS

                primary_mod = DEFAULT_MODELS[primary_prov]

        # Build message history (untrusted inputs never accepted as system or developer roles)
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": build_system_prompt(repo_context)}
        ]
        if history:
            for item in history:
                sanitized_role = item.get("role", "user")
                if sanitized_role not in ("user", "assistant"):
                    sanitized_role = "user"
                messages.append({"role": sanitized_role, "content": item.get("content", "")})
        messages.append({"role": "user", "content": user_prompt})

        total_in_tokens = 0
        total_out_tokens = 0
        total_cost = 0.0
        recorded_tool_calls: list[dict[str, Any]] = []
        last_verification: dict[str, Any] | None = None
        final_reasoning = ""
        final_content = ""

        turn = 0
        while turn < self.max_turns:
            turn += 1
            try:
                resp = await self.registry.complete_with_fallback(
                    primary_provider=primary_prov,
                    primary_model=primary_mod,
                    messages=messages,
                    tools=AGENT_TOOLS,
                    fallback_chain=fallback_chain,
                    temperature=0.2,
                    max_tokens=4096,
                )
            except Exception as exc:
                logger.error("Agent model call failed on turn %d: %s", turn, exc)
                return await self._run_offline_turn(sandbox_id, user_prompt, str(exc))

            total_in_tokens += resp.input_tokens
            total_out_tokens += resp.output_tokens
            total_cost += resp.estimated_cost_usd
            if resp.reasoning:
                final_reasoning = resp.reasoning

            # If no tools called, we've arrived at the final answer
            if not resp.tool_calls:
                final_content = resp.content
                break

            # Process tool calls
            assistant_tool_call_list: list[dict[str, Any]] = []
            for tc in resp.tool_calls:
                assistant_tool_call_list.append(
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {"name": tc.name, "arguments": json.dumps(tc.arguments)},
                    }
                )

            messages.append(
                {
                    "role": "assistant",
                    "content": resp.content,
                    "tool_calls": assistant_tool_call_list,
                }
            )

            # Execute each tool in the sandbox
            for tc in resp.tool_calls:
                tool_output, tool_meta = await self.execute_tool(
                    sandbox_id, tc.name, tc.arguments, execution_mode=mode, policy=policy
                )
                recorded_tool_calls.append(tool_meta)
                if "verification" in tool_meta:
                    last_verification = tool_meta["verification"]

                messages.append(
                    {
                        "role": "tool",
                        "name": tc.name,
                        "tool_call_id": tc.id,
                        "content": tool_output,
                    }
                )

        return AgentTurnResult(
            content=final_content
            or f"Completed investigation and actions across {turn} turn(s) in sandbox `{sandbox_id}`.",
            reasoning=final_reasoning
            or "Analyzed codebase, executed sandbox operations, and verified outcomes.",
            tool_calls=recorded_tool_calls,
            verification=last_verification,
            input_tokens=total_in_tokens,
            output_tokens=total_out_tokens,
            cost_usd=total_cost,
            turns_executed=turn,
        )

    async def _run_offline_turn(
        self,
        sandbox_id: str,
        prompt: str,
        error_context: str | None = None,
        execution_mode: str = "autonomous",
        repo_context: dict[str, Any] | None = None,
    ) -> AgentTurnResult:
        """High-capability fallback when offline or no API keys configured."""
        prompt_lower = prompt.lower()
        tool_records: list[dict[str, Any]] = []
        verification: dict[str, Any] | None = None
        content_lines: list[str] = []

        if error_context:
            content_lines.append(f"> *[Model Provider Notice]* {error_context}\n")

        # Automatically execute relevant tools against sandbox based on user intention
        if "test" in prompt_lower or "pytest" in prompt_lower or "check" in prompt_lower:
            output, meta = await self.execute_tool(
                sandbox_id, "run_verification", {"check_name": "pytest"}, execution_mode=execution_mode
            )
            tool_records.append(meta)
            verification = meta.get("verification")
            status_text = (
                "NOT_RUN" if not verification else ("PASSED" if verification.get("passed") else "FAILED")
            )
            content_lines.append(
                f"Verification request for sandbox `{sandbox_id}`.\n\n"
                f"**Verdict:** `{status_text}` (exit code {verification.get('exit_code') if verification else 'not_run'})\n\n"
                f"```text\n{output}\n```"
            )

        elif "diff" in prompt_lower:
            output, meta = await self.execute_tool(sandbox_id, "git_diff", {})
            tool_records.append(meta)
            content_lines.append(f"Current git diff of sandbox changes:\n\n```diff\n{output}\n```")

        elif "list" in prompt_lower or "files" in prompt_lower or "ls" in prompt_lower:
            output, meta = await self.execute_tool(sandbox_id, "list_directory", {"path": "."})
            tool_records.append(meta)
            content_lines.append(f"Workspace files in `{sandbox_id}`:\n\n```text\n{output}\n```")

        else:
            # Query the workspace directory to give immediate contextual awareness
            output, meta = await self.execute_tool(sandbox_id, "list_directory", {"path": "."})
            tool_records.append(meta)

            repo_name = repo_context.get("full_name") if repo_context else None
            branch_name = repo_context.get("default_branch", "main") if repo_context else "main"
            if repo_name:
                content_lines.append(
                    f"Connected to authorized repository **{repo_name}** (branch: `{branch_name}`).\n\n"
                    f"The project files are checked out in your isolated sandbox workspace.\n\n"
                    f"**Repository Files:**\n```text\n{output}\n```\n\n"
                    f"I am ready to perform security vulnerability scans, inspect code, run tests, or plan fixes."
                )
            else:
                content_lines.append(
                    f"Connected to sandbox workspace `{sandbox_id}`.\n\n"
                    f"**Workspace Files:**\n```text\n{output}\n```\n\n"
                    f"To analyze a specific GitHub repository, select it from the repository dropdown at the top."
                )

        return AgentTurnResult(
            content="\n".join(content_lines),
            reasoning="Executed sandbox inspection and deterministic tool dispatch.",
            tool_calls=tool_records,
            verification=verification,
            turns_executed=1,
        )


_global_runtime: AgentExecutionRuntime | None = None


def get_agent_runtime() -> AgentExecutionRuntime:
    global _global_runtime
    if _global_runtime is None:
        _global_runtime = AgentExecutionRuntime()
    return _global_runtime
