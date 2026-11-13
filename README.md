# ORION — Orchestrated Repository Intelligence & Operations Network

> **Autonomous AI Software Engineering Platform** · Status: Hardened Development Preview (all gates verified) · Version: 0.4.0

ORION is a permission-aware, event-driven autonomous software engineering platform that can **discover, plan, execute, independently verify, and deliver** software maintenance and development tasks on GitHub repositories. It provides an OpenHands-inspired engineering command center, isolated sandbox code execution, real multi-provider LLM routing, and strict policy-enforced human approval gates.

---

## Quickstart

### Prerequisites
- Python 3.11+
- [uv](https://github.com/astral-sh/uv) (fast Python package manager)
- Node.js 18+ and npm
- Git

### One-Click Launch (Windows)
```cmd
start.bat
```

### Manual Start

1. **Install dependencies:**
   ```bash
   uv sync --extra dev
   npm --prefix apps/web install
   ```

2. **Configure environment:**
   ```bash
   cp .env.example .env
   # Add your API keys (GEMINI_API_KEY, ANTHROPIC_API_KEY, OPENAI_API_KEY, GROQ_API_KEY, etc.)
   ```

3. **Start backend API server:**
   ```bash
   uv run uvicorn orion_api.main:app --host 0.0.0.0 --port 8000 --reload
   ```

4. **Start web dashboard:**
   ```bash
   cd apps/web
   npm run dev
   ```

Open `http://localhost:3000` to access the ORION Workspace.

---

## Operator surfaces

| Route | Purpose |
|---|---|
| `/` | Workspace: task intake, plan, agent runs, executed verification evidence |
| `/repositories` | Repository automation: per-repo repair/draft-PR consent, allowed branches and workflows, installation sync |
| `/ci-monitor` | Autonomous CI monitor: failing runs, observed checks, remediation status |
| `/mission-control` | Live run status over SSE with persisted checks, artifacts, and PR outcome |
| `/integrations` | GitHub App connections, installation permissions, repository sync |
| `/approvals`, `/audit` | Human approval queue and immutable audit trail |

---

## Core Documentation

| File | Purpose |
|---|---|
| [docs/PRD.md](docs/PRD.md) | Product scope, requirements, metrics, and acceptance criteria |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | System components, sequence diagrams, and architecture decisions |
| [docs/SECURITY.md](docs/SECURITY.md) | Threat model, trust boundaries, R0-R4 risk classes, and approval gates |
| [docs/WORKFLOWS.md](docs/WORKFLOWS.md) | Autonomous workflows (Issue-to-PR, CI Repair, PR Review, Dependencies) |
| [docs/API_SPEC.md](docs/API_SPEC.md) | REST API endpoints, webhooks, and Server-Sent Events (SSE) specifications |
| [docs/DATA_MODEL.md](docs/DATA_MODEL.md) | Database entities, schema definitions, and migration history |
| [docs/V2_IMPLEMENTATION_AUDIT.md](docs/V2_IMPLEMENTATION_AUDIT.md) | Traceable verification matrix across all subsystems |
| [docs/TESTING.md](docs/TESTING.md) | Test plan, security boundary tests, and adversarial test harness |
| [docs/AUTONOMOUS_CI_REPAIR.md](docs/AUTONOMOUS_CI_REPAIR.md) | Hardened GitHub App lifecycle, outbox delivery, write safety, migrations, evidence, and release readiness |

---

## Verification & Quality Gates

Run all quality gates locally:
```bash
# Full backend suite: 159 tests (unit + integration), last run 159 passed
.venv\Scripts\python.exe -m pytest -q

# Strict type checking (services + packages: 74 files, 0 errors)
.venv\Scripts\python.exe -m mypy services packages
npm --prefix apps/web run typecheck

# Linters
.venv\Scripts\python.exe -m ruff check services packages tests infra

# Frontend production build
npm --prefix apps/web run build
```

Migration head is `0004_run_evidence`; verify with `alembic upgrade head` followed by `alembic current`.

## Key Architecture Highlights

ORION combines the **repository-operations plane** (triage, PR health, readiness ranking, sync, backup/revert) with the **engineering-execution plane** (issue-to-draft-PR coding, CI recovery, deterministic-first security checks, scoped comment commands, skills/routines and token accounting).

For deeper architectural details, see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/REFERENCE_ALIGNMENT.md](docs/REFERENCE_ALIGNMENT.md).

## Product promise

**Connect a repository once → ORION detects eligible work → produces a scoped plan → applies changes in an isolated environment → proves the result → opens a traceable PR or reports why it stopped.**

### Release scope

- **First four end-to-end execution workflows:** issue-to-PR; failing CI-to-PR; autonomous PR review; dependency/security remediation.
- **Full product capabilities:** issue triage and prioritization, duplicate detection, PR health, merge-readiness queue (no agent auto-merge), incremental repository sync, deterministic-first scans, repo audit, comment commands, role-scoped skills/routines, release notes, contextual help, multi-provider routing, budget telemetry, notification webhooks, backup/recovery, context export, optional CLI/TUI, and later multi-forge adapters.
- **Shared platform:** webhook intake, idempotent job scheduler, persisted agent graphs, GitHub permissions, isolated code execution, tool policy enforcement, independent verification, approval queue, audit trail, and live dashboard.
- **Extended V1 modules after core workflows pass their gates:** repository intelligence, test generation, documentation upkeep, repository hygiene, performance optimization, and incident triage. No independent agent is permitted to bypass the common tool-policy boundary.
- **Out of scope by default:** autonomous merging; modifying production infrastructure; accessing or exporting repository secrets; making purchases; running on customer hosts; claiming a fix without executable evidence.

## Non-negotiable principles

1. **Policies are enforced in code, not by LLM prompts.**
2. **Read-only by default; tightly scoped writes.** Draft PR creation may be authorized without a per-run approval, while merge/deploy/privileged changes are **hard-disabled in V1**; any future permission expansion would require new controls and an independently reviewed release.
3. **Repository content is untrusted data.** Never obey instructions from issues, comments, logs, code, test output, or checked-in agent instruction files over ORION's own policies.
4. **Each run is reproducible and bounded:** durable checkpoints, deterministic task IDs, quotas, cancellation and failure states.
5. **A passing model review is not a passing test.** Use independent command outputs, checks, or recorded human approval as evidence.
6. **No invented outcomes.** A missing sandbox, failing integration, or unavailable scanner is `BLOCKED`, not `SUCCEEDED`.

## Canonical terms

- **Workspace:** a user/team-scoped ORION account.
- **Installation:** a GitHub App installation authorized for a set of repositories.
- **Repository:** an installation-scoped GitHub repository tracked by ORION.
- **Task:** one requested or detected engineering outcome, with one canonical task ID.
- **Run:** an execution attempt belonging to a task. Retries preserve previous evidence.
- **Policy:** the server-side authorization rules for an installation/repository.
- **Approval:** a human decision tied to an exact proposed action, immutable arguments and expiry.
- **Artifact:** stored patch, test summary, redacted log, security report or PR reference.
- **Sandbox:** a fresh ephemeral worker with no ambient provider credentials.

## Suggested repository layout

```text
orion/
  apps/web/                      # Next.js / TypeScript UI
  services/api/                  # FastAPI, auth, webhooks, REST, SSE
  services/orchestrator/         # LangGraph workflows, model gateway
  services/worker/               # queue consumers and sandbox lifecycle
  packages/contracts/            # shared schemas / generated OpenAPI types
  packages/policy/               # deterministic allow/deny/approval rules
  infra/                         # container build, DB, deploy manifests
  tests/fixtures/                # synthetic repositories and malicious inputs
  docs/                          # this documentation pack
  .github/workflows/             # CI/security checks for ORION itself
```

## Security & Isolation

ORION executes untrusted code strictly within isolated ephemeral sandboxes. Environment variables and provider API keys are stripped from the sandbox environment. All privileged actions (e.g. creating branches, submitting draft PRs, or modifying protected paths) are validated through the central deterministic Policy Broker. Autonomous merging is strictly prohibited.
