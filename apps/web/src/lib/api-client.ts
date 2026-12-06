/**
 * ORION Typed API Client for Next.js web application (Deliverables P0-03, P4-01..P4-04).
 */

import {
  ApprovalRequest,
  CIRun,
  CurrentUser,
  ExecCommandResult,
  FindingResponse,
  GitHubConnection,
  GitHubHealth,
  GitHubInstallation,
  HealthResponse,
  InstallationSetup,
  MessageRecord,
  RemediationProposalResponse,
  RepoPolicySpec,
  RepoSecurityOverview,
  RepositoryAutomation,
  RepositorySummary,
  ScanResponse,
  SecurityOverview,
  SessionSummary,
  TaskDetail,
  TaskSummary,
  TerminalSessionInfo,
  WorkspaceFileContent,
  WorkspaceFileNode,
  WorkspaceRuntimeStatus,
} from "../types/contracts";
import type {
  AccountProfile,
  AuditEventRecord,
  AuthSessionItem,
  DeviceRegistrationItem,
  ExportJobSummary,
  NotificationPreferencesData,
  NotificationsListResponse,
  PreferencesEnvelope,
  ShortcutsEnvelope,
  UsageSummary,
  UserPreferencesData,
  WorkspacePreferencesData,
} from "../types/settings";

import { getSupabaseAccessToken } from "./supabase";

export function resolveApiBaseUrl(): string {
  const envUrl = process.env.NEXT_PUBLIC_API_BASE_URL;
  if (typeof window !== "undefined") {
    const cached = localStorage.getItem("orion_active_api_url");
    if (cached) {
      return cached.replace(/\/+$/, "");
    }
  }
  return (envUrl || "http://127.0.0.1:8000").replace(/\/+$/, "");
}

export const DEFAULT_API_BASE_URL = resolveApiBaseUrl();
import { AUTH_ME_PATH, AUTH_LOGOUT_PATH, GITHUB_HEALTH_PATH, GITHUB_SETUP_START_PATH, GITHUB_SETUP_IMPORT_PATH, GitHubSetupRequest, GitHubSetupResponse, GitHubImportRequest, GitHubImportResponse } from "../types/api-generated";

export class ApiError extends Error {
  constructor(message: string, public status: number) { super(message); }
}

export class OrionApiClient {
  private _baseUrl?: string;

  constructor(baseUrl?: string) {
    if (baseUrl) {
      this._baseUrl = baseUrl;
    }
  }

  get baseUrl(): string {
    return this._baseUrl || resolveApiBaseUrl();
  }

  set baseUrl(val: string) {
    this._baseUrl = val;
    if (typeof window !== "undefined") {
      try {
        localStorage.setItem("orion_active_api_url", val);
      } catch {
        // Ignore localStorage quota or access errors
      }
    }
  }

  /** Drops a cached backend override and falls back to the configured default URL. */
  resetBaseUrl(): string {
    this._baseUrl = undefined;
    if (typeof window !== "undefined") {
      try {
        localStorage.removeItem("orion_active_api_url");
      } catch {
        // Ignore localStorage quota or access errors
      }
    }
    return this.baseUrl;
  }

  async startGitHubAppSetup(body: GitHubSetupRequest): Promise<GitHubSetupResponse> {
    const response = await this.fetchAuth(this.resolveUrl(GITHUB_SETUP_START_PATH), {
      method: "POST",
      body: JSON.stringify(body),
    });
    return response.json();
  }

  async importGitHubApp(body: GitHubImportRequest): Promise<GitHubImportResponse> {
    const response = await this.fetchAuth(this.resolveUrl(GITHUB_SETUP_IMPORT_PATH), {
      method: "POST", body: JSON.stringify(body),
    });
    return response.json();
  }

  async getHealth(): Promise<HealthResponse> {
    const res = await this.fetchAuth(this.resolveUrl("/health/live"));
    if (!res.ok) {
      throw new Error(`Health check failed with status ${res.status}`);
    }
    return res.json();
  }

  async listTasks(repoId?: string, status?: string): Promise<TaskSummary[]> {
    const url = this.resolveUrl("/api/v1/tasks", { repo_id: repoId, status });
    const res = await this.fetchAuth(url);
    if (!res.ok) {
      throw new Error(`Failed to list tasks: ${res.statusText}`);
    }
    return res.json();
  }

  async getTask(taskId: string): Promise<TaskDetail> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/tasks/${taskId}`));
    if (!res.ok) {
      throw new Error(`Failed to get task ${taskId}: ${res.statusText}`);
    }
    return res.json();
  }

  async cancelTask(taskId: string): Promise<{ status: string; task_id: string }> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/tasks/${taskId}/cancel`), {
      method: "POST",
    });
    if (!res.ok) {
      throw new Error(`Failed to cancel task ${taskId}: ${res.statusText}`);
    }
    return res.json();
  }

  async listApprovals(): Promise<ApprovalRequest[]> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/approvals"));
    if (!res.ok) {
      throw new Error(`Failed to list approvals: ${res.statusText}`);
    }
    return res.json();
  }

  async decideApproval(
    approvalId: string,
    decision: "approved" | "rejected",
    reason?: string
  ): Promise<ApprovalRequest> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/approvals/${approvalId}/decision`), {
      method: "POST",
      body: JSON.stringify({ decision, reason }),
    });
    if (!res.ok) {
      throw new Error(`Failed to submit approval decision: ${res.statusText}`);
    }
    return res.json();
  }

  async listRepos(workspaceId?: string): Promise<RepositorySummary[]> {
    const path = workspaceId && workspaceId !== "default-workspace"
      ? `/api/v1/workspaces/${workspaceId}/repos`
      : `/api/v1/repos`;
    const res = await this.fetchAuth(this.resolveUrl(path));
    if (!res.ok) {
      throw new Error(`Failed to list repositories: ${res.statusText}`);
    }
    return res.json();
  }

  async enableRepo(repoId: string): Promise<RepositorySummary> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/repos/${repoId}/enable`), {
      method: "POST",
    });
    if (!res.ok) {
      throw new Error(`Failed to enable repository: ${res.statusText}`);
    }
    return res.json();
  }

  async disableRepo(repoId: string): Promise<RepositorySummary> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/repos/${repoId}/disable`), {
      method: "POST",
    });
    if (!res.ok) {
      throw new Error(`Failed to disable repository: ${res.statusText}`);
    }
    return res.json();
  }

  async getRepoPolicy(repoId: string): Promise<RepoPolicySpec> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/repos/${repoId}/policy`));
    if (!res.ok) {
      throw new Error(`Failed to get policy: ${res.statusText}`);
    }
    return res.json();
  }

  async updateRepoPolicy(repoId: string, policy: RepoPolicySpec): Promise<RepoPolicySpec> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/repos/${repoId}/policy`), {
      method: "PUT",
      body: JSON.stringify(policy),
    });
    if (!res.ok) {
      throw new Error(`Failed to update policy: ${res.statusText}`);
    }
    return res.json();
  }

  getTaskEventsUrl(taskId: string): string {
    return this.resolveUrl(`/api/v1/tasks/${taskId}/events`, { follow: "true" });
  }

  private resolveUrl(path: string, params?: Record<string, string | undefined>): string {
    const base = this.baseUrl || (typeof window !== "undefined" ? window.location.origin : "http://127.0.0.1:8000");
    const full = path.startsWith("http://") || path.startsWith("https://")
      ? path
      : `${base.replace(/\/+$/, "")}/${path.replace(/^\/+/, "")}`;
    const url = new URL(full, typeof window !== "undefined" ? window.location.origin : "http://127.0.0.1:8000");
    if (params) {
      for (const [k, v] of Object.entries(params)) {
        if (v !== undefined && v !== null && v !== "") {
          url.searchParams.append(k, v);
        }
      }
    }
    return url.toString();
  }

  // --- Interactive Sessions & Workspace APIs ---

  private async fetchAuth(url: string, init?: RequestInit): Promise<Response> {
    const headers: Record<string, string> = {
      "Content-Type": "application/json",
      ...(init?.headers as Record<string, string> || {}),
    };

    if (!headers["Authorization"]) {
      const sbToken = getSupabaseAccessToken();
      const desktopToken =
        typeof localStorage !== "undefined"
          ? localStorage.getItem("orion_desktop_session_token")
          : null;
      const bearer = sbToken || desktopToken;
      if (bearer) {
        headers["Authorization"] = `Bearer ${bearer}`;
      }
    }

    const method = (init?.method || "GET").toUpperCase();
    if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
      let csrfToken: string | null = null;
      if (typeof document !== "undefined") {
        const match = document.cookie.match(/(?:^|;\s*)orion_csrf=([^;]+)/);
        if (match) {
          csrfToken = decodeURIComponent(match[1]);
        }
      }
      if (!csrfToken && typeof localStorage !== "undefined") {
        csrfToken = localStorage.getItem("orion_csrf_token");
      }
      if (csrfToken) {
        headers["X-CSRF-Token"] = csrfToken;
      }
    }

    const opts: RequestInit = {
      ...init,
      credentials: "include",
      signal: init?.signal ?? AbortSignal.timeout(180000),
      headers,
    };
    let response: Response;
    try {
      response = await fetch(url, { ...opts, cache: "no-store" });
    } catch (err: unknown) {
      if (err instanceof Error) {
        const isTimeout =
          err.name === "TimeoutError" ||
          err.name === "AbortError" ||
          opts.signal?.aborted ||
          (err as { cause?: Error })?.cause?.name === "TimeoutError" ||
          (err as { cause?: Error })?.cause?.name === "AbortError";

        if (isTimeout) {
          throw new Error(
            "Request timed out waiting for AI model response. Please check model provider latency or select another model in the dropdown."
          );
        }

        if (err.name === "TypeError" || err.message.toLowerCase().includes("fetch")) {
          throw new Error(
            `Cannot connect to ORION API server at ${this.baseUrl}. Please verify the configured backend is running or update Backend Target Settings.`
          );
        }
      }
      throw err;
    }

    if (!response.ok) {
      const body = await response.clone().json().catch(() => null);
      const detail = body?.detail;
      const message = typeof detail === "string" ? detail
        : detail?.message ? `${detail.code || "API_ERROR"}: ${detail.message}${detail.github_status ? ` (GitHub HTTP ${detail.github_status})` : ""}`
        : `API request failed (HTTP ${response.status})`;
      throw new ApiError(message, response.status);
    }
    return response;
  }

  async listSessions(repoId?: string, search?: string): Promise<SessionSummary[]> {
    const url = this.resolveUrl("/api/v1/sessions", { repo_id: repoId, search });
    const res = await this.fetchAuth(url);
    if (!res.ok) throw new Error(`Failed to list sessions: ${res.statusText}`);
    return res.json();
  }

  async createSession(data: {
    title?: string;
    workspace_id?: string;
    repo_id?: string | null;
    model?: string;
    mode?: string;
    permission_profile?: string;
    initial_prompt?: string;
  }): Promise<SessionSummary> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/sessions"), {
      method: "POST",
      body: JSON.stringify(data),
    });
    if (!res.ok) throw new Error(`Failed to create session: ${res.statusText}`);
    return res.json();
  }

  async getSession(sessionId: string): Promise<SessionSummary> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/sessions/${sessionId}`));
    if (!res.ok) throw new Error(`Failed to get session: ${res.statusText}`);
    return res.json();
  }

  async updateSession(sessionId: string, data: { title?: string; mode?: string }): Promise<SessionSummary> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/sessions/${sessionId}`), {
      method: "PATCH",
      body: JSON.stringify(data),
    });
    if (!res.ok) throw new Error(`Failed to update session: ${res.statusText}`);
    return res.json();
  }

  async deleteSession(sessionId: string): Promise<void> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/sessions/${sessionId}`), {
      method: "DELETE",
    });
    if (!res.ok && res.status !== 204) throw new Error(`Failed to delete session: ${res.statusText}`);
  }

  async listMessages(sessionId: string): Promise<MessageRecord[]> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/sessions/${sessionId}/messages`));
    if (!res.ok) throw new Error(`Failed to get messages: ${res.statusText}`);
    return res.json();
  }

  async postMessage(sessionId: string, content: string, role: string = "user", model?: string): Promise<MessageRecord> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/sessions/${sessionId}/messages`), {
      method: "POST",
      body: JSON.stringify(model ? { content, role, model } : { content, role }),
    });
    if (!res.ok) throw new Error(`Failed to post message: ${res.statusText}`);
    return res.json();
  }

  async decideChatDraftPr(
    sessionId: string,
    messageId: string,
    decision: "approve" | "reject",
    overrides?: { title?: string; body?: string },
  ): Promise<MessageRecord> {
    const res = await this.fetchAuth(
      this.resolveUrl(`/api/v1/sessions/${sessionId}/messages/${messageId}/draft-pr`),
      {
        method: "POST",
        body: JSON.stringify({ decision, ...overrides }),
      },
    );
    if (!res.ok) {
      let detail = res.statusText;
      try {
        const errJson = (await res.json()) as { detail?: unknown };
        if (typeof errJson?.detail === "string") detail = errJson.detail;
      } catch {
        // Fallback to statusText
      }
      throw new Error(detail || `Draft PR ${decision} failed`);
    }
    return res.json();
  }

  async getWorkspaceFiles(workspaceId: string): Promise<WorkspaceFileNode[]> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/workspaces/${workspaceId}/files`));
    if (!res.ok) throw new Error(`Failed to get files: ${res.statusText}`);
    return res.json();
  }

  async getSessionSourceTree(sessionId: string): Promise<{ commit_sha: string; files: WorkspaceFileNode[] }> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/sessions/${sessionId}/source/tree`));
    if (!res.ok) throw new Error(`Failed to load source tree: ${res.statusText}`);
    const payload = (await res.json()) as {
      commit_sha: string;
      files: { path: string; size?: number }[];
    };

    const rootChildren: WorkspaceFileNode[] = [];
    const dirMap = new Map<string, WorkspaceFileNode>();

    const getOrCreateDir = (parts: string[]): WorkspaceFileNode[] => {
      let current = rootChildren;
      let acc = "";
      for (const seg of parts) {
        acc = acc ? `${acc}/${seg}` : seg;
        let dir = dirMap.get(acc);
        if (!dir) {
          dir = { name: seg, path: acc, type: "directory", children: [] };
          dirMap.set(acc, dir);
          current.push(dir);
        }
        current = dir.children || (dir.children = []);
      }
      return current;
    };

    for (const entry of payload.files || []) {
      const parts = entry.path.split("/").filter(Boolean);
      const name = parts.pop();
      if (!name) continue;
      const parentList = getOrCreateDir(parts);
      parentList.push({ name, path: entry.path, type: "file" });
    }

    const sortNodes = (nodes: WorkspaceFileNode[]) => {
      nodes.sort((a, b) => {
        if (a.type !== b.type) return a.type === "directory" ? -1 : 1;
        return a.name.localeCompare(b.name);
      });
      for (const n of nodes) {
        if (n.children?.length) sortNodes(n.children);
      }
    };
    sortNodes(rootChildren);
    return { commit_sha: payload.commit_sha, files: rootChildren };
  }

  async getSessionSourceContent(sessionId: string, path: string): Promise<WorkspaceFileContent> {
    const res = await this.fetchAuth(
      this.resolveUrl(`/api/v1/sessions/${sessionId}/source/content`, { path })
    );
    if (!res.ok) throw new Error(`Failed to read source file: ${res.statusText}`);
    const data = (await res.json()) as {
      path: string;
      blob_sha?: string;
      bytes?: number;
      content: string;
    };
    return {
      path: data.path,
      content: data.content,
      size: data.bytes ?? data.content.length,
      sha256: data.blob_sha || "",
      is_binary: false,
    };
  }

  async getWorkspaceRuntimeStatus(workspaceId: string): Promise<WorkspaceRuntimeStatus> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/workspaces/${workspaceId}/runtime`));
    if (!res.ok) throw new Error(`Failed to load runtime status: ${res.statusText}`);
    return res.json();
  }

  async initWorkspaceRuntime(workspaceId: string): Promise<{ sandbox_id: string; status: string; branch?: string; pinned_commit_sha?: string }> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/workspaces/${workspaceId}/runtime/init`), {
      method: "POST",
    });
    if (!res.ok) throw new Error(`Failed to initialize sandbox runtime: ${res.statusText}`);
    return res.json();
  }

  async searchWorkspaceFiles(workspaceId: string, query: string): Promise<{ path: string; line: number; text: string }[]> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/workspaces/${workspaceId}/files/search`, { q: query }));
    if (!res.ok) throw new Error(`Failed to search files: ${res.statusText}`);
    return res.json();
  }

  async readWorkspaceFile(workspaceId: string, path: string): Promise<WorkspaceFileContent> {
    const url = this.resolveUrl(`/api/v1/workspaces/${workspaceId}/files/content`, { path });
    const res = await this.fetchAuth(url);
    if (!res.ok) throw new Error(`Failed to read file: ${res.statusText}`);
    return res.json();
  }

  async saveWorkspaceFile(
    workspaceId: string,
    path: string,
    content: string,
    expectedSha256?: string
  ): Promise<{ path: string; success: boolean; sha256?: string }> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/workspaces/${workspaceId}/files/content`), {
      method: "PUT",
      body: JSON.stringify({ path, content, expected_sha256: expectedSha256 }),
    });
    if (!res.ok) throw new Error(`Failed to save file: ${res.statusText}`);
    return res.json();
  }

  async createWorkspaceEntry(
    workspaceId: string,
    path: string,
    type: "file" | "directory" = "file",
    content: string = ""
  ): Promise<{ path: string; type: string; created: boolean; sha256?: string }> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/workspaces/${workspaceId}/files/create`), {
      method: "POST",
      body: JSON.stringify({ path, type, content }),
    });
    if (!res.ok) throw new Error(`Failed to create entry: ${res.statusText}`);
    return res.json();
  }

  async renameWorkspaceEntry(
    workspaceId: string,
    oldPath: string,
    newPath: string
  ): Promise<{ old_path: string; new_path: string; renamed: boolean }> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/workspaces/${workspaceId}/files/rename`), {
      method: "POST",
      body: JSON.stringify({ old_path: oldPath, new_path: newPath }),
    });
    if (!res.ok) throw new Error(`Failed to rename entry: ${res.statusText}`);
    return res.json();
  }

  async duplicateWorkspaceEntry(
    workspaceId: string,
    sourcePath: string,
    targetPath: string
  ): Promise<{ source_path: string; target_path: string; duplicated: boolean }> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/workspaces/${workspaceId}/files/duplicate`), {
      method: "POST",
      body: JSON.stringify({ source_path: sourcePath, target_path: targetPath }),
    });
    if (!res.ok) throw new Error(`Failed to duplicate entry: ${res.statusText}`);
    return res.json();
  }

  async deleteWorkspaceEntry(workspaceId: string, path: string): Promise<{ path: string; deleted: boolean }> {
    const url = this.resolveUrl(`/api/v1/workspaces/${workspaceId}/files`, { path });
    const res = await this.fetchAuth(url, { method: "DELETE" });
    if (!res.ok) throw new Error(`Failed to delete entry: ${res.statusText}`);
    return res.json();
  }

  async getWorkspaceGitStatus(workspaceId: string): Promise<Record<string, string>> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/workspaces/${workspaceId}/git/status`));
    if (!res.ok) throw new Error(`Failed to get git status: ${res.statusText}`);
    return res.json();
  }

  async getWorkspaceDiff(workspaceId: string): Promise<{ diff: string }> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/workspaces/${workspaceId}/git/diff`));
    if (!res.ok) throw new Error(`Failed to get diff: ${res.statusText}`);
    return res.json();
  }

  async execWorkspaceTerminal(workspaceId: string, command: string, timeoutSeconds: number = 60): Promise<ExecCommandResult> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/workspaces/${workspaceId}/terminal/exec`), {
      method: "POST",
      body: JSON.stringify({ command, timeout_seconds: timeoutSeconds }),
    });
    if (!res.ok) throw new Error(`Failed to exec command: ${res.statusText}`);
    return res.json();
  }

  async createTerminalSession(workspaceId: string, cols = 120, rows = 32): Promise<TerminalSessionInfo> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/workspaces/${workspaceId}/terminal/sessions`), {
      method: "POST",
      body: JSON.stringify({ cols, rows }),
    });
    if (!res.ok) throw new Error(`Failed to start terminal session: ${res.statusText}`);
    return res.json();
  }

  async listTerminalSessions(workspaceId: string): Promise<TerminalSessionInfo[]> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/workspaces/${workspaceId}/terminal/sessions`));
    if (!res.ok) throw new Error(`Failed to list terminal sessions: ${res.statusText}`);
    return res.json();
  }

  async issueTerminalTicket(workspaceId: string, terminalId: string): Promise<{ ticket: string; terminal_id: string }> {
    const res = await this.fetchAuth(
      this.resolveUrl(`/api/v1/workspaces/${workspaceId}/terminal/sessions/${terminalId}/ticket`),
      { method: "POST" }
    );
    if (!res.ok) throw new Error(`Failed to issue terminal ticket: ${res.statusText}`);
    return res.json();
  }

  resolveTerminalWsUrl(workspaceId: string, ticket: string): string {
    const base = (this.baseUrl || (typeof window !== "undefined" ? window.location.origin : "http://127.0.0.1:8000")).replace(/\/+$/, "");
    const wsBase = base.replace(/^https:\/\//i, "wss://").replace(/^http:\/\//i, "ws://");
    return `${wsBase}/api/v1/workspaces/${workspaceId}/terminal/ws?ticket=${encodeURIComponent(ticket)}`;
  }

  async resizeTerminalSession(workspaceId: string, terminalId: string, cols: number, rows: number): Promise<void> {
    await this.fetchAuth(
      this.resolveUrl(`/api/v1/workspaces/${workspaceId}/terminal/sessions/${terminalId}/resize`),
      { method: "POST", body: JSON.stringify({ cols, rows }) }
    );
  }

  async interruptTerminalSession(workspaceId: string, terminalId: string): Promise<void> {
    await this.fetchAuth(
      this.resolveUrl(`/api/v1/workspaces/${workspaceId}/terminal/sessions/${terminalId}/interrupt`),
      { method: "POST" }
    );
  }

  async closeTerminalSession(workspaceId: string, terminalId: string): Promise<void> {
    await this.fetchAuth(
      this.resolveUrl(`/api/v1/workspaces/${workspaceId}/terminal/sessions/${terminalId}`),
      { method: "DELETE" }
    );
  }

  // --- Model Provider Management ---

  async listProviders(workspaceId?: string): Promise<import("../types/contracts").ProviderInfo[]> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/models", { workspace_id: workspaceId }));
    if (!res.ok) throw new Error(`Failed to list providers: ${res.statusText}`);
    return res.json();
  }

  async discoverProviderModels(
    provider: string,
    workspaceId?: string,
    forceRefresh: boolean = false
  ): Promise<{ provider: string; models: string[]; source: string; verified: boolean; message?: string }> {
    const res = await this.fetchAuth(
      this.resolveUrl(`/api/v1/models/${provider}/discover`, {
        workspace_id: workspaceId,
        force_refresh: forceRefresh ? "true" : undefined,
      }),
      { method: "POST" }
    );
    if (!res.ok) throw new Error(`Failed to discover models: ${res.statusText}`);
    return res.json();
  }

  async testProvider(
    provider: string,
    model?: string,
    apiKey?: string,
    accountId?: string,
    baseUrl?: string,
    extraConfig?: Record<string, unknown>
  ): Promise<{ provider: string; success: boolean; message: string; tested_at?: string }> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/models/test"), {
      method: "POST",
      body: JSON.stringify({
        provider,
        model,
        api_key: apiKey,
        account_id: accountId,
        base_url: baseUrl,
        extra_config: extraConfig,
      }),
    });
    if (!res.ok) throw new Error(`Failed to test provider: ${res.statusText}`);
    return res.json();
  }

  async configureProvider(
    provider: string,
    apiKey: string,
    baseUrl?: string,
    accountId?: string,
    extraConfig?: Record<string, unknown>
  ): Promise<{ provider: string; status: string }> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/models/configure"), {
      method: "POST",
      body: JSON.stringify({
        provider,
        api_key: apiKey,
        base_url: baseUrl,
        account_id: accountId,
        extra_config: extraConfig,
      }),
    });
    if (!res.ok) throw new Error(`Failed to configure provider: ${res.statusText}`);
    return res.json();
  }

  async removeProvider(provider: string, workspaceId?: string): Promise<{ provider: string; status: string }> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/models/${provider}`, { workspace_id: workspaceId }), {
      method: "DELETE",
    });
    if (!res.ok) throw new Error(`Failed to remove provider credential: ${res.statusText}`);
    return res.json();
  }

  async getGithubHealth(): Promise<GitHubHealth> {
    try {
      const res = await this.fetchAuth(this.resolveUrl(GITHUB_HEALTH_PATH));
      const health: GitHubHealth = await res.json();
      if (health.contract_version !== "github-v1") {
        throw new Error("The running API is out of date. Restart the API and web services from this ORION checkout with start.bat.");
      }
      return health;
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) {
        throw new Error("The running API is missing the GitHub health endpoint. Restart the API and web services from this ORION checkout with start.bat.");
      }
      throw error;
    }
  }

  async startGitHubOAuth(redirectUri?: string): Promise<{ authorization_url: string; state: string }> {
    const url = this.resolveUrl("/api/v1/auth/github/start", { redirect_uri: redirectUri });
    const res = await this.fetchAuth(url);
    if (!res.ok) throw new Error(`Failed to initiate GitHub OAuth: ${res.statusText}`);
    return res.json();
  }

  async listGitHubConnections(): Promise<GitHubConnection[]> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/github/connections"));
    if (!res.ok) throw new Error(`Failed to list GitHub connections: ${res.statusText}`);
    return res.json();
  }

  async disconnectGitHubConnection(connectionId: string): Promise<{ status: string }> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/github/connections/${connectionId}/disconnect`), {
      method: "POST",
    });
    if (!res.ok) throw new Error(`Failed to disconnect GitHub account: ${res.statusText}`);
    return res.json();
  }

  async listGitHubInstallations(): Promise<GitHubInstallation[]> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/github/installations"));
    if (!res.ok) throw new Error(`Failed to list GitHub installations: ${res.statusText}`);
    return res.json();
  }

  async getCurrentUser(): Promise<CurrentUser> {
    const res = await this.fetchAuth(this.resolveUrl(AUTH_ME_PATH));
    if (!res.ok) throw new Error(`Failed to load current user: ${res.statusText}`);
    return res.json();
  }

  async logout(): Promise<void> {
    try {
      const res = await this.fetchAuth(this.resolveUrl(AUTH_LOGOUT_PATH), {
        method: "POST",
      });
      if (!res.ok) throw new Error(`Logout failed: ${res.statusText}`);
    } finally {
      if (typeof localStorage !== "undefined") {
        localStorage.removeItem("orion_desktop_session_token");
        localStorage.removeItem("orion_csrf_token");
      }
    }
  }

  async getSupabaseConfig(): Promise<import("../types/contracts").SupabaseConfig> {
    const res = await this.fetchAuth(this.resolveUrl("/auth/supabase/config"));
    if (!res.ok) throw new Error(`Failed to get Supabase config: ${res.statusText}`);
    return res.json();
  }

  async configureSupabase(
    payload: import("../types/contracts").ConfigureSupabasePayload
  ): Promise<{ status: string; supabase_url: string }> {
    const res = await this.fetchAuth(this.resolveUrl("/auth/supabase/configure"), {
      method: "POST",
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error(`Failed to configure Supabase: ${res.statusText}`);
    return res.json();
  }

  async syncSupabaseSession(accessToken: string): Promise<CurrentUser> {
    const res = await this.fetchAuth(this.resolveUrl("/auth/supabase/sync"), {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
      body: JSON.stringify({ access_token: accessToken }),
    });
    if (!res.ok) throw new Error(`Failed to sync Supabase session: ${res.statusText}`);
    const data = await res.json();
    if (typeof localStorage !== "undefined") {
      if (data.csrf_token) {
        localStorage.setItem("orion_csrf_token", data.csrf_token);
      }
      if (data.session_token) {
        localStorage.setItem("orion_desktop_session_token", data.session_token);
      }
    }
    return data.user;
  }

  async initiateDesktopPairing(
    clientChallenge: string
  ): Promise<{ pairing_id: string; authorize_url: string; expires_in_seconds: number; client_secret: string }> {
    const res = await this.fetchAuth(this.resolveUrl("/auth/desktop/pairing/initiate"), {
      method: "POST",
      body: JSON.stringify({ client_challenge: clientChallenge }),
    });
    if (!res.ok) {
      const errBody = await res.json().catch(() => null);
      throw new Error(errBody?.detail || `Failed to initiate desktop pairing: ${res.statusText}`);
    }
    return res.json();
  }

  async exchangeDesktopPairing(
    pairingId: string,
    clientNonce: string,
    code: string,
    clientSecret: string
  ): Promise<CurrentUser> {
    const res = await this.fetchAuth(this.resolveUrl("/auth/desktop/pairing/exchange"), {
      method: "POST",
      body: JSON.stringify({
        pairing_id: pairingId,
        client_nonce: clientNonce,
        code,
        client_secret: clientSecret,
      }),
    });
    if (!res.ok) {
      const errBody = await res.json().catch(() => null);
      throw new Error(errBody?.detail || `Failed to exchange desktop pairing: ${res.statusText}`);
    }
    const data = await res.json();
    if (typeof localStorage !== "undefined") {
      if (data.csrf_token) {
        localStorage.setItem("orion_csrf_token", data.csrf_token);
      }
      if (data.session_token) {
        localStorage.setItem("orion_desktop_session_token", data.session_token);
      }
    }
    return data.user;
  }

  async startInstallationSetup(
    workspaceId: string,
    expectedAccountLogin?: string
  ): Promise<InstallationSetup> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/github/installations/start"), {
      method: "POST",
      body: JSON.stringify({
        workspace_id: workspaceId,
        expected_account_login: expectedAccountLogin || null,
      }),
    });
    if (!res.ok) throw new Error(`Failed to start GitHub App installation: ${res.statusText}`);
    return res.json();
  }

  async listInstallationRepositories(installationId: string): Promise<RepositoryAutomation[]> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/github/installations/${installationId}/repositories`));
    if (!res.ok) throw new Error(`Failed to list installation repositories: ${res.statusText}`);
    return res.json();
  }

  async syncInstallationRepositories(installationId: string): Promise<RepositoryAutomation[]> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/github/installations/${installationId}/sync`), {
      method: "POST",
    });
    if (!res.ok) throw new Error(`Failed to sync installation repositories: ${res.statusText}`);
    return res.json();
  }

  async listAutomationRepositories(): Promise<RepositoryAutomation[]> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/automation/repositories"));
    if (!res.ok) throw new Error(`Failed to list automation repositories: ${res.statusText}`);
    return res.json();
  }

  async enrollRepository(
    repoId: string,
    workspaceId: string,
    options: {
      enable_monitoring?: boolean;
      enable_diagnosis?: boolean;
      enable_repair?: boolean;
      enable_draft_pr?: boolean;
      require_approval?: boolean;
      model_name?: string | null;
      max_runtime_minutes?: number;
      max_cost_usd?: number;
      max_repair_attempts?: number;
      allowed_workflows?: string[];
      allowed_branches?: string[];
    } = {}
  ): Promise<RepositoryAutomation> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/repos/${repoId}/enroll`), {
      method: "POST",
      body: JSON.stringify({ workspace_id: workspaceId, ...options }),
    });
    if (!res.ok) throw new Error(`Failed to enroll repository: ${res.statusText}`);
    return res.json();
  }

  async updateRepositoryAutomation(
    repoId: string,
    updates: Partial<
      Pick<
        RepositoryAutomation,
        | "enable_monitoring"
        | "enable_diagnosis"
        | "enable_repair"
        | "enable_draft_pr"
        | "require_approval"
        | "model_name"
        | "max_runtime_minutes"
        | "max_cost_usd"
        | "max_repair_attempts"
        | "allowed_workflows"
        | "allowed_branches"
      >
    >
  ): Promise<RepositoryAutomation> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/repos/${repoId}/automation`), {
      method: "PATCH",
      body: JSON.stringify(updates),
    });
    if (!res.ok) throw new Error(`Failed to update automation policy: ${res.statusText}`);
    return res.json();
  }

  async emergencyDisableRepo(repoId: string): Promise<RepositorySummary> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/repos/${repoId}/disable`), {
      method: "POST",
    });
    if (!res.ok) throw new Error(`Failed to disable repository: ${res.statusText}`);
    return res.json();
  }

  async listRepoCIRuns(repoId: string): Promise<CIRun[]> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/repos/${repoId}/ci-runs`));
    if (!res.ok) throw new Error(`Failed to list CI runs: ${res.statusText}`);
    return res.json();
  }

  async triggerCIRunRepair(repoId: string, runId: string, headSha?: string): Promise<TaskSummary> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/repos/${repoId}/ci-runs/${runId}/repair`), {
      method: "POST",
      body: JSON.stringify({ head_sha: headSha }),
    });
    if (!res.ok) throw new Error(`Failed to trigger CI repair: ${res.statusText}`);
    return res.json();
  }

  // ---------------------------------------------------------------------------
  // Continuous Vulnerability Intelligence & Security Scans
  // ---------------------------------------------------------------------------

  async getSecurityOverview(): Promise<SecurityOverview> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/security/overview"));
    if (!res.ok) throw new Error(`Failed to fetch security overview: ${res.statusText}`);
    return res.json();
  }

  async getRepoSecurityOverview(repoId: string): Promise<RepoSecurityOverview> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/repos/${repoId}/security/overview`));
    if (!res.ok) throw new Error(`Failed to fetch repository security overview: ${res.statusText}`);
    return res.json();
  }

  async listRepoFindings(
    repoId: string,
    filters?: { severity?: string; category?: string; status?: string; search?: string }
  ): Promise<FindingResponse[]> {
    const url = this.resolveUrl(`/api/v1/repos/${repoId}/security/findings`, filters);
    const res = await this.fetchAuth(url);
    if (!res.ok) throw new Error(`Failed to list findings: ${res.statusText}`);
    return res.json();
  }

  async getFindingDetail(repoId: string, findingId: string): Promise<FindingResponse> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/repos/${repoId}/security/findings/${findingId}`));
    if (!res.ok) throw new Error(`Failed to get finding details: ${res.statusText}`);
    return res.json();
  }

  async triggerRepoScan(repoId: string): Promise<ScanResponse> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/repos/${repoId}/security/scan`), {
      method: "POST",
    });
    if (!res.ok) throw new Error(`Failed to trigger security scan: ${res.statusText}`);
    return res.json();
  }

  async getMonitoringStatus(): Promise<import("../types/api-generated").MonitoringHealth> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/security/monitoring/status"));
    if (!res.ok) throw new Error("Unable to check background monitoring services");
    return res.json();
  }

  async configureMonitoring(
    repoId: string,
    config: { enabled: boolean; auto_repair?: boolean; scan_frequency?: string; monitored_branches?: string[]; active_scanners?: string[] }
  ): Promise<Record<string, unknown>> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/repos/${repoId}/security/enroll`), {
      method: "POST",
      body: JSON.stringify(config),
    });
    if (!res.ok) throw new Error(`Failed to configure continuous monitoring: ${res.statusText}`);
    return res.json();
  }

  async updateFindingStatus(repoId: string, findingId: string, status: string): Promise<Record<string, unknown>> {
    const res = await this.fetchAuth(
      this.resolveUrl(`/api/v1/repos/${repoId}/security/findings/${findingId}/status`),
      {
        method: "POST",
        body: JSON.stringify({ status }),
      }
    );
    if (!res.ok) throw new Error(`Failed to update finding status: ${res.statusText}`);
    return res.json();
  }

  async remediateFinding(repoId: string, findingId: string, retryRunId?: string): Promise<RemediationProposalResponse> {
    const query = retryRunId ? `?retry_run_id=${encodeURIComponent(retryRunId)}` : "";
    const res = await this.fetchAuth(
      this.resolveUrl(`/api/v1/repos/${repoId}/security/findings/${findingId}/remediate${query}`),
      {
        method: "POST",
      }
    );
    if (!res.ok) throw new Error((await res.json()).detail || res.statusText);
    return res.json();
  }

  async listRepoScans(repoId: string): Promise<ScanResponse[]> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/repos/${repoId}/security/scans`));
    if (!res.ok) throw new Error(`Failed to list scans: ${res.statusText}`);
    return res.json();
  }

  // ---------------------------------------------------------------------------
  // Settings, Profile, Sessions, Preferences, Notifications, Audit, Exports
  // ---------------------------------------------------------------------------

  private async throwError(res: Response, fallback: string): Promise<never> {
    const body = await res.json().catch(() => null);
    const detail = body?.detail ? String(body.detail) : `${fallback}: ${res.statusText}`;
    throw new ApiError(detail, res.status);
  }

  async getMyProfile(): Promise<AccountProfile> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/users/me/profile"));
    if (!res.ok) await this.throwError(res, "Failed to load profile");
    return res.json();
  }

  async updateMyProfile(payload: { display_name: string; avatar_url?: string | null }): Promise<AccountProfile> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/users/me/profile"), {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
    if (!res.ok) await this.throwError(res, "Failed to update profile");
    return res.json();
  }

  async deleteMyAccount(confirmation: string): Promise<{ status: string; sessions_revoked: number }> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/users/me/account"), {
      method: "DELETE",
      body: JSON.stringify({ confirmation }),
    });
    if (!res.ok) await this.throwError(res, "Failed to delete account");
    return res.json();
  }

  async listMySessions(): Promise<AuthSessionItem[]> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/users/me/sessions"));
    if (!res.ok) await this.throwError(res, "Failed to list active sessions");
    return res.json();
  }

  async revokeMySession(sessionId: string): Promise<{ session_id: string; revoked: boolean }> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/users/me/sessions/${sessionId}`), {
      method: "DELETE",
    });
    if (!res.ok) await this.throwError(res, "Failed to revoke session");
    return res.json();
  }

  async revokeOtherSessions(): Promise<{
    revoked_count: number;
    orion_sessions_revoked: boolean;
    provider_sessions_revoked: boolean;
    notice: string;
  }> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/users/me/sessions/revoke-others"), {
      method: "POST",
    });
    if (!res.ok) await this.throwError(res, "Failed to revoke other sessions");
    return res.json();
  }

  async revokeAllSessions(): Promise<{
    revoked_count: number;
    orion_sessions_revoked: boolean;
    provider_sessions_revoked: boolean;
    notice: string;
  }> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/users/me/sessions/revoke-all"), {
      method: "POST",
    });
    if (!res.ok) await this.throwError(res, "Failed to revoke all sessions");
    return res.json();
  }

  async getUserPreferences(): Promise<PreferencesEnvelope<UserPreferencesData>> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/users/me/preferences"));
    if (!res.ok) await this.throwError(res, "Failed to load user preferences");
    return res.json();
  }

  async updateUserPreferences(
    preferences: Record<string, unknown>,
    expectedVersion?: number
  ): Promise<PreferencesEnvelope<UserPreferencesData>> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/users/me/preferences"), {
      method: "PATCH",
      body: JSON.stringify({ preferences, expected_version: expectedVersion }),
    });
    if (!res.ok) await this.throwError(res, "Failed to save user preferences");
    return res.json();
  }

  async getWorkspacePreferences(workspaceId: string): Promise<PreferencesEnvelope<WorkspacePreferencesData>> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/workspaces/${workspaceId}/preferences`));
    if (!res.ok) await this.throwError(res, "Failed to load workspace preferences");
    return res.json();
  }

  async updateWorkspacePreferences(
    workspaceId: string,
    preferences: Record<string, unknown>,
    expectedVersion?: number
  ): Promise<PreferencesEnvelope<WorkspacePreferencesData>> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/workspaces/${workspaceId}/preferences`), {
      method: "PATCH",
      body: JSON.stringify({ preferences, expected_version: expectedVersion }),
    });
    if (!res.ok) await this.throwError(res, "Failed to save workspace preferences");
    return res.json();
  }

  async getMyShortcuts(): Promise<ShortcutsEnvelope> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/users/me/shortcuts"));
    if (!res.ok) await this.throwError(res, "Failed to load keyboard shortcuts");
    return res.json();
  }

  async updateMyShortcuts(
    bindings: Record<string, string>,
    expectedVersion?: number
  ): Promise<ShortcutsEnvelope> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/users/me/shortcuts"), {
      method: "PATCH",
      body: JSON.stringify({ bindings, expected_version: expectedVersion }),
    });
    if (!res.ok) await this.throwError(res, "Failed to update keyboard shortcuts");
    return res.json();
  }

  async resetMyShortcuts(): Promise<ShortcutsEnvelope> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/users/me/shortcuts/reset"), {
      method: "POST",
    });
    if (!res.ok) await this.throwError(res, "Failed to reset keyboard shortcuts");
    return res.json();
  }

  async listNotifications(unreadOnly = false): Promise<NotificationsListResponse> {
    const res = await this.fetchAuth(
      this.resolveUrl("/api/v1/notifications", { unread_only: unreadOnly ? "true" : undefined })
    );
    if (!res.ok) await this.throwError(res, "Failed to load notifications");
    return res.json();
  }

  async markNotificationRead(id: string): Promise<{ id: string; is_read: boolean }> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/notifications/${id}/read`), {
      method: "POST",
    });
    if (!res.ok) await this.throwError(res, "Failed to mark notification read");
    return res.json();
  }

  async markAllNotificationsRead(): Promise<{ marked_read: number }> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/notifications/read-all"), {
      method: "POST",
    });
    if (!res.ok) await this.throwError(res, "Failed to mark all notifications read");
    return res.json();
  }

  async getNotificationPreferences(): Promise<PreferencesEnvelope<NotificationPreferencesData>> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/notifications/preferences"));
    if (!res.ok) await this.throwError(res, "Failed to load notification preferences");
    return res.json();
  }

  async updateNotificationPreferences(
    preferences: Record<string, unknown>,
    expectedVersion?: number
  ): Promise<PreferencesEnvelope<NotificationPreferencesData>> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/notifications/preferences"), {
      method: "PATCH",
      body: JSON.stringify({ preferences, expected_version: expectedVersion }),
    });
    if (!res.ok) await this.throwError(res, "Failed to update notification preferences");
    return res.json();
  }

  async listAuditEvents(filters?: {
    repo_id?: string;
    actor_id?: string;
    action?: string;
    decision?: string;
    date_from?: string;
    date_to?: string;
    limit?: number;
    offset?: number;
  }): Promise<AuditEventRecord[]> {
    const res = await this.fetchAuth(
      this.resolveUrl("/api/v1/audit-events", {
        repo_id: filters?.repo_id,
        actor_id: filters?.actor_id,
        action: filters?.action,
        decision: filters?.decision,
        date_from: filters?.date_from,
        date_to: filters?.date_to,
        limit: filters?.limit !== undefined ? String(filters.limit) : undefined,
        offset: filters?.offset !== undefined ? String(filters.offset) : undefined,
      })
    );
    if (!res.ok) await this.throwError(res, "Failed to load audit events");
    return res.json();
  }

  async exportAuditEvents(repoId?: string, action?: string): Promise<Record<string, unknown>> {
    const res = await this.fetchAuth(
      this.resolveUrl("/api/v1/audit-events/export", { repo_id: repoId, action })
    );
    if (!res.ok) await this.throwError(res, "Failed to export audit logs");
    return res.json();
  }

  async listDataExports(): Promise<ExportJobSummary[]> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/data/exports"));
    if (!res.ok) await this.throwError(res, "Failed to list exports");
    return res.json();
  }

  async createDataExport(
    kind: "chat_history" | "settings" | "task_history" | "audit_logs",
    workspaceId?: string
  ): Promise<ExportJobSummary> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/data/exports"), {
      method: "POST",
      body: JSON.stringify({ kind, workspace_id: workspaceId }),
    });
    if (!res.ok) await this.throwError(res, "Failed to create export");
    return res.json();
  }

  async downloadDataExport(exportId: string): Promise<Record<string, unknown>> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/data/exports/${exportId}`));
    if (!res.ok) await this.throwError(res, "Failed to download export");
    return res.json();
  }

  async archiveConversations(sessionIds: string[], allSessions = false): Promise<{ archived_count: number }> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/data/conversations/archive"), {
      method: "POST",
      body: JSON.stringify({ session_ids: sessionIds, all_sessions: allSessions }),
    });
    if (!res.ok) await this.throwError(res, "Failed to archive conversations");
    return res.json();
  }

  async deleteConversations(
    sessionIds: string[],
    allSessions = false,
    confirmation?: string
  ): Promise<{ deleted_count: number }> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/data/conversations/delete"), {
      method: "POST",
      body: JSON.stringify({ session_ids: sessionIds, all_sessions: allSessions, confirmation }),
    });
    if (!res.ok) await this.throwError(res, "Failed to delete conversations");
    return res.json();
  }

  async listMyDevices(): Promise<DeviceRegistrationItem[]> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/users/me/devices"));
    if (!res.ok) await this.throwError(res, "Failed to list registered devices");
    return res.json();
  }

  async upsertMyDevice(
    deviceId: string,
    payload: { device_name: string; platform: string; app_version: string; preferences: Record<string, unknown> }
  ): Promise<DeviceRegistrationItem> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/users/me/devices/${deviceId}`), {
      method: "PUT",
      body: JSON.stringify(payload),
    });
    if (!res.ok) await this.throwError(res, "Failed to register device");
    return res.json();
  }

  async getUsageSummary(workspaceId?: string): Promise<UsageSummary> {
    const res = await this.fetchAuth(
      this.resolveUrl("/api/v1/usage/summary", { workspace_id: workspaceId })
    );
    if (!res.ok) await this.throwError(res, "Failed to load usage summary");
    return res.json();
  }

  async removeProviderCredential(provider: string, workspaceId?: string): Promise<{ provider: string; status: string }> {
    const res = await this.fetchAuth(
      this.resolveUrl(`/api/v1/models/${provider}`, { workspace_id: workspaceId }),
      { method: "DELETE" }
    );
    if (!res.ok) await this.throwError(res, "Failed to remove provider credential");
    return res.json();
  }

  async getReadiness(): Promise<{ status: string; dependencies: { name: string; status: string; details?: Record<string, unknown> }[] }> {
    const res = await this.fetchAuth(this.resolveUrl("/health/ready"));
    if (!res.ok) throw new Error("Failed to check readiness");
    return res.json();
  }
}

export const api = new OrionApiClient();
