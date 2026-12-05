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
  pinned_commit_sha?: string | null;
  created_at: string;
  updated_at: string;
}

export interface ChatDraftPrProposal {
  proposal_id: string;
  status: "pending_approval" | "opened" | "rejected";
  repo_id?: string;
  repo_full_name: string;
  base_branch: string;
  base_commit_sha?: string;
  head_branch: string;
  title: string;
  body?: string;
  files: Array<{ path: string; status: string }>;
  diff_preview?: string;
  diff_truncated?: boolean;
  tests_status?: string;
  pr_number?: number | null;
  pr_url?: string | null;
  commit_sha?: string | null;
}

export interface MessageRecord {
  id: string;
  session_id: string;
  role: "user" | "assistant" | "system" | "tool";
  content: string;
  reasoning_content?: string | null;
  tool_call_json?: { tool?: string; exit_code?: number; arguments?: Record<string, unknown>; calls?: unknown[]; count?: number } | null;
  verification_json?: (Record<string, unknown> & {
    duration_ms?: number;
    tests_status?: string;
    source?: { full_name?: string; pinned_sha?: string; files_accessed?: Array<{ path?: string }> };
    security_scan?: {
      coverage?: { files_scanned?: string[]; files_skipped?: string[] };
      findings?: Array<{ severity?: string; title?: string; path?: string; line?: number; scanner?: string }>;
    };
    draft_pr_proposal?: ChatDraftPrProposal;
  }) | null;
  created_at: string;
}

export interface WorkspaceFileNode {
  name: string;
  path: string;
  type: "file" | "directory";
  size?: number;
  modified?: boolean;
  git_status?: "M" | "A" | "D" | "U" | null;
  children?: WorkspaceFileNode[];
}

export interface WorkspaceFileContent {
  path: string;
  content: string;
  size: number;
  sha256?: string;
  is_binary?: boolean;
}

export interface WorkspaceRuntimeStatus {
  session_id: string;
  workspace_id: string;
  repo_id?: string | null;
  repo_full_name?: string | null;
  branch?: string | null;
  pinned_commit_sha?: string | null;
  sandbox_id?: string | null;
  sandbox_status: string;
  runtime_type: string;
  terminal_available: boolean;
  terminal_unavailable_reason: string;
  read_only: boolean;
}

export interface TerminalSessionInfo {
  terminal_id: string;
  workspace_id: string;
  session_id: string;
  sandbox_id?: string;
  status: string;
  shell: string;
  cwd: string;
  cols: number;
  rows: number;
  exit_code?: number | null;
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

export interface ModelSpecInfo {
  id: string;
  display_name: string;
  context_window: number;
  supports_streaming: boolean;
  supports_tool_calls: boolean;
  supports_structured_output: boolean;
  supports_vision: boolean;
  input_cost_per_m: number;
  output_cost_per_m: number;
}

export interface ProviderInfo {
  name: string;
  display_name?: string;
  category?: string;
  provider_type?: "native" | "openai_compatible" | string;
  auth_method?: string;
  available: boolean;
  cooldown_remaining_s: number;
  models: string[];
  model_specs?: ModelSpecInfo[];
  default_model?: string;
  default_base_url?: string | null;
  allow_custom_base_url?: boolean;
  supports_discovery?: boolean;
  supports_extra_config?: boolean;
  required_fields?: string[];
  setup_hint?: string;
  has_api_key: boolean;
  configured_base_url?: string | null;
  configured_account_id?: string | null;
  last_tested_at?: string | null;
  last_test_ok?: boolean | null;
  last_test_message?: string | null;
}

export interface RepositorySummary {
  id: string;
  workspace_id: string;
  full_name: string;
  default_branch?: string;
  enabled: boolean;
}

export interface FindingResponse {
  id: string;
  repo_id: string;
  workspace_id: string;
  scan_id?: string | null;
  commit_sha: string;
  branch: string;
  category: string;
  scanner: string;
  fingerprint: string;
  cwe?: string | null;
  cve?: string | null;
  title: string;
  description: string;
  severity: string;
  confidence: string;
  file_path: string;
  line_start?: number | null;
  line_end?: number | null;
  sanitized_evidence: string;
  remediation_guidance: string;
  ai_explanation?: string | null;
  ai_proposed_patch?: string | null;
  status: string;
  first_seen_at: string;
  last_seen_at: string;
  github_alert_id?: string | null;
  github_alert_url?: string | null;
}

export interface ScanResponse {
  id: string;
  repo_id: string;
  commit_sha: string;
  branch: string;
  scan_type: string;
  status: string;
  scanners_executed?: string[] | null;
  findings_count: number;
  critical_count: number;
  high_count: number;
  medium_count: number;
  low_count: number;
  duration_seconds: number;
  error_message?: string | null;
  created_at: string;
  completed_at?: string | null;
}

export interface SecurityOverview {
  total_open_findings: number;
  critical_count: number;
  high_count: number;
  medium_count: number;
  low_count: number;
  recent_scans: Array<{
    id: string;
    repo_id: string;
    commit_sha: string;
    branch: string;
    scan_type: string;
    status: string;
    findings_count: number;
    critical_count: number;
    high_count: number;
    duration_seconds: number;
    created_at: string;
  }>;
}

export interface RepoSecurityOverview {
  repo_id: string;
  repo_full_name: string;
  monitoring_enabled: boolean;
  monitoring_config?: { auto_repair?: boolean; scan_frequency: string; monitored_branches: string[]; active_scanners: string[] } | null;
  last_scanned_sha?: string | null;
  last_scanned_at?: string | null;
  scan_status: string;
  findings_count: number;
  critical_count: number;
  high_count: number;
  medium_count: number;
  low_count: number;
}

export interface RemediationProposalResponse {
  run_id: string;
  status: string;
  error?: string | null;
  finding_id: string;
  title: string;
  severity: string;
  affected_file: string;
  root_cause_explanation: string;
  candidate_patch: string;
  approval_required: boolean;
  approval_id?: string | null;
  verification_passed: boolean;
}

