export type SettingsSectionId =
  | "profile"
  | "account"
  | "general"
  | "appearance"
  | "notifications"
  | "personalization"
  | "shortcuts"
  | "github"
  | "agents"
  | "monitoring"
  | "sandbox"
  | "models"
  | "data"
  | "storage"
  | "audit"
  | "usage";

export interface SettingsCategoryMeta {
  id: SettingsSectionId;
  label: string;
  description: string;
  group: "Account & Security" | "Workspace & Experience" | "Engineering & Automation" | "Data, Audit & Usage";
  keywords: string[];
  adminOnly?: boolean;
}

export interface SettingsSearchEntry {
  id: string;
  section: SettingsSectionId;
  title: string;
  description: string;
  category: string;
  keywords: string[];
  platform?: "all" | "desktop" | "web";
  requiresAdmin?: boolean;
}

export const SETTINGS_CATEGORIES: SettingsCategoryMeta[] = [
  {
    id: "profile",
    label: "Account Profile",
    description: "Manage your display name, avatar, linked identities, and workspace memberships.",
    group: "Account & Security",
    keywords: ["name", "avatar", "email", "google", "github", "identity", "workspace", "created"],
  },
  {
    id: "account",
    label: "Security & Sessions",
    description: "Inspect active ORION sessions, device details, and revoke access immediately.",
    group: "Account & Security",
    keywords: ["sessions", "revoke", "logout", "sign out", "security", "device", "tokens"],
  },
  {
    id: "general",
    label: "General",
    description: "Default mode, workspace, repository, language, timestamps, and desktop startup behavior.",
    group: "Workspace & Experience",
    keywords: ["mode", "chat", "work", "language", "timestamp", "autosave", "startup", "tray", "minimized"],
  },
  {
    id: "appearance",
    label: "Appearance",
    description: "Color mode, theme presets, accent colors, bundled Inter typography, density, and motion.",
    group: "Workspace & Experience",
    keywords: ["theme", "dark", "light", "system", "accent", "color", "font", "inter", "density", "contrast", "json"],
  },
  {
    id: "notifications",
    label: "Notifications",
    description: "In-app notification center, desktop alerts, quiet hours, and per-repository rules.",
    group: "Workspace & Experience",
    keywords: ["alerts", "bell", "desktop notifications", "email", "quiet hours", "unread", "severity"],
  },
  {
    id: "personalization",
    label: "Personalization",
    description: "Custom agent instructions, coding conventions, verbosity, reasoning effort, and defaults.",
    group: "Workspace & Experience",
    keywords: ["instructions", "prompt", "style", "python", "typescript", "verbosity", "reasoning", "fallback"],
  },
  {
    id: "shortcuts",
    label: "Keyboard Shortcuts",
    description: "Searchable command shortcuts, custom keybindings, and conflict detection.",
    group: "Workspace & Experience",
    keywords: ["keys", "hotkeys", "keybindings", "palette", "ctrl", "alt", "reset"],
  },
  {
    id: "github",
    label: "GitHub & Repositories",
    description: "GitHub App installation health, organizations, repository enrollment, and branch sync.",
    group: "Engineering & Automation",
    keywords: ["github", "app", "installation", "repo", "organizations", "permissions", "sync", "disconnect"],
  },
  {
    id: "agents",
    label: "Autonomous Agents",
    description: "Autonomy profiles, file/terminal execution permissions, budgets, workflows, and stop controls.",
    group: "Engineering & Automation",
    keywords: ["autonomy", "permissions", "budget", "cost", "runtime", "ci", "draft pr", "approval", "emergency stop"],
    requiresAdmin: false,
  },
  {
    id: "monitoring",
    label: "Security Monitoring",
    description: "Configure continuous push, PR, and scheduled scanning rules backed by your Security database.",
    group: "Engineering & Automation",
    keywords: ["scanner", "sast", "sca", "secrets", "schedule", "branches", "scan now", "monitoring"],
  },
  {
    id: "sandbox",
    label: "Sandbox & Execution",
    description: "Docker runtime health, hosted vs local execution, resource caps, and backend connection.",
    group: "Engineering & Automation",
    keywords: ["docker", "sandbox", "runtime", "cpu", "memory", "timeout", "network", "backend", "port 8000"],
  },
  {
    id: "models",
    label: "Models & Credentials",
    description: "Manage encrypted AI provider keys, connection tests, fallback ordering, and diagnostics.",
    group: "Engineering & Automation",
    keywords: ["api key", "gemini", "openrouter", "groq", "cloudflare", "anthropic", "openai", "ollama", "test"],
  },
  {
    id: "data",
    label: "Data Management",
    description: "Export sanitized chats, settings, and tasks; archive or delete conversations; retention rules.",
    group: "Data, Audit & Usage",
    keywords: ["export", "archive", "delete", "clear history", "retention", "account deletion"],
  },
  {
    id: "storage",
    label: "Device Storage",
    description: "Inspect cached repository snapshots and local storage usage, and safely clear ORION cache.",
    group: "Data, Audit & Usage",
    keywords: ["cache", "snapshots", "disk", "storage", "cleanup", "local", "limit"],
  },
  {
    id: "audit",
    label: "Audit Logs",
    description: "Append-only security, approval, credential, and agent execution audit trail with exports.",
    group: "Data, Audit & Usage",
    keywords: ["audit", "trail", "events", "approvals", "actions", "filter", "export"],
  },
  {
    id: "usage",
    label: "Usage & Billing",
    description: "Measured run cost, task/scan execution counts, workspace budget limits, and billing status.",
    group: "Data, Audit & Usage",
    keywords: ["usage", "cost", "tokens", "runs", "billing", "budget", "plan"],
  },
].map((c) => ({ ...c, requiresAdmin: undefined })) as SettingsCategoryMeta[];

export const SETTINGS_SEARCH_INDEX: SettingsSearchEntry[] = [
  // Profile
  { id: "display-name", section: "profile", title: "Display Name & Avatar", description: "Edit your profile name and HTTPS avatar URL.", category: "Account Profile", keywords: ["name", "avatar", "photo", "profile"] },
  { id: "linked-accounts", section: "profile", title: "Linked Identity Providers", description: "View connected Supabase and GitHub accounts.", category: "Account Profile", keywords: ["google", "github", "oauth", "supabase", "email"] },
  // Account & Sessions
  { id: "active-sessions", section: "account", title: "Active ORION Sessions", description: "Inspect active devices, user agents, and revoke sessions.", category: "Security & Sessions", keywords: ["sessions", "devices", "browser", "revoke", "sign out"] },
  { id: "revoke-all-sessions", section: "account", title: "Sign Out Everywhere", description: "Revoke all active ORION server sessions immediately.", category: "Security & Sessions", keywords: ["sign out all", "revoke all", "emergency", "logout"] },
  // General
  { id: "default-mode", section: "general", title: "Default Chat / Work Mode", description: "Choose whether new conversations start in Chat or Work mode.", category: "General", keywords: ["chat", "work", "startup", "default mode"] },
  { id: "default-workspace-repo", section: "general", title: "Default Workspace & Repository", description: "Preselect your preferred workspace and repository.", category: "General", keywords: ["workspace", "repository", "default repo"] },
  { id: "timestamp-format", section: "general", title: "Language & Timestamp Format", description: "Configure UI language and relative/24h/12h timestamps.", category: "General", keywords: ["language", "time", "date", "format"] },
  { id: "desktop-startup", section: "general", title: "Launch on System Startup", description: "Start ORION automatically when signing in to Windows.", category: "General", keywords: ["startup", "windows", "autostart", "boot", "minimized", "tray"], platform: "desktop" },
  // Appearance
  { id: "color-mode", section: "appearance", title: "Color Mode (Light / Dark / System)", description: "Switch color scheme or match operating system.", category: "Appearance", keywords: ["light", "dark", "system", "mode", "theme"] },
  { id: "theme-presets", section: "appearance", title: "Theme Presets", description: "Choose ORION Default, ChatGPT Neutral, Linear, GitHub Dark, Catppuccin, Dracula, or Gruvbox.", category: "Appearance", keywords: ["preset", "dracula", "catppuccin", "gruvbox", "linear", "github"] },
  { id: "custom-colors", section: "appearance", title: "Accent, Background & Foreground Colors", description: "Customize hex colors with automatic WCAG contrast validation.", category: "Appearance", keywords: ["accent", "background", "foreground", "contrast", "picker"] },
  { id: "typography-density", section: "appearance", title: "Font Family, Size & Density", description: "Configure bundled Inter font, size scale, spacing density, and reduced motion.", category: "Appearance", keywords: ["inter", "font", "size", "compact", "spacious", "reduced motion"] },
  { id: "theme-json", section: "appearance", title: "Import / Export Theme JSON", description: "Export current theme or import a validated JSON theme.", category: "Appearance", keywords: ["json", "import", "export", "restore defaults"] },
  // Notifications
  { id: "notification-center", section: "notifications", title: "In-App Notification Center", description: "View backend-generated task, approval, and scan alerts.", category: "Notifications", keywords: ["inbox", "alerts", "unread", "read"] },
  { id: "notification-events", section: "notifications", title: "Event & Desktop Notification Rules", description: "Toggle task failures, approvals, critical findings, and desktop notifications.", category: "Notifications", keywords: ["desktop", "email", "quiet hours", "severity", "ci", "vulnerability"] },
  // Personalization
  { id: "custom-instructions", section: "personalization", title: "Custom Agent Instructions", description: "Personal and workspace coding instructions (bounded as untrusted preferences).", category: "Personalization", keywords: ["instructions", "prompt", "system", "conventions", "style"] },
  { id: "model-personalization", section: "personalization", title: "Verbosity, Reasoning & Default Model", description: "Set coding languages, test-before-change, verbosity, and default model.", category: "Personalization", keywords: ["verbosity", "reasoning", "python", "typescript", "test"] },
  // Shortcuts
  { id: "shortcut-bindings", section: "shortcuts", title: "Keyboard Shortcut Bindings", description: "View and customize shortcuts with conflict detection.", category: "Keyboard Shortcuts", keywords: ["hotkey", "keybinding", "shortcut", "reset", "conflict"] },
  // GitHub
  { id: "github-app-status", section: "github", title: "GitHub App & Account Connection", description: "Inspect GitHub App status, installation count, and reconnect actions.", category: "GitHub & Repositories", keywords: ["github", "installation", "oauth", "token", "permissions"] },
  { id: "repo-enrollment", section: "github", title: "Repository Enrollment & Sync", description: "Sync repositories and toggle workspace automation enablement.", category: "GitHub & Repositories", keywords: ["sync", "repositories", "enable", "branch"] },
  // Agents
  { id: "autonomy-profile", section: "agents", title: "Autonomy Level & Sandbox Permissions", description: "Configure Read-Only, Suggest, Sandbox, or Approval-Controlled automation.", category: "Autonomous Agents", keywords: ["autonomy", "read only", "terminal", "write", "approval"], requiresAdmin: true },
  { id: "agent-budgets", section: "agents", title: "Concurrency, Runtime & Cost Budgets", description: "Limit concurrent tasks, max runtime, retries, and AI cost cap.", category: "Autonomous Agents", keywords: ["budget", "cost", "timeout", "retries", "workflows", "emergency stop"], requiresAdmin: true },
  // Monitoring
  { id: "monitoring-config", section: "monitoring", title: "Continuous Repository Monitoring", description: "Enable push, PR, and scheduled scans with scanner selection.", category: "Security Monitoring", keywords: ["sast", "sca", "secrets", "schedule", "push", "pr", "scan now"] },
  // Sandbox
  { id: "docker-runtime", section: "sandbox", title: "Docker Runtime & Execution Health", description: "Check live Docker availability and select hosted vs local runtime.", category: "Sandbox & Execution", keywords: ["docker", "container", "local", "hosted", "health", "sandbox"] },
  { id: "sandbox-limits", section: "sandbox", title: "CPU, Memory, Timeout & Backend Target", description: "Configure container limits, network isolation, and API server URL.", category: "Sandbox & Execution", keywords: ["cpu", "memory", "timeout", "network", "url", "port", "8000"] },
  // Models
  { id: "provider-keys", section: "models", title: "AI Provider Keys & Diagnostics", description: "Configure, test, replace, or remove encrypted LLM provider keys.", category: "Models & Credentials", keywords: ["gemini", "openrouter", "groq", "cloudflare", "openai", "anthropic", "ollama", "key"] },
  { id: "fallback-order", section: "models", title: "Model Fallback Order", description: "Configure fallback sequence across registered providers.", category: "Models & Credentials", keywords: ["fallback", "routing", "default model", "provider"] },
  // Data
  { id: "data-exports", section: "data", title: "Export Chats, Settings & Tasks", description: "Generate sanitized JSON bundles without credentials.", category: "Data Management", keywords: ["export", "download", "backup", "json"] },
  { id: "conversation-cleanup", section: "data", title: "Archive or Delete Conversations", description: "Archive sessions or permanently delete selected/all history.", category: "Data Management", keywords: ["archive", "delete", "clear history", "account deletion"] },
  // Storage
  { id: "snapshot-cache", section: "storage", title: "Snapshot Cache & Disk Cleanup", description: "Inspect cached snapshot size and clear ORION temporary files.", category: "Device Storage", keywords: ["snapshot", "cache", "disk", "cleanup", "storage", "mb"] },
  // Audit
  { id: "audit-trail", section: "audit", title: "Workspace Audit Events", description: "Filter and export sanitized agent, approval, policy, and auth events.", category: "Audit Logs", keywords: ["audit", "log", "events", "filter", "export"] },
  // Usage
  { id: "usage-summary", section: "usage", title: "Measured Execution Usage & Budgets", description: "View real task, scan, and run cost counts alongside workspace budget caps.", category: "Usage & Billing", keywords: ["usage", "cost", "billing", "plan", "runs", "budget"] },
];

export function isValidSectionId(val: string | null | undefined): val is SettingsSectionId {
  return Boolean(val && SETTINGS_CATEGORIES.some((c) => c.id === val));
}
