<div align="center">
  <img src="apps/web/public/logo.png" alt="ORION Logo" width="128" height="140" />
  <h1>ORION</h1>
  <h3>Orchestrated Repository Intelligence & Operations Network</h3>
  <p><em>Autonomous, Permission-Aware AI Software Engineering Platform with Deterministic Sandbox Isolation, Multi-Model Routing & Verification Gates</em></p>

  <p>
    <a href="https://nextjs.org"><img src="https://img.shields.io/badge/Next.js%2016-black?style=for-the-badge&logo=next.js&logoColor=white" alt="Next.js 16" /></a>
    <a href="https://react.dev"><img src="https://img.shields.io/badge/React%2019-20232A?style=for-the-badge&logo=react&logoColor=61DAFB" alt="React 19" /></a>
    <a href="https://www.typescriptlang.org"><img src="https://img.shields.io/badge/TypeScript%205-3178C6?style=for-the-badge&logo=typescript&logoColor=white" alt="TypeScript 5" /></a>
    <a href="https://tailwindcss.com"><img src="https://img.shields.io/badge/Tailwind%20CSS%204-06B6D4?style=for-the-badge&logo=tailwindcss&logoColor=white" alt="Tailwind CSS 4" /></a>
    <a href="https://fastapi.tiangolo.com"><img src="https://img.shields.io/badge/FastAPI%200.115-009688?style=for-the-badge&logo=fastapi&logoColor=white" alt="FastAPI" /></a>
    <a href="https://www.python.org"><img src="https://img.shields.io/badge/Python%203.11+-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.11+" /></a>
    <a href="https://www.docker.com"><img src="https://img.shields.io/badge/Docker-Sandboxed-2496ED?style=for-the-badge&logo=docker&logoColor=white" alt="Docker Sandboxed" /></a>
    <a href="#"><img src="https://img.shields.io/badge/Tests-226%20Passed-44CC11?style=for-the-badge&logo=pytest&logoColor=white" alt="Tests 226 Passed" /></a>
    <a href="#"><img src="https://img.shields.io/badge/Coverage-61%25-blue?style=for-the-badge" alt="Coverage 61%" /></a>
    <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-yellow?style=for-the-badge" alt="License MIT" /></a>
  </p>

  <p>
    <a href="#overview">Overview</a> •
    <a href="#key-features">Features</a> •
    <a href="#operator-surfaces">Operator Surfaces</a> •
    <a href="#autonomous-workflows">Workflows</a> •
    <a href="#system-architecture">Architecture</a> •
    <a href="#security--containment-boundaries">Security</a> •
    <a href="#multi-provider-ai-inference-gateway">AI Gateway</a> •
    <a href="#quickstart--setup">Quickstart</a> •
    <a href="#verification--quality-gates">Verification</a> •
    <a href="#core-documentation">Docs</a>
  </p>
</div>

---

> [!IMPORTANT]
> **Autonomous Execution Boundaries & Safety Commitments:**
> - **Code-Enforced Policies:** Guardrails and safety rules are strictly enforced in Python application code, never delegated to probabilistic LLM prompts.
> - **Read-Only by Default:** ORION opens draft Pull Requests only after independent test verification. Autonomous merging, production deployments, and secret exports are **strictly disabled in V1**.
> - **Zero Ambient Secrets:** Execution sandboxes run in hardened, unprivileged isolation with all cloud API keys and credentials stripped from the environment.
> - **Untrusted Repository Content:** Issues, commit messages, PR reviews, and third-party files are treated as untrusted inputs and cannot override ORION system policies.

> [!NOTE]
> **Status:** Hardened Development Preview (Version `0.2.0`). All 226 backend unit and integration tests passing (61% coverage), strict Mypy (138 source files clean), Ruff lint clean, ESLint clean, and Next.js 16.4.5 Turbopack production build verified across all 14 routes.

---

## Overview

**ORION** (*Orchestrated Repository Intelligence & Operations Network*) is an enterprise-grade autonomous software engineering control plane. It connects GitHub repositories, developer identity, multi-provider LLM reasoning, sandboxed execution, and human approval gates into a unified, self-healing developer workflow.

### The Product Promise

```mermaid
flowchart TD
    classDef connect fill:#0F172A,stroke:#38BDF8,stroke-width:2px,color:#F8FAFC
    classDef detect fill:#1E1B4B,stroke:#818CF8,stroke-width:2px,color:#F8FAFC
    classDef plan fill:#2E1065,stroke:#C084FC,stroke-width:2px,color:#F8FAFC
    classDef sandbox fill:#064E3B,stroke:#34D399,stroke-width:2px,color:#F8FAFC
    classDef verify fill:#701A75,stroke:#F472B6,stroke-width:2px,color:#F8FAFC
    classDef deliver fill:#065F46,stroke:#10B981,stroke-width:2px,color:#F8FAFC
    classDef blocked fill:#450A0A,stroke:#F87171,stroke-width:2px,color:#FEF2F2
    classDef decision fill:#3B1B04,stroke:#FBBF24,stroke-width:2px,color:#FEF3C7

    subgraph PROMISE ["⚡ ORION END-TO-END AUTONOMOUS LIFECYCLE"]
        A["🔌 <b>1. Connect Repository</b><br/>One-time GitHub App installation with read-only scopes"]:::connect
        --> B["📡 <b>2. Detect Eligible Event</b><br/>Failed CI workflow · New issue · Security advisory"]:::detect
        --> C["🧠 <b>3. Formulate Plan & Budget</b><br/>Multi-provider reasoning with strict tool & cost caps"]:::plan
        --> D["🛡️ <b>4. Isolated Sandbox Execution</b><br/>Ephemeral container with sterile environment & path containment"]:::sandbox
        --> E{"🧪 <b>5. Independent Verification Gate</b><br/>Run repository tests, linters, and typecheckers"}:::decision

        E -->|✅ All Tests Green| F["🚀 <b>6. Submit Verified Draft PR</b><br/>Signed commit with reproducible test evidence trail"]:::deliver
        E -->|❌ Verification Failed| G["🔁 <b>Iterative Self-Healing Loop</b><br/>Re-plan and retry inside sandbox (max 3 cycles)"]:::verify
        G -->|Retry Fix| D
        G -->|Cycles Exhausted| H["🛑 <b>Report Blocked with Evidence</b><br/>Document failing diagnostics without committing bad code"]:::blocked
    end
```

---

## Key Features

| Capability | Engineering Implementation |
|---|---|
| **Autonomous CI Repair** | Ingests `workflow_run.completed` webhooks, extracts failed step logs, reproduces errors inside an isolated sandbox, generates verified patches, and opens a draft PR. |
| **Multi-Provider AI Gateway** | Native, streaming model router across **Google Gemini**, **Groq**, **OpenRouter**, **Cloudflare Workers AI**, **Anthropic**, **OpenAI**, **DeepSeek**, **Cerebras**, and local **Ollama** with bounded latency failover and rate-limit cooldowns. |
| **Deterministic Policy Broker** | Server-side authorization categorizing operations into Risk Classes (R0–R4). Path traversal protection, command allowlists, and immutable approval tickets. |
| **Hardened Sandboxing** | Ephemeral, isolated execution environments (Local Isolated Subprocess & Hardened Docker Container) with strict directory containment and complete credential stripping. |
| **Transactional Outbox Engine** | Idempotent webhook delivery with HMAC SHA-256 signatures, deduplication, retry backoff with exponential jitter, and stale-claim recovery. |
| **Interactive Developer Console** | Next.js 16 App Router interface featuring dark-mode `#111113` aesthetics, multi-turn pairing sessions, live Git diffs, interactive file trees, and SSE mission control. |
| **Enterprise Identity & RBAC** | Hybrid authentication supporting Supabase OAuth (Google & GitHub), secure HTTP-only cookie sessions, dual-token CSRF protection, and multi-tenant workspace isolation. |

---

## Operator Surfaces

The ORION web application provides specialized interfaces for engineering teams and operators:

```
apps/web/src/app/
├── (auth)/login/            # Enterprise login (Google & GitHub OAuth, email password, dev fallback)
├── page.tsx                 # Interactive Workspace: AI chat, pairing, file explorer, live terminal
├── repositories/            # Repository governance: automation toggles, allowed branches/workflows
├── ci-monitor/              # CI health matrix: live workflow runs, failure diagnosis, one-click repair
├── mission-control/         # Real-time execution monitor: SSE streaming, step logs, tool telemetry
├── integrations/            # GitHub App installations: OAuth connections, repo synchronization
├── approvals/               # Human-in-the-loop queue: inspect proposed actions, diffs, approve/reject
└── security/                # Policy inspector: active guardrails, risk class auditing, secret status
```

| Route | Primary Purpose | Capabilities |
|---|---|---|
| `/` | **Interactive Pairing Workspace** | Live multi-turn AI pairing, workspace file navigation, Monaco/Diff inspection, in-sandbox command execution, and prompt composer. |
| `/repositories` | **Repository Automation Governance** | Per-repository repair consent, branch permissions, workflow filters, runtime/cost caps, and emergency automation killswitch. |
| `/ci-monitor` | **Autonomous CI/CD Monitor** | Real-time GitHub Actions workflow observability, error pattern clustering, automated diagnosis summaries, and targeted repair dispatches. |
| `/mission-control` | **Task Mission Control** | Live Server-Sent Events (SSE) stream of active worker graphs, tool call telemetry, checkpoint replay, and step-by-step audit logs. |
| `/integrations` | **GitHub App & Provider Management** | App installation wizard, fine-grained repository permissions, AI provider API key configuration, and token health checks. |
| `/approvals` | **Human-in-the-Loop Approval Queue** | Review privileged operations (Risk Class R2/R3), inspect exact planned commands/diffs, record cryptographic approval signatures. |
| `/security` | **Policy & Guardrail Auditor** | Review workspace security profiles, audit path-containment rules, verify sandbox isolation boundaries, and inspect security scan reports. |

---

## Autonomous Workflows

ORION operates four primary autonomous Directed Acyclic Graph (DAG) pipelines powered by LangGraph:

```mermaid
flowchart TD
    classDef intake fill:#0F172A,stroke:#38BDF8,stroke-width:2px,color:#F8FAFC
    classDef triage fill:#1E1B4B,stroke:#818CF8,stroke-width:2px,color:#F8FAFC
    classDef exec fill:#064E3B,stroke:#34D399,stroke-width:2px,color:#F8FAFC
    classDef verify fill:#701A75,stroke:#F472B6,stroke-width:2px,color:#F8FAFC
    classDef deliver fill:#065F46,stroke:#10B981,stroke-width:2px,color:#F8FAFC
    classDef gate fill:#3B1B04,stroke:#FBBF24,stroke-width:2px,color:#FEF3C7
    classDef blocked fill:#450A0A,stroke:#F87171,stroke-width:2px,color:#FEF2F2

    subgraph INTAKE ["1. Intake & Detection"]
        WH["GitHub Webhook Event"]:::intake --> DEC["Deduplication & HMAC Verification"]:::intake
        DEC --> OUTBOX["Transactional Outbox Queue"]:::intake
    end

    subgraph TRIAGE ["2. Triage & Planning"]
        OUTBOX --> ROUTER{"Workflow Router"}:::gate
        ROUTER -->|workflow_run.completed| CIR["CI Repair Pipeline"]:::triage
        ROUTER -->|issues.opened| I2P["Issue-to-PR Pipeline"]:::triage
        ROUTER -->|pull_request.opened| PRR["PR Review Pipeline"]:::triage
        ROUTER -->|security_advisory| DEP["Dependency Remediation"]:::triage
    end

    subgraph EXECUTION ["3. Sandboxed Execution"]
        CIR --> SB["Ephemeral Sandbox Setup"]:::exec
        I2P --> SB
        PRR --> SB
        DEP --> SB
        SB --> LLM["Multi-Model Reasoning Loop"]:::exec
        LLM --> POLICY{"Policy Broker Gate"}:::gate
        POLICY -->|Allow| EXEC["Execute Tool (Patch/Linter/Test)"]:::exec
        POLICY -->|Requires Approval| APP["Human Approval Ticket"]:::gate
        POLICY -->|Deny| REJ["Abort Operation"]:::blocked
        EXEC --> LLM
    end

    subgraph VERIFICATION ["4. Independent Verification"]
        LLM --> VERIFY{"Independent Verification Gate"}:::gate
        VERIFY -->|Run Tests: Green| GIT["Git Broker: Commit & Push"]:::deliver
        VERIFY -->|Run Tests: Red| REPAIR{"Repair Cycle <= 3"}:::gate
        REPAIR -->|Retry| LLM
        REPAIR -->|Exhausted| STOP["Report Blocked with Evidence"]:::blocked
    end

    subgraph DELIVERY ["5. Delivery & Audit"]
        GIT --> DRAFT_PR["Open Traceable Draft PR"]:::deliver
        DRAFT_PR --> AUDIT["Immutable Audit Trail & Telemetry"]:::deliver
        STOP --> AUDIT
    end
```

### 1. Issue-to-Draft-PR Pipeline
- Ingests issue descriptions and user specifications.
- Analyzes repository structure and indexes symbol references.
- Synthesizes a structured, file-by-file implementation plan.
- Implements code changes iteratively inside the sandbox.
- Runs the repository's test suite to verify no regressions.
- Submits an atomic, documented draft Pull Request.

### 2. Autonomous CI Repair Pipeline
- Detects failing GitHub Actions runs via webhooks.
- Extracts failing step logs, stack traces, and compiler diagnostics.
- Clones the target commit into an ephemeral sandbox and reproduces the exact failure.
- Synthesizes targeted code fixes and executes the failing test command until green.
- Verifies that no existing tests were modified or deleted.
- Publishes a draft PR linking the failing workflow run and verification proof.

### 3. Autonomous PR Review Pipeline
- Performs multi-dimensional code reviews across 5 axes: correctness, architecture, security, readability, and performance.
- Evaluates test coverage deltas and identifies untested edge cases.
- Posts constructive, line-anchored review comments with suggested remediations.

### 4. Dependency & Security Remediation Pipeline
- Responds to Dependabot / security advisories.
- Updates dependencies safely inside an isolated container.
- Runs full regression test suites and generates compatibility reports before opening a PR.

---

## System Architecture

ORION decouples web presentation, control plane coordination, deterministic policy evaluation, and worker sandbox execution:

```mermaid
flowchart TD
    classDef web fill:#0F172A,stroke:#38BDF8,stroke-width:2px,color:#F8FAFC
    classDef api fill:#1E1B4B,stroke:#818CF8,stroke-width:2px,color:#F8FAFC
    classDef data fill:#2E1065,stroke:#C084FC,stroke-width:2px,color:#F8FAFC
    classDef policy fill:#78350F,stroke:#F59E0B,stroke-width:2px,color:#FEF3C7
    classDef worker fill:#064E3B,stroke:#34D399,stroke-width:2px,color:#F8FAFC
    classDef sandbox fill:#14532D,stroke:#4ADE80,stroke-width:2px,color:#F8FAFC

    subgraph PRESENTATION ["🌐 PRESENTATION LAYER"]
        WEB["<b>ORION Web Console (Next.js 16)</b><br/>React 19 · Tailwind CSS 4 · App Router · Interactive Terminal & Monaco Diff"]:::web
    end

    subgraph CONTROL ["⚡ CONTROL PLANE API (FastAPI)"]
        AUTH["<b>Identity & RBAC</b><br/>Supabase OAuth / Cookie Sessions"]:::api
        OUTBOX["<b>Transactional Outbox</b><br/>HMAC SHA-256 Ingestion & Deduplication"]:::api
        GATEWAY["<b>Model Gateway</b><br/>Multi-Provider LLM Router & Fallback Chain"]:::api
        CIMON["<b>CI Monitor</b><br/>Workflow Telemetry & Automated Diagnosis"]:::api
    end

    subgraph GOVERNANCE ["🛡️ DETERMINISTIC GOVERNANCE & DATA"]
        DB[("<b>Database Storage</b><br/>PostgreSQL / SQLite · Alembic Head")]:::data
        POLICY["<b>Deterministic Policy Broker</b><br/>Risk Classes R0–R4 · Allow/Deny Rules"]:::policy
        QUEUE["<b>Background Queue</b><br/>Redis Bus / In-Process Worker Tasks"]:::data
    end

    subgraph EXECUTION ["🔒 HARDENED EXECUTION WORKERS"]
        ORCH["<b>LangGraph Runtime</b><br/>Autonomous Multi-Turn Agent State Graph"]:::worker
        SANDBOX["<b>Hardened Sandbox</b><br/>Local Isolated Subprocess / Docker Container · Sterile Env"]:::sandbox
        GIT["<b>Git Broker</b><br/>Cryptographic Commits · Branch Isolation · Verified Draft PRs"]:::worker
    end

    WEB <==>|HTTP / REST / SSE Streams| CONTROL
    AUTH & OUTBOX & GATEWAY & CIMON --> POLICY & DB & QUEUE
    POLICY & QUEUE --> ORCH
    ORCH --> SANDBOX
    SANDBOX --> GIT
```

---

## Security & Containment Boundaries

ORION is engineered around zero-trust execution principles:

### Risk Classification Matrix (R0–R4)

| Risk Level | Operations | Policy Action | Example Commands |
|---|---|---|---|
| **R0: Safe Read-Only** | Inspecting files, listing directories, reading git status | **Auto-Allowed** | `git status`, `ls -la`, `cat file.py` |
| **R1: Scoped Execution** | Running tests, formatters, typecheckers, linters | **Auto-Allowed in Sandbox** | `pytest tests/`, `npm test`, `ruff check` |
| **R2: Monitored Mutation** | Modifying non-protected code, editing files | **Allowed with Budget Caps** | `sed`, writing files, updating dependencies |
| **R3: Privileged Git Action**| Creating branches, pushing commits, opening draft PRs | **Requires Consent Policy** | `git push origin orion/fix-ci-...` |
| **R4: Forbidden Operation** | Force push, git reset hard, delete branch, secrets export | **Hard Denied** | `git push -f`, `env`, accessing `.env` |

### Defense-in-Depth Protections
1. **Directory Escape Prevention:** Every file read, write, and command execution verifies that the target canonical path resolves strictly within the assigned sandbox root directory.
2. **Environment Variable Scrubbing:** Sandboxed processes receive a sterile environment. Cloud provider credentials (`GEMINI_API_KEY`, `GITHUB_TOKEN`, `SUPABASE_JWT_SECRET`, etc.) are completely expunged.
3. **Dual CSRF Protection:** State-mutating HTTP requests require both an HTTP-only secure cookie and a matching `X-CSRF-Token` header.
4. **Minimal OAuth Scopes:** GitHub OAuth authentication requests read-only identity scopes (`read:user`, `user:email`), strictly avoiding broad repository read/write token grants.
5. **SSRF Validation:** All outgoing model and webhook URLs are strictly validated against private, loopback, and cloud metadata network ranges.

---

## Multi-Provider AI Inference Gateway

ORION features an enterprise multi-model inference gateway with automatic latency bounding and rate-limit cooldown management:

| Provider | Supported Models | Primary Specialization | Streaming | Tool Calling |
|---|---|---|:---:|:---:|
| **Google Gemini** | `gemini-2.5-flash`, `gemini-2.5-pro`, `gemini-1.5-flash` | High-throughput reasoning & planning | Yes | Native |
| **Groq** | `llama-3.3-70b-versatile`, `qwen/qwen3.8-27b`, `mixtral-8x7b` | Ultra-low-latency real-time code generation | Yes | Native |
| **OpenRouter** | `anthropic/claude-3.5-sonnet`, `openai/gpt-4o`, `deepseek/deepseek-r1` | Universal multi-model fallback gateway | Yes | Native |
| **Cloudflare Workers AI** | `@cf/meta/llama-3.3-70b-instruct-fp8-fast`, `@cf/qwen/qwen2.5-coder-32b` | Edge inference & cost-efficient tasks | Yes | OpenFormat |
| **Anthropic** | `claude-3-7-sonnet`, `claude-3-5-haiku` | Deep architectural analysis & code review | Yes | Native |
| **OpenAI** | `gpt-4o`, `gpt-4o-mini`, `o1-mini` | General reasoning and structured JSON output | Yes | Native |
| **DeepSeek** | `deepseek-chat`, `deepseek-coder` | High-efficiency code generation | Yes | Native |
| **Cerebras** | `llama3.1-70b`, `llama3.1-8b` | Instantaneous token streaming | Yes | Native |
| **Ollama** | `codellama`, `qwen2.5-coder`, `deepseek-r1` | 100% air-gapped local offline execution | Yes | Native |

### Resilient Fallback Chain
- Each provider attempt is bounded by a **15-second latency threshold**.
- If a provider triggers rate limits (HTTP 429), it enters an automatic **60-second cooldown** state, and the runtime seamlessly routes the request to the next configured fallback model.

---

## Quickstart & Setup

### Prerequisites
- **Python 3.11+**
- **[uv](https://github.com/astral-sh/uv)** (High-performance Python package manager)
- **Node.js 18+** & **npm**
- **Git**
- *(Optional)* **Docker Desktop** (For containerized sandbox isolation)

### 1. One-Click Launch (Windows)
```cmd
start.bat
```
`start.bat` verifies dependencies, syncs Python packages, installs npm dependencies, migrates the database, and launches both the FastAPI API server (`http://127.0.0.1:8000`) and the Next.js frontend (`http://localhost:3000`).

---

### 2. Manual Step-by-Step Launch

#### Step 1: Clone Repository & Install Python Packages
```bash
git clone https://github.com/8ernity/ORION.git
cd ORION
uv sync --extra dev
```

#### Step 2: Configure Environment Variables
```bash
cp .env.example .env
```
Edit `.env` to configure your preferred credentials:
```env
# Application Settings
APP_ENV=development
API_BASE_URL=http://127.0.0.1:8000
WEB_BASE_URL=http://localhost:3000
DATABASE_URL=sqlite+aiosqlite:///./orion.db

# Security Secrets (Generate random 32-byte strings for production)
SESSION_SECRET=dev-session-secret-change-in-prod
CSRF_SECRET=dev-csrf-secret-change-in-prod
PLATFORM_ADMIN_EMAIL=admin@example.com

# Core AI Providers (Configure at least one)
GEMINI_API_KEY=your_gemini_api_key_here
GROQ_API_KEY=your_groq_api_key_here
OPENROUTER_API_KEY=your_openrouter_api_key_here

# Supabase Auth (Optional for local dev, required for Google/GitHub OAuth)
SUPABASE_URL=https://your-project.supabase.co
SUPABASE_ANON_KEY=your_supabase_anon_key
SUPABASE_SERVICE_ROLE_KEY=your_supabase_service_role_key
SUPABASE_JWT_SECRET=your_supabase_jwt_secret
```

#### Step 3: Run Database Migrations
```bash
uv run alembic upgrade head
```

#### Step 4: Launch Backend API Server
```bash
uv run uvicorn orion_api.main:app --host 127.0.0.1 --port 8000 --reload
```

#### Step 5: Launch Web Frontend
```bash
cd apps/web
npm install
npm run dev
```
Open **[http://localhost:3000](http://localhost:3000)** in your browser.

---

## Verification & Quality Gates

ORION maintains strict verification standards with complete reproducibility:

```bash
# 1. Full Backend Test Suite (226 passed, 0 failures, 61% coverage)
uv run pytest -q --cov=orion_api --cov=orion_orchestrator --cov=orion_worker --cov=orion_policy

# 2. Python Static Type Analysis (Clean across 138 source files)
uv run mypy services packages

# 3. Python Code Linter & Formatter (Clean)
uv run ruff check services packages tests infra

# 4. Web Frontend Static Type Analysis (0 errors)
cd apps/web && npm run typecheck

# 5. Web Frontend Linting (0 warnings, 0 errors)
cd apps/web && npm run lint

# 6. Web Frontend Production Build (Turbopack, 14/14 static pages generated)
cd apps/web && npm run build

# 7. OpenAPI Contract Synchronization Check
uv run python scripts/export_openapi.py --check

# 8. Database Migration Status Check
uv run alembic current
```

### Verified Test Suite Breakdown
```
============================= test session starts =============================
platform win32 -- Python 3.11.15, pytest-8.3.4
collected 226 items

tests/unit/test_policy.py .........................                      [ 11%]
tests/unit/test_providers.py ..............................              [ 24%]
tests/unit/test_sandbox.py .................                             [ 32%]
tests/integration/test_auth_routes.py ........                           [ 36%]
tests/integration/test_auth_session_security.py ......                   [ 38%]
tests/integration/test_github_setup.py ........                          [ 42%]
tests/integration/test_github_write_safety.py ........                   [ 46%]
tests/integration/test_interactive_workspace_api.py ..                   [ 46%]
tests/integration/test_outbox_reliability.py ......                      [ 49%]
tests/integration/test_outbox_webhook_pipeline.py ...                    [ 50%]
tests/integration/test_security_boundaries.py .....                     [ 53%]
tests/integration/test_workflow_ci_repair.py ..                          [ 54%]
tests/integration/test_adversarial_injection.py ..                       [ 55%]
... [additional unit & integration tests] ...
======================= 226 passed in 555.17s (00:09:15) ======================
```

---

## Core Documentation

For comprehensive engineering specifications, architectural blueprints, and security documentation:

| Document | Description |
|---|---|
| [**docs/PRD.md**](docs/PRD.md) | Product Requirements Document: Vision, user personas, operational limits, and acceptance criteria. |
| [**docs/ARCHITECTURE.md**](docs/ARCHITECTURE.md) | System Architecture: Detailed component topologies, sequence diagrams, and interface contracts. |
| [**docs/SECURITY.md**](docs/SECURITY.md) | Security Blueprint: Threat model, trust boundaries, Risk Classes R0–R4, and secret handling. |
| [**docs/WORKFLOWS.md**](docs/WORKFLOWS.md) | Autonomous Workflows: State machines for Issue-to-PR, CI Repair, and PR Reviews. |
| [**docs/API_SPEC.md**](docs/API_SPEC.md) | API Specification: Complete REST endpoints, request schemas, and Server-Sent Event formats. |
| [**docs/DATA_MODEL.md**](docs/DATA_MODEL.md) | Data Architecture: Entity relational diagrams, table schemas, and Alembic migration logs. |
| [**docs/TESTING.md**](docs/TESTING.md) | Testing Strategy: Unit testing, integration suites, adversarial fixtures, and verification matrices. |
| [**docs/ORION_VERIFICATION_REPORT.md**](docs/ORION_VERIFICATION_REPORT.md) | Comprehensive Audit Report: Evidence logs, security remediations, and quality gate receipts. |
| [**docs/ORION_FIX_LOG.md**](docs/ORION_FIX_LOG.md) | Chronological Fix Log: Complete tracking of issues identified, root causes, and patches applied. |
| [**docs/ORION_RELEASE_READINESS.md**](docs/ORION_RELEASE_READINESS.md) | Release Readiness Ledger: Subsystem verification status, beta readiness score, and deployment runbook. |

---

## Project Structure

```text
ORION/
├── apps/
│   └── web/                     # Next.js 16 Web Dashboard & Engineering Console
│       ├── public/              # Static assets, branding, and logo
│       ├── src/
│       │   ├── app/             # App Router pages (Workspace, CI Monitor, Repositories, etc.)
│       │   ├── components/      # UI components (Pill composer, Diff viewer, Globe, Modals)
│       │   ├── hooks/           # Client hooks (useAuth, useSession, useSSE)
│       │   ├── lib/             # API clients, Supabase wrappers, utilities
│       │   └── types/           # Generated TypeScript API contracts and schemas
├── packages/
│   ├── contracts/               # Shared Pydantic models & OpenAPI contracts
│   └── policy/                  # Deterministic Policy Broker (Risk classes, path filters)
├── services/
│   ├── api/                     # FastAPI control plane (Auth, Webhooks, Repos, Sessions)
│   ├── orchestrator/            # LangGraph autonomous workflow engine & AI model gateway
│   └── worker/                  # Background task consumers & sandbox execution adapters
├── infra/                       # Database migrations (Alembic), Dockerfiles, deployment manifests
├── tests/                       # Complete test suite (Unit, integration, adversarial fixtures)
├── scripts/                     # OpenAPI export, migration helpers, verification scripts
├── docs/                        # Complete technical and architectural documentation pack
├── pyproject.toml               # Python project configuration and dependency specifications
├── start.bat                    # One-click launch script for local development
└── README.md                    # Project documentation
```

---

## License

This project is licensed under the terms of the **MIT License**. See [LICENSE](LICENSE) for details.

<div align="center">
  <sub>Built with precision by the ORION Engineering Team · Hardened for autonomous reliability.</sub>
</div>
