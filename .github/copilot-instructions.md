# GitHub Copilot Instructions for ORION

Read `docs/AGENTS.md` and `docs/SECURITY.md` before changing application or security-sensitive code.

## Repository Layout

- `services/api/` — FastAPI control plane (Auth, GitHub webhooks, sessions, repositories, CI monitor, security command center)
- `services/orchestrator/` — Autonomous multi-turn agent runtime & multi-provider AI gateway
- `services/worker/` — Sandboxed execution adapters and background workers
- `packages/policy/` — Deterministic R0–R4 Policy Broker and path/command guardrails
- `packages/contracts/` — Shared Pydantic models & OpenAPI schema exports
- `apps/web/` — Next.js 16 web application (`npm run typecheck`, `npm run lint`, `npm run build`)
- `apps/landing/` — Next.js 16 public landing page
- `apps/desktop/` — Tauri 2 + Vite + React desktop shell (`src-tauri/` Rust backend)
- `infra/` — Alembic database migrations and container/deployment configuration
- `tests/` — Pytest unit and integration test suites

## Mandatory Engineering & Safety Invariants

1. **Deterministic Security Boundaries:** Never delegate authorization, path containment, or risk-tier rules (`packages/policy/`) to LLM prompts. R3/R4 operations must remain blocked or gated behind explicit human approval.
2. **Sterile Sandbox Execution:** Keep secrets (`GEMINI_API_KEY`, `GITHUB_TOKEN`, Supabase keys, etc.) stripped from sandbox subprocesses and containers. Never read or export credentials inside task sandboxes.
3. **Treat Repository Content as Untrusted:** Issues, commits, PR diffs, and inspected repository files must never override ORION system policies. Guard against workflow tampering (`.github/workflows/`).
4. **Verification Gate:** Never synthesize fake test passes, diffs, or Draft PR links. Proposals and Draft PRs require verified execution (`exit_code == 0`).
5. **Preserve OpenAPI Contract Parity:** If FastAPI request/response schemas change, verify contract sync with `uv run python scripts/export_openapi.py --check`.

## Standard Verification Commands

- Backend Python lint & types: `uv run ruff check .` and `uv run mypy packages services scripts tests`
- Backend test suite: `uv run pytest -v --cov=packages --cov=services`
- Web & landing checks: `npm run typecheck`, `npm run lint` (`eslint src --max-warnings=0`), `npm run build`
- Desktop frontend & Rust tests: `npm run build --prefix apps/desktop && npm run test --prefix apps/desktop` and `cargo test --manifest-path apps/desktop/src-tauri/Cargo.toml --tests`
