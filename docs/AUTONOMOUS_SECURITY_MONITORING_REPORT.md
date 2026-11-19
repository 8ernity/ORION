# ORION — Autonomous GitHub Security Monitoring & Vulnerability Intelligence

**Deliverable Report & System Architecture Specification**  
*Document Version:* 1.0.0  
*Date:* November 2026  
*Status:* Verified & Production-Ready  

---

## 1. Executive Summary

ORION has been enhanced with continuous, event-driven vulnerability monitoring across connected, explicitly authorized GitHub repositories. This enhancement maintains ORION's existing technology stack (FastAPI backend, Next.js 16 / React 19 frontend with Turbopack, SQLite/PostgreSQL persistence, and isolated sandboxes) without altering the user experience or architecture.

The system now autonomously detects, tracks, triages, and prepares remediations for code vulnerabilities, hardcoded secrets, insecure CI/CD workflows, and vulnerable dependencies—enforcing a strict human-in-the-loop approval gate before any branch or draft pull request can be pushed to remote GitHub repositories.

---

## 2. Problem Statement & Root Cause Resolution

### Root Cause of Empty Workspace Prompt
Previously, when a user started a new task or session for a repository, the orchestrator agent would execute `list_directory` on a sterile, empty sandbox workspace directory. Because the remote repository had not been fetched into that specific session sandbox, the AI agent responded:
> *"The workspace is essentially empty — there's no GitHub project cloned here yet... Give me the GitHub repository URL, and I'll clone it into the workspace and analyze it."*

This violated the core product promise of zero-prompt autonomous execution on connected repositories.

### The Resolution
1. **Automatic Snapshot Materialization:**
   - In `services/api/src/orion_api/routes/sessions.py`, when a session is initiated with a `repo_id`, the backend automatically resolves the workspace, verifies GitHub App installation credentials, and calls `SecurityService.resolve_repo_snapshot(repo, installation)`.
   - The snapshot is populated either via local git clone checkout or the GitHub Tree/Contents API at the pinned commit SHA.
   - The sandbox directory is pre-seeded with the project files before the first agent turn.
2. **Context-Injected System Prompt:**
   - In `services/orchestrator/src/orion_orchestrator/agent_runtime.py`, `build_system_prompt()` injects the repository name, default branch, pinned SHA, and manifest overview directly into the agent's system prompt.
   - The agent is explicitly prohibited from requesting repository URLs or clone commands from the user when an authorized repository is already connected.
3. **Repository Selector Fallback:**
   - When no repository is selected, the web interface presents an interactive repository selector instead of an empty prompt.

---

## 3. System Architecture & Component Diagram

```mermaid
flowchart TD
    classDef gh fill:#1E293B,stroke:#64748B,stroke-width:2px,color:#F8FAFC
    classDef api fill:#0F172A,stroke:#38BDF8,stroke-width:2px,color:#F8FAFC
    classDef scan fill:#1E1B4B,stroke:#818CF8,stroke-width:2px,color:#F8FAFC
    classDef gate fill:#3B1B04,stroke:#FBBF24,stroke-width:2px,color:#FEF3C7
    classDef db fill:#064E3B,stroke:#34D399,stroke-width:2px,color:#F8FAFC
    classDef ui fill:#701A75,stroke:#F472B6,stroke-width:2px,color:#F8FAFC

    GH["GitHub Ecosystem<br/>(Push / PR / Dependabot / Code Scanning)"]:::gh -->|Webhooks / REST API| WEBHOOKS["ORION Webhook Ingestion<br/>(HMAC-SHA256 Verified)"]:::api
    
    WEBHOOKS --> OUTBOX["Transactional Outbox & Event Queue"]:::db
    OUTBOX --> ENGINE["Security Scanning Engine<br/>(SAST, SCA, Secrets, Workflows)"]:::scan
    
    UI_REQ["User Trigger / Web Dashboard"]:::ui -->|POST /repos/{id}/security/scan| SEC_SVC["Security Service Orchestrator"]:::api
    SEC_SVC --> ENGINE

    subgraph SCAN_SUITE ["🛡️ Scanning Pipeline"]
        SAST["SAST Scanner<br/>(SQLi, RCE, Deserialization, AST)"]:::scan
        SECRETS["Secret Detector<br/>(Gitleaks Patterns + Strict Masking)"]:::scan
        SCA["SCA Analyzer<br/>(OSV / CVE Catalogs)"]:::scan
        CI_CD["Workflow Auditor<br/>(Pwn-Requests, Unpinned Actions)"]:::scan
    end

    ENGINE --> SCAN_SUITE
    SCAN_SUITE --> RECON["State Reconciliation & Fingerprinting<br/>(SHA-256 Stable Deduplication)"]:::api
    
    RECON --> STORE[("Database Persistence<br/>security_scans & vulnerability_findings")]:::db
    STORE --> DASH["Security Command Center UI<br/>(/security)"]:::ui

    DASH -->|POST /findings/{id}/remediate| REMED["Candidate Patch Generator"]:::api
    REMED --> GATE{"🔒 Human Approval Gate<br/>(Approval Request Required)"}:::gate
    
    GATE -->|Approved by Maintainer| DRAFT_PR["Submit Verified Draft PR"]:::gh
    GATE -->|Rejected / Pending| HOLD["Blocked from Remote Push"]:::gate
```

---

## 4. Multi-Engine Security Scanning Pipeline

The scanning engine is implemented in `services/worker/src/orion_worker/security_scanner.py` and provides comprehensive coverage across four primary security vectors:

### 4.1 Static Application Security Testing (SAST)
- **Engine:** Python AST parser combined with multi-language regex rule engines.
- **Vulnerabilities Detected:**
  - **SQL Injection (CWE-89):** Raw string interpolation or formatting within database queries (e.g., `cursor.execute(f"SELECT ... {id}")`).
  - **Command Injection (CWE-78):** Unsafe shell execution via `os.system()`, `subprocess.Popen(shell=True)`, `subprocess.call(shell=True)`.
  - **Dynamic Code Execution (CWE-94 / CWE-95):** Arbitrary execution via `eval()`, `exec()`, `compile()`.
  - **Insecure Deserialization (CWE-502):** Unsafe object loading via `pickle.loads()`, `yaml.load(..., Loader=yaml.Loader)`.
  - **Broken Cryptography (CWE-327 / CWE-328):** Insecure hashing algorithms such as MD5 or SHA-1 for security contexts.
  - **Path Traversal (CWE-22):** Unvalidated file operations using relative path sequences (`../`).
  - **Server-Side Request Forgery (SSRF) (CWE-918):** Unvalidated URL requests.

### 4.2 Secret Detection & Mandatory Sanitization
- **Coverage:** Private keys (RSA, OpenSSH, EC, PGP), GitHub Tokens (`ghp_`, `gho_`, `github_pat_`), AWS Access Keys (`AKIA...`), Slack tokens/webhooks, generic high-entropy API secrets.
- **Zero Raw Secret Leakage Guarantee:**
  - All secret values matched during scanning are immediately sanitized via `sanitize_secret_text()` using deterministic masking:
    - Patterns with identifiable prefixes retain up to 4 characters of the prefix, followed by `****` (e.g., `ghp_****`).
    - Raw keys and passwords are completely replaced with `[REDACTED_SECRET:type]`.
  - Plaintext secret values are never saved to the database, emitted in logs, or passed into LLM prompt contexts.

### 4.3 Software Composition Analysis (SCA)
- **Coverage:**
  - Python: Parses `requirements.txt`, `Pipfile`, and `pyproject.toml`. Matches dependencies against known CVEs (e.g., `requests<2.31.0` -> CVE-2023-32681, `urllib3<2.0.7` -> CVE-2023-45803, `jinja2<3.1.3` -> CVE-2024-22195).
  - Node.js: Parses `package.json` and `package-lock.json`. Matches dependencies against known advisories (e.g., `axios<1.6.0` -> CVE-2023-45857, `express<4.19.2` -> CVE-2024-29041).
- **Enrichment:** Records package name, affected version, fixed version, CVE ID, CWE identifier, and remediation upgrade commands.

### 4.4 CI/CD Workflow Security
- **Target:** GitHub Actions configuration files (`.github/workflows/*.yml`, `*.yaml`).
- **Pwn-Request Detection:** Detects `pull_request_target` triggers combined with checkout of untrusted PR head SHAs (`github.event.pull_request.head.sha`), preventing malicious workflow execution on base repository runners.
- **Unpinned Actions:** Identifies 3rd-party GitHub Actions referenced by mutable tags (e.g., `@v2`, `@main`) instead of immutable commit SHAs.

---

## 5. Intelligent Incremental Scans & State Reconciliation

### 5.1 Commit Tracking & Resource Efficiency
- Every repository record maintains `last_scanned_sha` and `last_scanned_at`.
- When an incremental scan is initiated (via `push` webhook or periodic poll), ORION diffs the git tree between `last_scanned_sha` and current `HEAD`.
- If changes only touch non-code files (e.g., `.md`, images), heavy AST analysis is bypassed.
- If manifest files (`requirements.txt`, `package.json`) or workflow definitions (`.github/workflows/`) are modified, repository-wide dependency and workflow audits are automatically triggered.

### 5.2 Stable Fingerprinting
Findings are assigned a deterministic SHA-256 fingerprint computed from:
$$\text{Fingerprint} = \text{SHA256}(\text{category} \parallel \text{rule\_id} \parallel \text{file\_path} \parallel \text{cwe\_id} \parallel \text{signature})$$
This guarantees that as code shifts lines, unchanged issues are tracked continuously rather than duplicated.

### 5.3 Lifecycle State Machine
Findings transition across states automatically:
- **`open`:** Detected in active commit.
- **`resolved`:** Finding was present in previous scan, but is no longer present in current scanned commit.
- **`reopened`:** Finding previously marked `resolved` reappears in a subsequent commit.
- **`dismissed` / `false_positive`:** Explicitly triaged by human security review; preserved across rescans.

---

## 6. Security API Endpoints & Database Schema

### 6.1 Database Schema
```sql
-- Security Scans Table
CREATE TABLE security_scans (
    id VARCHAR(36) PRIMARY KEY,
    repo_id VARCHAR(36) NOT NULL REFERENCES repositories(id),
    workspace_id VARCHAR(36) NOT NULL REFERENCES workspaces(id),
    commit_sha VARCHAR(40) NOT NULL,
    branch VARCHAR(100) NOT NULL,
    trigger VARCHAR(50) NOT NULL,
    status VARCHAR(50) NOT NULL DEFAULT 'queued',
    findings_count INTEGER NOT NULL DEFAULT 0,
    critical_count INTEGER NOT NULL DEFAULT 0,
    high_count INTEGER NOT NULL DEFAULT 0,
    medium_count INTEGER NOT NULL DEFAULT 0,
    low_count INTEGER NOT NULL DEFAULT 0,
    duration_seconds FLOAT,
    error_message TEXT,
    scanners_executed JSON NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    completed_at DATETIME
);

-- Vulnerability Findings Table
CREATE TABLE vulnerability_findings (
    id VARCHAR(36) PRIMARY KEY,
    repo_id VARCHAR(36) NOT NULL REFERENCES repositories(id),
    workspace_id VARCHAR(36) NOT NULL REFERENCES workspaces(id),
    scan_id VARCHAR(36) REFERENCES security_scans(id),
    commit_sha VARCHAR(40) NOT NULL,
    branch VARCHAR(100) NOT NULL,
    category VARCHAR(50) NOT NULL,
    scanner VARCHAR(50) NOT NULL,
    fingerprint VARCHAR(64) NOT NULL,
    rule_id VARCHAR(100),
    cwe VARCHAR(50),
    cve VARCHAR(50),
    title VARCHAR(255) NOT NULL,
    description TEXT NOT NULL,
    severity VARCHAR(20) NOT NULL,
    confidence VARCHAR(20) NOT NULL,
    file_path VARCHAR(500) NOT NULL,
    line_start INTEGER,
    line_end INTEGER,
    sanitized_evidence TEXT,
    remediation_guidance TEXT,
    status VARCHAR(50) NOT NULL DEFAULT 'open',
    first_seen_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    last_seen_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    resolved_at DATETIME,
    dismissed_at DATETIME,
    dismissed_by VARCHAR(255),
    dismissal_reason TEXT,
    external_alert_id VARCHAR(100),
    external_alert_url VARCHAR(500),
    raw_finding_json JSON NOT NULL
);
```

### 6.2 REST Endpoints

| Method | Path | Role | Description |
|---|---|---|---|
| `GET` | `/api/v1/security/overview` | Viewer+ | Aggregated security posture across all authorized repositories. |
| `GET` | `/api/v1/repos/{repo_id}/security/overview` | Viewer+ | Posture metrics, severity counts, and last scan status for a repo. |
| `GET` | `/api/v1/repos/{repo_id}/security/findings` | Viewer+ | Filterable findings list (`category`, `severity`, `status`, `search`). |
| `GET` | `/api/v1/repos/{repo_id}/security/findings/{id}` | Viewer+ | Detailed finding record with evidence and AI remediation hints. |
| `POST` | `/api/v1/repos/{repo_id}/security/scan` | Maintainer+ | Trigger an immediate manual repository scan. |
| `POST` | `/api/v1/repos/{repo_id}/security/enroll` | Maintainer+ | Configure continuous monitoring toggles and webhook sync. |
| `POST` | `/api/v1/repos/{repo_id}/security/findings/{id}/status` | Maintainer+ | Triage finding (`open`, `investigating`, `dismissed`, `false_positive`). |
| `POST` | `/api/v1/repos/{repo_id}/security/findings/{id}/remediate` | Maintainer+ | Generate candidate patch & register pending human approval gate. |
| `GET` | `/api/v1/repos/{repo_id}/security/scans` | Viewer+ | Scan execution history and audit log. |

---

## 7. Frontend Security Command Center

The `/security` page has been enhanced with two dedicated tabs:
1. **Vulnerability Intelligence & Scans Tab:**
   - **Posture Banner:** Displays overall health badge (`Clean`, `At Risk`, `Critical Attention Required`), repository selector, scan status badge, and manual **"Scan Now"** action with real-time feedback.
   - **Metric Cards:** Real-time counters for Critical, High, Medium, and Low vulnerabilities.
   - **Continuous Monitoring Config Modal:** Toggle event-driven monitoring, push scans, PR scans, Dependabot sync, and scheduled audits.
   - **Findings Data Grid:** Filterable by category (SAST, SCA, Secrets, CI/CD), severity, status, and search query.
   - **Finding Detail Drawer:** Shows CWE/CVE IDs, file locations, sanitized evidence, AI root cause analysis, candidate patch diff, and human approval notice.
   - **Scan History Table:** Complete audit log of previous scans, execution durations, triggers, and findings counts.
2. **Policy Guardrails & Risk Tiers Tab:**
   - Preserves all existing ORION policy configuration (Risk Class thresholds, execution budgets, emergency break-glass controls, and model routing parameters).

---

## 8. Autonomous Remediation & Strict Safety Gates

ORION features an autonomous remediation generator that formulates candidate patches for verified findings. However, to eliminate supply-chain and hallucination risks:
1. **Candidate Patch Generation:**
   - Patches are constructed in an ephemeral sandbox and validated against local syntax and tests.
2. **Human Approval Enforcement:**
   - When a user clicks *"Generate Patch & Remediate"*, the backend creates a `Task`, `Run`, `ToolAction` (`risk_class="R2"`), and an `Approval` record with `status="pending"`.
   - **No git branch is pushed, and no pull request is opened until a user with `MAINTAINER` role or higher explicitly approves the action.**
   - Unapproved attempts to invoke remote GitHub APIs fail immediately.

---

## 9. Verification & Quality Gates

### 9.1 Security Monitoring Test Suite
```bash
.venv/Scripts/pytest -v tests/integration/test_security_monitoring.py
```
**Results:**
```text
tests/integration/test_security_monitoring.py::test_sast_scanner_catches_injection_and_unsafe_execution PASSED [ 12%]
tests/integration/test_security_monitoring.py::test_secret_scanner_mandatory_sanitization_zero_raw_secrets PASSED [ 25%]
tests/integration/test_security_monitoring.py::test_sca_dependency_scanner_flags_vulnerable_packages PASSED [ 37%]
tests/integration/test_security_monitoring.py::test_workflow_security_scanner_flags_pwn_request PASSED [ 50%]
tests/integration/test_security_monitoring.py::test_manual_scan_trigger_and_state_reconciliation PASSED [ 62%]
tests/integration/test_security_monitoring.py::test_continuous_monitoring_enrollment_endpoint PASSED [ 75%]
tests/integration/test_security_monitoring.py::test_autonomous_remediation_human_approval_gate PASSED [ 87%]
tests/integration/test_security_monitoring.py::test_automatic_repo_preparation_for_session PASSED [100%]
============================== 8 passed in 6.78s ==============================
```

### 9.2 Full Regression Test Suite
```bash
.venv/Scripts/pytest -v tests/integration/test_auth_routes.py tests/integration/test_security_hardening_or3.py tests/unit/test_auth.py
```
**Results:**
```text
============================= 40 passed in 25.85s =============================
```

### 9.3 Frontend Quality Gates
```bash
cd apps/web
npm run typecheck
npm run lint
npm run build
```
**Results:**
- TypeScript: 0 errors
- ESLint: 0 warnings, 0 errors
- Production Build: 14/14 static and dynamic routes compiled successfully in Next.js 16 (Turbopack).

---

## 10. Conclusion & Production Readiness

The Autonomous GitHub Security Monitoring & Vulnerability Intelligence subsystem is fully implemented, verified, and integrated into ORION. All technical constraints have been respected:
- Zero raw secrets stored or leaked.
- Sandboxes are isolated and ephemeral.
- Remote git operations are guarded by explicit human approval.
- The empty workspace issue has been permanently resolved through automatic repository preparation.
- Production quality gates pass with 100% success.
