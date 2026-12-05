/**
 * Typed Settings, Preferences, Theme, Notification, Audit, Device, and Usage contracts.
 */

export type ThemePresetId =
  | "orion-dark"
  | "orion-light"
  | "chatgpt-neutral"
  | "linear"
  | "github-dark"
  | "catppuccin"
  | "dracula"
  | "gruvbox";

export type ColorMode = "light" | "dark" | "system";
export type FontFamilyChoice = "inter" | "system" | "mono";
export type FontSizeChoice = "sm" | "md" | "lg";
export type DensityChoice = "compact" | "comfortable" | "spacious";

export interface AppearancePreferences {
  color_mode: ColorMode;
  preset: ThemePresetId;
  accent_color: string;
  background_color: string;
  foreground_color: string;
  font_family: FontFamilyChoice;
  font_size: FontSizeChoice;
  density: DensityChoice;
  reduced_motion: boolean;
  custom_overrides?: Record<string, string>;
}

export interface GeneralPreferences {
  default_mode: "chat" | "work";
  default_workspace_id: string | null;
  default_repo_id: string | null;
  language: string;
  timestamp_format: "relative" | "absolute_24h" | "absolute_12h";
  auto_save_editor: boolean;
  restore_last_session: boolean;
  confirm_destructive: boolean;
  default_execution_location: "hosted" | "local";
}

export interface PersonalizationPreferences {
  custom_instructions: string;
  coding_languages: string[];
  framework_conventions: string;
  coding_style: "clean_modular" | "concise" | "thorough_documented";
  test_before_change: boolean;
  response_verbosity: "concise" | "balanced" | "detailed";
  reasoning_effort: "low" | "medium" | "high";
  default_model: string;
  model_fallback_order: string[];
}

export interface DataRetentionPreferences {
  retention_days: number;
  archive_inactive_days: number;
  include_reasoning_in_exports: boolean;
}

export interface UserPreferencesData {
  general: GeneralPreferences;
  appearance: AppearancePreferences;
  personalization: PersonalizationPreferences;
  data_retention: DataRetentionPreferences;
}

export interface WorkspaceAgentPreferences {
  default_autonomy_level:
    | "read_only"
    | "suggest_changes"
    | "sandbox_execution"
    | "approval_controlled";
  allow_read_only_analysis: boolean;
  allow_file_modification: boolean;
  allow_terminal_execution: boolean;
  max_concurrent_tasks: number;
  max_runtime_minutes: number;
  ai_cost_budget_usd: number;
  retry_limits: number;
  allowed_workflows: string[];
  require_github_approval: boolean;
  allow_chat_security_fixes?: boolean;
  allow_chat_draft_prs?: boolean;
  allow_workflow_and_lockfile_fixes?: boolean;
  auto_investigate_ci: boolean;
  auto_generate_patches: boolean;
}

export interface WorkspaceSandboxPreferences {
  default_runtime: "docker" | "local_isolated";
  max_cpu_cores: number;
  max_memory_mb: number;
  task_timeout_seconds: number;
  network_restricted: boolean;
  auto_cleanup_sandboxes: boolean;
  auto_cleanup_snapshots: boolean;
  workspace_base_path: string;
}

export interface WorkspacePreferencesData {
  agent: WorkspaceAgentPreferences;
  personalization: {
    shared_instructions: string;
    shared_provider_order: string[];
  };
  sandbox: WorkspaceSandboxPreferences;
}

export interface PreferencesEnvelope<T> {
  scope: string;
  version: number;
  preferences: T;
  updated_at: string;
}

export interface NotificationPreferencesData {
  channels: {
    in_app: boolean;
    desktop_native: boolean;
    email: boolean;
  };
  events: {
    agent_task_completed: boolean;
    agent_failed: boolean;
    human_approval_required: boolean;
    ci_pipeline_failure: boolean;
    critical_vulnerability: boolean;
    security_scan_completed: boolean;
    repo_connection_lost: boolean;
    monitoring_failure: boolean;
    draft_pr_created: boolean;
  };
  min_severity: "info" | "warning" | "high" | "critical";
  frequency: "realtime" | "digest";
  quiet_hours: {
    enabled: boolean;
    start: string;
    end: string;
  };
  repo_overrides: Record<string, { muted?: boolean }>;
  email_configured?: boolean;
}

export interface NotificationRecordItem {
  id: string;
  workspace_id?: string | null;
  repo_id?: string | null;
  event_type: string;
  severity: string;
  title: string;
  message: string;
  is_read: boolean;
  read_at?: string | null;
  created_at: string;
}

export interface NotificationsListResponse {
  items: NotificationRecordItem[];
  unread_count: number;
  email_configured: boolean;
}

export interface ShortcutsEnvelope {
  version: number;
  bindings: Record<string, string>;
  defaults: Record<string, string>;
  updated_at: string;
}

export interface AccountProfile {
  id: string;
  display_name: string;
  email?: string | null;
  avatar_url?: string | null;
  github_user_id?: number | null;
  github_username?: string | null;
  supabase_user_id?: string | null;
  sign_in_provider: string;
  linked_providers: string[];
  created_at: string;
  workspaces: { workspace_id: string; workspace_name: string; role: string }[];
}

export interface AuthSessionItem {
  id: string;
  method: string;
  user_agent?: string | null;
  ip_address?: string | null;
  created_at: string;
  last_seen_at: string;
  expires_at: string;
  revoked_at?: string | null;
  is_current: boolean;
}

export interface AuditEventRecord {
  id: number;
  workspace_id?: string | null;
  repo_id?: string | null;
  run_id?: string | null;
  actor_type: string;
  actor_id: string;
  action: string;
  decision: string;
  metadata: Record<string, unknown>;
  occurred_at: string;
}

export interface ExportJobSummary {
  id: string;
  kind: string;
  status: string;
  sha256: string;
  size_bytes: number;
  created_at: string;
  completed_at?: string | null;
}

export interface DeviceRegistrationItem {
  id: string;
  device_id: string;
  device_name: string;
  platform: string;
  app_version: string;
  preferences: Record<string, unknown>;
  last_seen_at: string;
  created_at: string;
}

export interface UsageSummary {
  billing_configured: boolean;
  plan?: string | null;
  tasks_total: number;
  runs_total: number;
  security_scans_total: number;
  sessions_total: number;
  messages_total: number;
  measured_cost_usd: number;
  token_usage_tracked: boolean;
  budget_limit_usd?: number | null;
  notice: string;
}

export interface DeviceLocalSettings {
  device_id: string;
  device_name: string;
  launch_on_startup: boolean;
  start_minimized: boolean;
  close_to_tray: boolean;
  preferred_runtime: "docker" | "local_isolated";
  local_workspace_path: string;
  storage_limit_mb: number;
  auto_cleanup_snapshots: boolean;
  auto_cleanup_days: number;
  autostart_supported: boolean;
  close_to_tray_supported: boolean;
}

export interface DeviceStorageStats {
  snapshots_dir: string;
  snapshots_bytes: number;
  snapshot_count: number;
  config_dir: string;
  temp_bytes: number;
}
