/**
 * ORION Typed API Client for Next.js web application (Deliverables P0-03, P4-01..P4-04).
 */

import {
  ApprovalRequest,
  CIRun,
  CurrentUser,
  ExecCommandResult,
  GitHubConnection,
  GitHubHealth,
  GitHubInstallation,
  HealthResponse,
  InstallationSetup,
  MessageRecord,
  RepoPolicySpec,
  RepositoryAutomation,
  RepositorySummary,
  SessionSummary,
  TaskDetail,
  TaskSummary,
  WorkspaceFileNode,
} from "../types/contracts";

import { getSupabaseAccessToken } from "./supabase";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000";
import { AUTH_ME_PATH, AUTH_LOGOUT_PATH, GITHUB_HEALTH_PATH, GITHUB_SETUP_START_PATH, GITHUB_SETUP_IMPORT_PATH, GitHubSetupRequest, GitHubSetupResponse, GitHubImportRequest, GitHubImportResponse } from "../types/api-generated";

class ApiError extends Error {
  constructor(message: string, public status: number) { super(message); }
}

export class OrionApiClient {
  private baseUrl: string;

  constructor(baseUrl: string = API_BASE_URL) {
    this.baseUrl = baseUrl;
  }

  async startGitHubAppSetup(body: GitHubSetupRequest): Promise<GitHubSetupResponse> {
    const response = await this.fetchAuth(`${this.baseUrl}${GITHUB_SETUP_START_PATH}`, {
      method: "POST",
      body: JSON.stringify(body),
    });
    return response.json();
  }

  async importGitHubApp(body: GitHubImportRequest): Promise<GitHubImportResponse> {
    const response = await this.fetchAuth(`${this.baseUrl}${GITHUB_SETUP_IMPORT_PATH}`, {
      method: "POST", body: JSON.stringify(body),
    });
    return response.json();
  }

  async getHealth(): Promise<HealthResponse> {
    const res = await this.fetchAuth(`${this.baseUrl}/health/live`);
    if (!res.ok) {
      throw new Error(`Health check failed with status ${res.status}`);
    }
    return res.json();
  }

  async listTasks(repoId?: string, status?: string): Promise<TaskSummary[]> {
    const url = new URL(`${this.baseUrl}/api/v1/tasks`);
    if (repoId) url.searchParams.append("repo_id", repoId);
    if (status) url.searchParams.append("status", status);

    const res = await this.fetchAuth(url.toString());
    if (!res.ok) {
      throw new Error(`Failed to list tasks: ${res.statusText}`);
    }
    return res.json();
  }

  async getTask(taskId: string): Promise<TaskDetail> {
    const res = await this.fetchAuth(`${this.baseUrl}/api/v1/tasks/${taskId}`);
    if (!res.ok) {
      throw new Error(`Failed to get task ${taskId}: ${res.statusText}`);
    }
    return res.json();
  }

  async cancelTask(taskId: string): Promise<{ status: string; task_id: string }> {
    const res = await this.fetchAuth(`${this.baseUrl}/api/v1/tasks/${taskId}/cancel`, {
      method: "POST",
    });
    if (!res.ok) {
      throw new Error(`Failed to cancel task ${taskId}: ${res.statusText}`);
    }
    return res.json();
  }

  async listApprovals(): Promise<ApprovalRequest[]> {
    const res = await this.fetchAuth(`${this.baseUrl}/api/v1/approvals`);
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
    const res = await this.fetchAuth(`${this.baseUrl}/api/v1/approvals/${approvalId}/decision`, {
      method: "POST",
      body: JSON.stringify({ decision, reason }),
    });
    if (!res.ok) {
      throw new Error(`Failed to submit approval decision: ${res.statusText}`);
    }
    return res.json();
  }

  async listRepos(workspaceId?: string): Promise<RepositorySummary[]> {
    const url = workspaceId && workspaceId !== "default-workspace"
      ? `${this.baseUrl}/api/v1/workspaces/${workspaceId}/repos`
      : `${this.baseUrl}/api/v1/repos`;
    const res = await this.fetchAuth(url);
    if (!res.ok) {
      throw new Error(`Failed to list repositories: ${res.statusText}`);
    }
    return res.json();
  }

  async enableRepo(repoId: string): Promise<RepositorySummary> {
    const res = await this.fetchAuth(`${this.baseUrl}/api/v1/repos/${repoId}/enable`, {
      method: "POST",
    });
    if (!res.ok) {
      throw new Error(`Failed to enable repository: ${res.statusText}`);
    }
    return res.json();
  }

  async disableRepo(repoId: string): Promise<RepositorySummary> {
    const res = await this.fetchAuth(`${this.baseUrl}/api/v1/repos/${repoId}/disable`, {
      method: "POST",
    });
    if (!res.ok) {
      throw new Error(`Failed to disable repository: ${res.statusText}`);
    }
    return res.json();
  }

  async getRepoPolicy(repoId: string): Promise<RepoPolicySpec> {
    const res = await this.fetchAuth(`${this.baseUrl}/api/v1/repos/${repoId}/policy`);
    if (!res.ok) {
      throw new Error(`Failed to get policy: ${res.statusText}`);
    }
    return res.json();
  }

  async updateRepoPolicy(repoId: string, policy: RepoPolicySpec): Promise<RepoPolicySpec> {
    const res = await this.fetchAuth(`${this.baseUrl}/api/v1/repos/${repoId}/policy`, {
      method: "PUT",
      body: JSON.stringify(policy),
    });
    if (!res.ok) {
      throw new Error(`Failed to update policy: ${res.statusText}`);
    }
    return res.json();
  }

  getTaskEventsUrl(taskId: string): string {
    return `${this.baseUrl}/api/v1/tasks/${taskId}/events?follow=true`;
  }

  // --- Interactive Sessions & Workspace APIs ---

  private async fetchAuth(url: string, init?: RequestInit): Promise<Response> {
    const headers: Record<string, string> = {
      "Content-Type": "application/json",
      ...(init?.headers as Record<string, string> || {}),
    };

    if (!headers["Authorization"]) {
      const sbToken = getSupabaseAccessToken();
      if (sbToken) {
        headers["Authorization"] = `Bearer ${sbToken}`;
      }
    }

    const method = (init?.method || "GET").toUpperCase();
    if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
      if (typeof document !== "undefined") {
        const match = document.cookie.match(/(?:^|;\s*)orion_csrf=([^;]+)/);
        if (match) {
          headers["X-CSRF-Token"] = decodeURIComponent(match[1]);
        }
      }
    }

    const opts: RequestInit = {
      ...init,
      credentials: "include",
      signal: init?.signal ?? AbortSignal.timeout(20000),
      headers,
    };
    const response = await fetch(url, { ...opts, cache: "no-store" });
    if (!response.ok) {
      const body = await response.clone().json().catch(() => null);
      throw new ApiError(typeof body?.detail === "string" ? body.detail : `API request failed (HTTP ${response.status})`, response.status);
    }
    return response;
  }

  async listSessions(repoId?: string, search?: string): Promise<SessionSummary[]> {
    const url = new URL(`${this.baseUrl}/api/v1/sessions`);
    if (repoId) url.searchParams.append("repo_id", repoId);
    if (search) url.searchParams.append("search", search);

    const res = await this.fetchAuth(url.toString());
    if (!res.ok) throw new Error(`Failed to list sessions: ${res.statusText}`);
    return res.json();
  }

  async createSession(data: {
    title?: string;
    repo_id?: string | null;
    model?: string;
    mode?: string;
    permission_profile?: string;
    initial_prompt?: string;
  }): Promise<SessionSummary> {
    const res = await this.fetchAuth(`${this.baseUrl}/api/v1/sessions`, {
      method: "POST",
      body: JSON.stringify(data),
    });
    if (!res.ok) throw new Error(`Failed to create session: ${res.statusText}`);
    return res.json();
  }

  async getSession(sessionId: string): Promise<SessionSummary> {
    const res = await this.fetchAuth(`${this.baseUrl}/api/v1/sessions/${sessionId}`);
    if (!res.ok) throw new Error(`Failed to get session: ${res.statusText}`);
    return res.json();
  }

  async updateSession(sessionId: string, data: { title?: string; mode?: string }): Promise<SessionSummary> {
    const res = await this.fetchAuth(`${this.baseUrl}/api/v1/sessions/${sessionId}`, {
      method: "PATCH",
      body: JSON.stringify(data),
    });
    if (!res.ok) throw new Error(`Failed to update session: ${res.statusText}`);
    return res.json();
  }

  async deleteSession(sessionId: string): Promise<void> {
    const res = await this.fetchAuth(`${this.baseUrl}/api/v1/sessions/${sessionId}`, {
      method: "DELETE",
    });
    if (!res.ok && res.status !== 204) throw new Error(`Failed to delete session: ${res.statusText}`);
  }

  async listMessages(sessionId: string): Promise<MessageRecord[]> {
    const res = await this.fetchAuth(`${this.baseUrl}/api/v1/sessions/${sessionId}/messages`);
    if (!res.ok) throw new Error(`Failed to get messages: ${res.statusText}`);
    return res.json();
  }

  async postMessage(sessionId: string, content: string, role: string = "user"): Promise<MessageRecord> {
    const res = await this.fetchAuth(`${this.baseUrl}/api/v1/sessions/${sessionId}/messages`, {
      method: "POST",
      body: JSON.stringify({ content, role }),
    });
    if (!res.ok) throw new Error(`Failed to post message: ${res.statusText}`);
    return res.json();
  }

  async getWorkspaceFiles(workspaceId: string): Promise<WorkspaceFileNode[]> {
    const res = await this.fetchAuth(`${this.baseUrl}/api/v1/workspaces/${workspaceId}/files`);
    if (!res.ok) throw new Error(`Failed to get files: ${res.statusText}`);
    return res.json();
  }

  async readWorkspaceFile(workspaceId: string, path: string): Promise<{ path: string; content: string; size: number }> {
    const url = new URL(`${this.baseUrl}/api/v1/workspaces/${workspaceId}/files/content`);
    url.searchParams.append("path", path);
    const res = await this.fetchAuth(url.toString());
    if (!res.ok) throw new Error(`Failed to read file: ${res.statusText}`);
    return res.json();
  }

  async saveWorkspaceFile(workspaceId: string, path: string, content: string): Promise<{ path: string; success: boolean }> {
    const res = await this.fetchAuth(`${this.baseUrl}/api/v1/workspaces/${workspaceId}/files/content`, {
      method: "PUT",
      body: JSON.stringify({ path, content }),
    });
    if (!res.ok) throw new Error(`Failed to save file: ${res.statusText}`);
    return res.json();
  }

  async getWorkspaceDiff(workspaceId: string): Promise<{ diff: string }> {
    const res = await this.fetchAuth(`${this.baseUrl}/api/v1/workspaces/${workspaceId}/git/diff`);
    if (!res.ok) throw new Error(`Failed to get diff: ${res.statusText}`);
    return res.json();
  }

  async execWorkspaceTerminal(workspaceId: string, command: string, timeoutSeconds: number = 60): Promise<ExecCommandResult> {
    const res = await this.fetchAuth(`${this.baseUrl}/api/v1/workspaces/${workspaceId}/terminal/exec`, {
      method: "POST",
      body: JSON.stringify({ command, timeout_seconds: timeoutSeconds }),
    });
    if (!res.ok) throw new Error(`Failed to exec command: ${res.statusText}`);
    return res.json();
  }

  // --- Model Provider Management ---

  async listProviders(): Promise<import("../types/contracts").ProviderInfo[]> {
    const res = await this.fetchAuth(`${this.baseUrl}/api/v1/models`);
    if (!res.ok) throw new Error(`Failed to list providers: ${res.statusText}`);
    return res.json();
  }

  async testProvider(
    provider: string,
    model?: string,
    apiKey?: string,
    accountId?: string
  ): Promise<{ provider: string; success: boolean; message: string }> {
    const res = await this.fetchAuth(`${this.baseUrl}/api/v1/models/test`, {
      method: "POST",
      body: JSON.stringify({ provider, model, api_key: apiKey, account_id: accountId }),
    });
    if (!res.ok) throw new Error(`Failed to test provider: ${res.statusText}`);
    return res.json();
  }

  async configureProvider(
    provider: string,
    apiKey: string,
    baseUrl?: string,
    accountId?: string
  ): Promise<{ provider: string; status: string }> {
    const res = await this.fetchAuth(`${this.baseUrl}/api/v1/models/configure`, {
      method: "POST",
      body: JSON.stringify({ provider, api_key: apiKey, base_url: baseUrl, account_id: accountId }),
    });
    if (!res.ok) throw new Error(`Failed to configure provider: ${res.statusText}`);
    return res.json();
  }

  async getGithubHealth(): Promise<GitHubHealth> {
    try {
      const res = await this.fetchAuth(`${this.baseUrl}${GITHUB_HEALTH_PATH}`);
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
    const url = new URL(`${this.baseUrl}/api/v1/auth/github/start`);
    if (redirectUri) url.searchParams.append("redirect_uri", redirectUri);
    const res = await this.fetchAuth(url.toString());
    if (!res.ok) throw new Error(`Failed to initiate GitHub OAuth: ${res.statusText}`);
    return res.json();
  }

  async listGitHubConnections(): Promise<GitHubConnection[]> {
    const res = await this.fetchAuth(`${this.baseUrl}/api/v1/github/connections`);
    if (!res.ok) throw new Error(`Failed to list GitHub connections: ${res.statusText}`);
    return res.json();
  }

  async disconnectGitHubConnection(connectionId: string): Promise<{ status: string }> {
    const res = await this.fetchAuth(`${this.baseUrl}/api/v1/github/connections/${connectionId}/disconnect`, {
      method: "POST",
    });
    if (!res.ok) throw new Error(`Failed to disconnect GitHub account: ${res.statusText}`);
    return res.json();
  }

  async listGitHubInstallations(): Promise<GitHubInstallation[]> {
    const res = await this.fetchAuth(`${this.baseUrl}/api/v1/github/installations`);
    if (!res.ok) throw new Error(`Failed to list GitHub installations: ${res.statusText}`);
    return res.json();
  }

  async getCurrentUser(): Promise<CurrentUser> {
    const res = await this.fetchAuth(`${this.baseUrl}${AUTH_ME_PATH}`);
    if (!res.ok) throw new Error(`Failed to load current user: ${res.statusText}`);
    return res.json();
  }

  async logout(): Promise<void> {
    const res = await this.fetchAuth(`${this.baseUrl}${AUTH_LOGOUT_PATH}`, {
      method: "POST",
    });
    if (!res.ok) throw new Error(`Logout failed: ${res.statusText}`);
  }

  async getSupabaseConfig(): Promise<import("../types/contracts").SupabaseConfig> {
    const res = await this.fetchAuth(`${this.baseUrl}/auth/supabase/config`);
    if (!res.ok) throw new Error(`Failed to get Supabase config: ${res.statusText}`);
    return res.json();
  }

  async configureSupabase(
    payload: import("../types/contracts").ConfigureSupabasePayload
  ): Promise<{ status: string; supabase_url: string }> {
    const res = await this.fetchAuth(`${this.baseUrl}/auth/supabase/configure`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error(`Failed to configure Supabase: ${res.statusText}`);
    return res.json();
  }

  async syncSupabaseSession(accessToken: string): Promise<CurrentUser> {
    const res = await this.fetchAuth(`${this.baseUrl}/auth/supabase/sync`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
      body: JSON.stringify({ access_token: accessToken }),
    });
    if (!res.ok) throw new Error(`Failed to sync Supabase session: ${res.statusText}`);
    const data = await res.json();
    return data.user;
  }

  async startInstallationSetup(
    workspaceId: string,
    expectedAccountLogin?: string
  ): Promise<InstallationSetup> {
    const res = await this.fetchAuth(`${this.baseUrl}/api/v1/github/installations/start`, {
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
    const res = await this.fetchAuth(`${this.baseUrl}/api/v1/github/installations/${installationId}/repositories`);
    if (!res.ok) throw new Error(`Failed to list installation repositories: ${res.statusText}`);
    return res.json();
  }

  async syncInstallationRepositories(installationId: string): Promise<RepositoryAutomation[]> {
    const res = await this.fetchAuth(`${this.baseUrl}/api/v1/github/installations/${installationId}/sync`, {
      method: "POST",
    });
    if (!res.ok) throw new Error(`Failed to sync installation repositories: ${res.statusText}`);
    return res.json();
  }

  async listAutomationRepositories(): Promise<RepositoryAutomation[]> {
    const res = await this.fetchAuth(`${this.baseUrl}/api/v1/automation/repositories`);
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
    const res = await this.fetchAuth(`${this.baseUrl}/api/v1/repos/${repoId}/enroll`, {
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
    const res = await this.fetchAuth(`${this.baseUrl}/api/v1/repos/${repoId}/automation`, {
      method: "PATCH",
      body: JSON.stringify(updates),
    });
    if (!res.ok) throw new Error(`Failed to update automation policy: ${res.statusText}`);
    return res.json();
  }

  async emergencyDisableRepo(repoId: string): Promise<RepositorySummary> {
    const res = await this.fetchAuth(`${this.baseUrl}/api/v1/repos/${repoId}/disable`, {
      method: "POST",
    });
    if (!res.ok) throw new Error(`Failed to disable repository: ${res.statusText}`);
    return res.json();
  }

  async listRepoCIRuns(repoId: string): Promise<CIRun[]> {
    const res = await this.fetchAuth(`${this.baseUrl}/api/v1/repos/${repoId}/ci-runs`);
    if (!res.ok) throw new Error(`Failed to list CI runs: ${res.statusText}`);
    return res.json();
  }

  async triggerCIRunRepair(repoId: string, runId: string, headSha?: string): Promise<TaskSummary> {
    const res = await this.fetchAuth(`${this.baseUrl}/api/v1/repos/${repoId}/ci-runs/${runId}/repair`, {
      method: "POST",
      body: JSON.stringify({ head_sha: headSha }),
    });
    if (!res.ok) throw new Error(`Failed to trigger CI repair: ${res.statusText}`);
    return res.json();
  }
}

export const api = new OrionApiClient();
