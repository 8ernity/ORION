"""Model Gateway with budget enforcement, structured validation, and token tracking."""

from __future__ import annotations

import json
import os
from typing import Any, Protocol, TypeVar

from orion_api.logging import redact_data
from orion_contracts.tasks import ExecutionPlan
from pydantic import BaseModel

from orion_orchestrator.providers.registry import ProviderRegistry, get_provider_registry

T = TypeVar("T", bound=BaseModel)


class BudgetExhaustedError(Exception):
    """Raised when model spending exceeds the configured per-run limit."""


class ModelGateway(Protocol):
    """Provider-neutral model gateway contract."""

    async def complete_structured(
        self,
        *,
        purpose: str,
        schema_cls: type[T],
        trusted_instructions: str,
        untrusted_context: list[dict[str, Any]],
        run_id: str,
        token_limit: int = 4096,
    ) -> tuple[T, dict[str, Any]]: ...


class ProductionModelGateway:
    """Production model gateway backed by ProviderRegistry with budget enforcement."""

    def __init__(
        self,
        registry: ProviderRegistry | None = None,
        max_budget_usd: float = 10.0,
        primary_provider: str = "openai",
        primary_model: str = "gpt-4o",
        fallback_chain: list[tuple[str, str]] | None = None,
    ) -> None:
        self.registry = registry or get_provider_registry()
        self.max_budget_usd = max_budget_usd
        self.primary_provider = primary_provider
        self.primary_model = primary_model
        self.fallback_chain = fallback_chain or [
            ("groq", "llama-3.3-70b-versatile"),
            ("gemini", "gemini-2.0-flash"),
        ]
        self.total_spent: dict[str, float] = {}

    async def complete_structured(
        self,
        *,
        purpose: str,
        schema_cls: type[T],
        trusted_instructions: str,
        untrusted_context: list[dict[str, Any]],
        run_id: str,
        token_limit: int = 4096,
    ) -> tuple[T, dict[str, Any]]:
        # Redact context for security
        scrubbed_context = redact_data(untrusted_context)

        # Budget pre-check
        current_spent = self.total_spent.get(run_id, 0.0)
        if current_spent >= self.max_budget_usd:
            raise BudgetExhaustedError(
                f"Run {run_id} exceeded model spend budget: ${current_spent:.2f} >= ${self.max_budget_usd:.2f}"
            )

        # Build schema instructions
        schema_json = json.dumps(schema_cls.model_json_schema(), indent=2)
        system_prompt = (
            f"{trusted_instructions}\n\n"
            f"You MUST respond ONLY with valid JSON conforming to this JSON Schema:\n"
            f"```json\n{schema_json}\n```\n"
            f"Do not include any other markdown formatting or conversational text."
        )

        messages = [
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": f"Purpose: {purpose}\n\nContext:\n{json.dumps(scrubbed_context, indent=2)}",
            },
        ]

        resp = await self.registry.complete_with_fallback(
            primary_provider=self.primary_provider,
            primary_model=self.primary_model,
            messages=messages,
            fallback_chain=self.fallback_chain,
            temperature=0.1,
            max_tokens=token_limit,
        )

        # Track spend
        new_spent = current_spent + resp.estimated_cost_usd
        self.total_spent[run_id] = new_spent

        # Clean JSON from markdown fences if model added them
        raw_content = resp.content.strip()
        if raw_content.startswith("```json"):
            raw_content = raw_content[7:]
        elif raw_content.startswith("```"):
            raw_content = raw_content[3:]
        if raw_content.endswith("```"):
            raw_content = raw_content[:-3]
        raw_content = raw_content.strip()

        try:
            parsed_data = json.loads(raw_content)
            instance = schema_cls.model_validate(parsed_data)
        except Exception as exc:
            # Fallback attempt: if output couldn't parse directly, validate empty or raise
            raise ValueError(
                f"Failed to parse structured model response as {schema_cls.__name__}: {exc}\nRaw: {raw_content[:200]}"
            ) from exc

        telemetry = {
            "purpose": purpose,
            "provider": resp.provider,
            "model": resp.model,
            "input_tokens": resp.input_tokens,
            "output_tokens": resp.output_tokens,
            "estimated_cost_usd": resp.estimated_cost_usd,
            "finish_reason": resp.finish_reason,
            "context_items_count": len(scrubbed_context),
        }

        return instance, telemetry


class MockModelGateway:
    """Deterministic, offline model gateway for testing and fixtures."""

    def __init__(self, cost_per_call: float = 0.05, max_budget_usd: float = 5.0) -> None:
        self.cost_per_call = cost_per_call
        self.max_budget_usd = max_budget_usd
        self.total_spent: dict[str, float] = {}
        self.canned_plan: ExecutionPlan | None = None
        self.canned_patch: str = "diff --git a/test.py b/test.py\n--- a/test.py\n+++ b/test.py\n@@ -1,1 +1,1 @@\n-assert False\n+assert True\n"

    async def complete_structured(
        self,
        *,
        purpose: str,
        schema_cls: type[T],
        trusted_instructions: str,
        untrusted_context: list[dict[str, Any]],
        run_id: str,
        token_limit: int = 4096,
    ) -> tuple[T, dict[str, Any]]:
        # Redact context
        scrubbed_context = redact_data(untrusted_context)

        # Track spend
        current_spent = self.total_spent.get(run_id, 0.0)
        new_spent = current_spent + self.cost_per_call
        if new_spent > self.max_budget_usd:
            raise BudgetExhaustedError(
                f"Run {run_id} exceeded model spend budget: ${new_spent:.2f} > ${self.max_budget_usd:.2f}"
            )
        self.total_spent[run_id] = new_spent

        telemetry = {
            "purpose": purpose,
            "provider": "mock",
            "model": "mock-v1",
            "input_tokens": 500,
            "output_tokens": 150,
            "estimated_cost_usd": self.cost_per_call,
            "context_items_count": len(scrubbed_context),
        }

        # If requesting ExecutionPlan
        if schema_cls == ExecutionPlan:
            plan = self.canned_plan or ExecutionPlan(
                objective=purpose,
                base_commit_sha="a" * 40,
                allowed_paths=["src/**", "tests/**"],
                prohibited_paths=[".github/**", ".env*"],
                hypotheses=["Failing assertion in test suite"],
                steps=["reproduce failure", "apply minimal patch", "run test checks"],
                required_checks=["pytest"],
                max_repair_cycles=3,
                target_output="draft_pull_request",
            )
            return plan, telemetry  # type: ignore[return-value]

        # Generic default instance
        return schema_cls(), telemetry


def get_default_model_gateway() -> ModelGateway:
    """Return production gateway if provider keys exist, else mock gateway."""
    has_keys = any(
        os.getenv(k)
        for k in (
            "OPENAI_API_KEY",
            "GROQ_API_KEY",
            "DEEPSEEK_API_KEY",
            "GEMINI_API_KEY",
            "ANTHROPIC_API_KEY",
        )
    )
    if has_keys:
        return ProductionModelGateway()
    return MockModelGateway()
