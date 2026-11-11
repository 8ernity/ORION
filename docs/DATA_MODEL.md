# Data Model & Persistence Rules — ORION

**Database:** PostgreSQL (production source of truth) / SQLite via aiosqlite (zero-dependency local development). Checkpoints stored separately but keyed to canonical `run_id` or `session_id`.

---

## 1. Entity Relationships

```mermaid
erDiagram
  WORKSPACES ||--o{ WORKSPACE_MEMBERS : includes
  WORKSPACES ||--o{ INSTALLATIONS : owns
  INSTALLATIONS ||--o{ REPOSITORIES : grants
  REPOSITORIES ||--o{ REPO_POLICIES : versions
  WORKSPACES ||--o{ SESSIONS : hosts
  SESSIONS ||--o{ MESSAGES : contains
  SESSIONS ||--o{ TERMINAL_COMMANDS : logs
  REPOSITORIES ||--o{ TASKS : contains
  TASKS ||--o{ RUNS : attempts
  RUNS ||--o{ TASK_EVENTS : emits
  RUNS ||--o{ TOOL_ACTIONS : authorizes
  RUNS ||--o{ APPROVALS : requests
  RUNS ||--o{ ARTIFACTS : generates
  WORKSPACES ||--o{ AUDIT_EVENTS : records
  USERS ||--o{ USER_PREFERENCES : configures
```

---

## 2. Canonical Tables

### 2.1 Interactive Sessions & Conversations
| Table | Key Fields | Constraints & Purpose |
|---|---|---|
| `sessions` | `id UUID`, `workspace_id UUID`, `repo_id UUID`, `user_id UUID`, `title TEXT`, `model TEXT`, `mode TEXT`, `status TEXT`, `sandbox_id TEXT`, `created_at TIMESTAMPTZ`, `updated_at TIMESTAMPTZ` | Primary container for interactive engineering pairing sessions. Index on `(workspace_id, updated_at)`. |
| `messages` | `id UUID`, `session_id UUID`, `role TEXT`, `content TEXT`, `reasoning_content TEXT`, `tool_call_json JSONB`, `verification_json JSONB`, `created_at TIMESTAMPTZ` | Ordered conversation history. FK `session_id` ON DELETE CASCADE. Role: `user`, `assistant`, `system`, `tool`. |
| `terminal_commands` | `id UUID`, `session_id UUID`, `command TEXT`, `exit_code INT`, `stdout_preview TEXT`, `stderr_preview TEXT`, `duration_ms INT`, `executed_at TIMESTAMPTZ` | Audit log of shell commands executed inside interactive sandboxes. |
| `user_preferences` | `user_id UUID`, `theme TEXT`, `preferred_model TEXT`, `default_mode TEXT`, `sidebar_collapsed BOOL`, `updated_at TIMESTAMPTZ` | UI preferences and shortcuts per user. |

### 2.2 Core Autonomous Background Engine
| Table | Key Fields | Constraints & Purpose |
|---|---|---|
| `users` | `id`, `github_user_id`, `display_name`, `created_at` | Unique GitHub identity |
| `workspaces` | `id`, `name`, `disabled_at`, `created_at` | Workspace ID anchors tenancy |
| `workspace_members` | `workspace_id`, `user_id`, `role` | Unique `(workspace_id,user_id)` |
| `installations` | `id`, `workspace_id`, `github_installation_id`, `active`, `installed_at` | Unique GitHub installation mapping; enforce current grants |
| `repositories` | `id`, `workspace_id`, `installation_id`, `github_repo_id`, `full_name`, `default_branch`, `enabled` | Unique `(installation_id,github_repo_id)` |
| `repo_policies` | `id`, `repo_id`, `version`, `policy_json`, `created_by`, `created_at` | Unique `(repo_id,version)`; versions append-only |
| `webhook_deliveries` | `id`, `github_delivery_id`, `installation_id`, `event_type`, `action`, `payload_digest`, `received_at`, `task_id` | Unique `github_delivery_id` |
| `tasks` | `id`, `workspace_id`, `repo_id`, `workflow_type`, `source_kind`, `source_id`, `semantic_key`, `objective`, `status`, `created_by`, `created_at` | Unique `(repo_id,semantic_key)` for active/eligible task identities |
| `runs` | `id`, `task_id`, `attempt`, `status`, `base_commit_sha`, `policy_snapshot_id`, `started_at`, `finished_at`, `budget_json`, `cost_usd` | Unique `(task_id,attempt)` |
| `task_events` | `id bigint`, `task_id`, `run_id`, `event_type`, `redacted_data_json`, `created_at` | Monotonic ID enables replay SSE |
| `tool_actions` | `id`, `run_id`, `action_id`, `tool`, `argument_hash`, `risk_class`, `policy_decision`, `external_id`, `status`, `created_at` | Unique `(run_id,action_id,argument_hash)` |
| `approvals` | `id`, `run_id`, `action_id`, `argument_hash`, `required_role`, `status`, `expires_at`, `decided_by`, `decided_at` | One-shot consume; immutable action args |
| `artifacts` | `id`, `workspace_id`, `repo_id`, `run_id`, `kind`, `storage_key`, `sha256`, `redaction_level`, `created_at`, `expires_at` | Object-store key not direct public URL |
| `audit_events` | `id bigint`, `workspace_id`, `repo_id`, `run_id`, `actor_type`, `actor_id`, `action`, `decision`, `metadata_json`, `occurred_at` | Append-only at app layer |

---

## 3. Enumerated Types

- `workflow_type`: `ISSUE_TO_PR | CI_REPAIR | PR_REVIEW | DEPENDENCY_UPDATE | SECURITY_REMEDIATION | INTERACTIVE_SESSION`
- `run_status`: `RECEIVED | VALIDATING | QUEUED | PLANNING | EXECUTING | AWAITING_APPROVAL | VERIFYING | REVIEWING | DELIVERING | SUCCEEDED | BLOCKED | FAILED | CANCELLED | TIMED_OUT`
- `session_status`: `active | idle | executing | paused | archived`
- `message_role`: `user | assistant | system | tool`
- `approval_status`: `pending | approved | rejected | expired | revoked | consumed`
- `tool_action_status`: `planned | allowed | denied | needs_approval | executing | succeeded | failed | unknown`
- `risk_class`: `R0_READ | R1_SANDBOX_EDIT | R2_SANDBOX_EXEC | R3_BRANCH_WRITE | R4_PRIVILEGED_CONFIG`
- `artifact_kind`: `plan | patch | check_log | test_report | security_report | review_report | pr_reference | audit_export`

---

## 4. State & Mutation Constraints

1. **Session & Message Integrity:** Messages are append-only. Editing a message creates a new revision thread.
2. **Terminal Execution Logging:** Shell executions within sandbox workspaces log command text, exit code, and execution duration without secret leakage.
3. **Draft PR Safety:** Pull request publication records the external PR URL and number in `artifacts`, linked to the exact head commit SHA verified in the sandbox.
4. **Idempotent Replay:** Re-delivered webhooks or session resume requests check the action ledger before re-executing side effects.
