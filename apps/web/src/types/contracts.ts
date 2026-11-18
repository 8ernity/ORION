/**
 * Strongly-typed domain models matching ORION OpenAPI contracts.
 */

export type { GitHubHealth } from "./api-generated";

export type WorkflowType =
  | "ISSUE_TO_PR"
  | "CI_REPAIR"
  | "PR_REVIEW"
  | "DEPENDENCY_UPDATE"
  | "SECURITY_REMEDIATION";

export type RunStatus =
  | "RECEIVED"
  | "VALIDATING"
  | "QUEUED"
  | "PLANNING"
  | "EXECUTING"
  | "AWAITING_APPROVAL"
  | "VERIFYING"
  | "REVIEWING"
  | "DELIVERING"
  | "SUCCEEDED"
  | "BLOCKED"
  | "FAILED"
  | "CANCELLED"
  | "TIMED_OUT";

export type RiskClass = "R0" | "R1" | "R2" | "R3" | "R4";

export type CheckStatus =
  | "pending"
  | "running"
  | "passed"
  | "failed"
  | "not_run"
  | "timed_out";

export interface CheckEvidence {
  name: string;
  status: CheckStatus;
  exit_code?: number | null;
  duration_ms?: number | null;
  command: string[];
  artifact_id?: string | null;
  reason?: string | null;
}

export interface ArtifactEvidence {
  id: string;
  kind: string;
  storage_key: string;
  sha256: string;
  redaction_level: string;
  created_at: string;
}

export interface RepositoryAutomation {
  id: string;
  installation_id: string;
  workspace_id: string;
  github_repo_id: number;
  full_name: string;
  default_branch: string;
  is_private: boolean;
  enabled: boolean;
  enable_monitoring: boolean;
  enable_diagnosis: boolean;
  enable_repair: boolean;
  enable_draft_pr: boolean;
  require_approval: boolean;
  model_name?: string | null;
  max_runtime_minutes: number;
  max_cost_usd: number;
  max_repair_attempts: number;
  allowed_workflows: string[];
  allowed_branches: string[];
  last_synced_at?: string | null;
}

export interface GitHubConnection {
  id: string;
  github_user_id: number;
  github_username: string;
  scope: string;
  connected_at: string;
  active: boolean;
}

export interface GitHubInstallation {
  id: string;
  workspace_id: string;
  github_installation_id: number;
  installation_owner?: string | null;
  account_type: string;
  permissions: Record<string, string>;
  active: boolean;
  verified?: boolean;
}

export interface WorkspaceMembership {
  workspace_id: string;
  workspace_name: string;
  role: string;
}

export interface CurrentUser {
  id: string;
  github_user_id?: number | null;
  supabase_user_id?: string | null;
  email?: string | null;
  avatar_url?: string | null;
  display_name: string;
  workspaces: WorkspaceMembership[];
}

export interface SupabaseConfig {
  supabase_url: string;
  supabase_anon_key: string;
  configured: boolean;
}

export interface ConfigureSupabasePayload {
  supabase_url: string;
  supabase_anon_key: string;
  supabase_jwt_secret?: string;
}

export interface InstallationSetup {
  state: string;
  install_url: string;
  expires_at: string;
}

export interface CIRun {
  id: string;
  repo_id: string;
  github_run_id?: number | null;
  name: string;
  head_sha: string;
  status: string;
  conclusion?: string | null;
  html_url?: string | null;
  created_at: string;
  can_repair: boolean;
  /** "github" is a real Actions run; "orion" is an ORION task row, not a GitHub conclusion. */
  source?: "github" | "orion";
}

export interface TaskSummary {
  task_id: string;
  run_id?: string | null;
  repo_id: string;
  workflow_type: WorkflowType;
  status: RunStatus;
  objective: string;
  created_at: string;
}

export interface RunDetail {
  run_id: string;
  attempt: number;
  status: RunStatus;
  base_commit_sha: string;
  model_cost_usd: number;
  tool_calls_used: number;
  started_at: string;
  finished_at?: string | null;
}

export interface TaskDetail {
  task_id: string;
  workspace_id: string;
  repo_id: string;
  workflow_type: WorkflowType;
  status: RunStatus;
  objective: string;
  run?: RunDetail | null;
  checks: CheckEvidence[];
  artifacts: ArtifactEvidence[];
  result?: Record<string, unknown> | null;
  created_at: string;
  updated_at: string;
}

export interface ApprovalRequest {
  id: string;
  run_id: string;
  action_id: string;
  argument_hash: string;
  proposed_tool: string;
  arguments?: Record<string, unknown>;
  risk_class: RiskClass;
  required_role: string;
  status: "pending" | "approved" | "rejected" | "expired" | "revoked" | "consumed";
  reason: string;
  expires_at: string;
  decided_by?: string | null;
  decided_at?: string | null;
}

export interface HealthResponse {
  status: string;
  version: string;
  service: string;
  timestamp: string;
}

export interface SessionSummary {
  id: string;
  workspace_id: string;
  repo_id?: string | null;
  user_id?: string | null;
  title: string;
  model: string;
  mode: string;
  permission_profile: string;
  status: string;
  sandbox_id?: string | null;
  created_at: string;
  updated_at: string;
}

export interface MessageRecord {
  id: string;
  session_id: string;
  role: "user" | "assistant" | "system" | "tool";
  content: string;
  reasoning_content?: string | null;
  tool_call_json?: { tool?: string; exit_code?: number; arguments?: Record<string, unknown>; calls?: unknown[] } | null;
  verification_json?: Record<string, unknown> | null;
  created_at: string;
}

export interface WorkspaceFileNode {
  name: string;
  path: string;
  type: "file" | "directory";
  size?: number;
  modified?: boolean;
  children?: WorkspaceFileNode[];
}

export interface ExecCommandResult {
  exit_code: number;
  stdout: string;
  stderr: string;
  duration_ms: number;
}

export interface PolicyRule {
  id: string;
  name: string;
  description: string;
  deny_paths: string[];
  allowed_tools: string[];
  denied_tools: string[];
  risk_threshold_requires_approval: RiskClass;
}

export interface RepoPolicySpec {
  version: number;
  enabled: boolean;
  allowed_workflows: string[];
  allowed_branches: string[];
  protected_branches: string[];
  allowed_paths: string[];
  prohibited_paths: string[];
  max_tool_calls: number;
  max_repair_cycles: number;
  max_runtime_minutes: number;
  max_model_cost_usd: number;
  max_changed_files: number;
  require_approval_for_draft_pr: boolean;
  custom_rules: PolicyRule[];
}

export interface ProviderInfo {
  name: string;
  available: boolean;
  cooldown_remaining_s: number;
  models: string[];
  has_api_key: boolean;
}

export interface RepositorySummary {
  id: string;
  workspace_id: string;
  full_name: string;
  default_branch?: string;
  enabled: boolean;
}
