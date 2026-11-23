"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { PageHeader } from "../../components/layout/PageHeader";

import React, { useEffect, useState } from "react";
import {
  Cpu,
  CheckCircle2,
  XCircle,
  AlertTriangle,
  RotateCcw,
  ShieldCheck,
  FolderGit2,
  RefreshCw,
  Link as LinkIcon,
  PowerOff,
  User as UserIcon,
  LogOut,
  KeyRound,
} from "lucide-react";
import { api } from "../../lib/api-client";
import { useAuth } from "../../components/auth/AuthProvider";
import {
  CurrentUser,
  GitHubHealth,
  GitHubConnection,
  GitHubInstallation,
  ProviderInfo,
  RepositoryAutomation,
} from "../../types/contracts";

export default function IntegrationsPage() {
  const router = useRouter();
  const { user: authUser, isConfigured: isSupabaseConfigured, openAuthModal, signOut: authSignOut } = useAuth();
  const [currentUser, setCurrentUser] = useState<CurrentUser | null>(null);
  const [providers, setProviders] = useState<ProviderInfo[]>([]);
  const [repos, setRepos] = useState<RepositoryAutomation[]>([]);
  const [loading, setLoading] = useState(true);
  const [testingProvider, setTestingProvider] = useState<string | null>(null);
  const [testResults, setTestResults] = useState<Record<string, { success: boolean; message: string }>>({});
  const [configuringProvider, setConfiguringProvider] = useState<string | null>(null);
  const [keyInputs, setKeyInputs] = useState<Record<string, string>>({});
  const [accountInputs, setAccountInputs] = useState<Record<string, string>>({});
  const [configMessage, setConfigMessage] = useState<string | null>(null);
  const [githubHealth, setGithubHealth] = useState<GitHubHealth | null>(null);
  const [connections, setConnections] = useState<GitHubConnection[]>([]);
  const [installations, setInstallations] = useState<GitHubInstallation[]>([]);
  const [isConnectingGitHub, setIsConnectingGitHub] = useState(false);
  const needsGitHubSetup = githubHealth?.status === "not_configured";
  const [syncingInstallation, setSyncingInstallation] = useState<string | null>(null);
  const [workspaces, setWorkspaces] = useState<
    { workspace_id: string; workspace_name: string; role: string }[]
  >([]);
  const [selectedWorkspaceId, setSelectedWorkspaceId] = useState<string>("");
  const [isStartingInstall, setIsStartingInstall] = useState(false);
  const loadData = async () => {
    try {
      setLoading(true);
      const [provs, repoList, ghHealth, conns, installs, me] = await Promise.all([
        api.listProviders().catch(() => []),
        api.listAutomationRepositories().catch(() => []),
        api.getGithubHealth().catch((e) => ({
          status: "error",
          auth_type: "none",
          homepage_url: "", callback_url: "", setup_url: "", webhook_url: "",
          message: (e instanceof Error ? e.message : "Failed to inspect GitHub health"),
        })),
        api.listGitHubConnections().catch(() => []),
        api.listGitHubInstallations().catch(() => []),
        api.getCurrentUser().catch(() => null),
      ]);
      setProviders(provs);
      setRepos(repoList);
      setGithubHealth(ghHealth);
      setConnections(conns);
      setInstallations(installs);
      const effectiveUser = me || authUser;
      if (effectiveUser && effectiveUser.workspaces && effectiveUser.workspaces.length > 0) {
        setCurrentUser(effectiveUser);
        setWorkspaces(effectiveUser.workspaces);
        setSelectedWorkspaceId((current) => {
          if (current && effectiveUser.workspaces.some((w) => w.workspace_id === current)) return current;
          const privileged = effectiveUser.workspaces.find((w) =>
            ["admin", "owner"].includes(w.role.toLowerCase())
          );
          return privileged?.workspace_id || effectiveUser.workspaces[0]?.workspace_id || "";
        });
      } else if (me) {
        setCurrentUser(me);
        setWorkspaces(me.workspaces);
        setSelectedWorkspaceId((current) => {
          if (current && me.workspaces.some((w) => w.workspace_id === current)) return current;
          const privileged = me.workspaces.find((w) =>
            ["admin", "owner"].includes(w.role.toLowerCase())
          );
          return privileged?.workspace_id || me.workspaces[0]?.workspace_id || "";
        });
      } else {
        setCurrentUser(null);
        setWorkspaces([]);
        setSelectedWorkspaceId("");
      }
    } catch (err) {
      console.error("Failed to load integrations", err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (authUser?.workspaces && authUser.workspaces.length > 0) {
      setWorkspaces((prev) => (prev.length === 0 ? authUser.workspaces : prev));
      setSelectedWorkspaceId((curr) => {
        if (curr && authUser.workspaces.some((w) => w.workspace_id === curr)) return curr;
        const privileged = authUser.workspaces.find((w) =>
          ["admin", "owner"].includes(w.role.toLowerCase())
        );
        return privileged?.workspace_id || authUser.workspaces[0]?.workspace_id || "";
      });
    }
  }, [authUser]);

  const handleLogout = async () => {
    try {
      setLoading(true);
      await api.logout();
      setCurrentUser(null);
      await loadData();
      setConfigMessage("Logged out successfully.");
    } catch (err: unknown) {
      setConfigMessage(`Logout failed: ${err instanceof Error ? err.message : "Request failed"}`);
    } finally {
      setLoading(false);
    }
  };

  const isDesktop = typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;

  const handleInstallApp = async () => {
    if (!selectedWorkspaceId) {
      setConfigMessage("Select a workspace before installing the GitHub App.");
      return;
    }
    try {
      setIsStartingInstall(true);
      const setup = await api.startInstallationSetup(selectedWorkspaceId);
      if (isDesktop) {
        try {
          // @ts-expect-error Tauri shell dynamic import
          const { open } = await import("@tauri-apps/plugin-shell");
          await open(setup.install_url);
        } catch {
          window.open(setup.install_url, "_blank");
        }
        setConfigMessage("Opened GitHub App installation in your browser. Complete installation there to link your repositories.");
        const pollInterval = setInterval(async () => {
          try {
            const installs = await api.listGitHubInstallations();
            if (installs && installs.length > 0) {
              clearInterval(pollInterval);
              setConfigMessage("GitHub App installed successfully!");
              setIsStartingInstall(false);
              await loadData();
            }
          } catch {
            // Keep polling
          }
        }, 2500);
        setTimeout(() => {
          clearInterval(pollInterval);
          setIsStartingInstall(false);
        }, 120000);
        return;
      }
      window.location.href = setup.install_url;
    } catch (err: unknown) {
      setConfigMessage(`Installation start failed: ${(err instanceof Error ? err.message : "Unable to reach GitHub")}`);
      setIsStartingInstall(false);
    }
  };

  const handleConnectGitHub = async () => {
    if (needsGitHubSetup) {
      router.push("/setup/github");
      return;
    }
    try {
      setIsConnectingGitHub(true);
      setConfigMessage(null);
      const res = await api.startGitHubOAuth();
      if (res?.authorization_url) {
        if (isDesktop) {
          try {
            // @ts-expect-error Tauri shell dynamic import
            const { open } = await import("@tauri-apps/plugin-shell");
            await open(res.authorization_url);
          } catch {
            window.open(res.authorization_url, "_blank");
          }
          setConfigMessage("Opened GitHub connection in your browser. Complete authorization in your browser window to connect...");
          const pollInterval = setInterval(async () => {
            try {
              const conns = await api.listGitHubConnections();
              if (conns && conns.length > 0) {
                clearInterval(pollInterval);
                setConfigMessage("GitHub account connected successfully!");
                setIsConnectingGitHub(false);
                await loadData();
              }
            } catch {
              // Keep polling
            }
          }, 2000);
          setTimeout(() => {
            clearInterval(pollInterval);
            setIsConnectingGitHub(false);
          }, 120000);
          return;
        }

        window.location.href = res.authorization_url;
      }
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Unable to reach GitHub";
      if (msg.startsWith("GITHUB_NOT_CONFIGURED:")) {
        router.push("/setup/github");
        return;
      }
      setConfigMessage(msg);
      setIsConnectingGitHub(false);
    }
  };

  const handleDisconnectGitHub = async (connId: string) => {
    try {
      await api.disconnectGitHubConnection(connId);
      await loadData();
    } catch (err: unknown) {
      setConfigMessage(`Disconnect failed: ${err instanceof Error ? err.message : "Request failed"}`);
    }
  };

  const handleToggleAutomation = async (
    repoId: string,
    updates: Partial<
      Pick<
        RepositoryAutomation,
        "enable_monitoring" | "enable_diagnosis" | "enable_repair" | "enable_draft_pr"
      >
    >
  ) => {
    try {
      await api.updateRepositoryAutomation(repoId, updates);
      await loadData();
    } catch (err: unknown) {
      setConfigMessage(`Update failed: ${err instanceof Error ? err.message : "Request failed"}`);
    }
  };

  const handleSyncInstallation = async (installationId: string) => {
    try {
      setSyncingInstallation(installationId);
      await api.syncInstallationRepositories(installationId);
      setConfigMessage("Installation repositories synchronized from GitHub.");
      await loadData();
    } catch (err: unknown) {
      setConfigMessage(`Sync failed: ${err instanceof Error ? err.message : "Request failed"}`);
    } finally {
      setSyncingInstallation(null);
    }
  };

  const handleEmergencyDisable = async (repoId: string) => {
    try {
      await api.emergencyDisableRepo(repoId);
      await loadData();
    } catch (err: unknown) {
      setConfigMessage(`Emergency disable failed: ${err instanceof Error ? err.message : "Request failed"}`);
    }
  };

  useEffect(() => {
    loadData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleTestConnection = async (providerName: string, modelName?: string) => {
    try {
      setTestingProvider(providerName);
      const customKey = keyInputs[providerName]?.trim() || undefined;
      const customAccount = accountInputs[providerName]?.trim() || undefined;
      const result = await api.testProvider(providerName, modelName, customKey, customAccount);
      setTestResults((prev) => ({
        ...prev,
        [providerName]: { success: result.success, message: result.message },
      }));
    } catch (err: unknown) {
      setTestResults((prev) => ({
        ...prev,
        [providerName]: { success: false, message: (err instanceof Error ? err.message : "Connection failed") },
      }));
    } finally {
      setTestingProvider(null);
    }
  };

  const handleSaveKey = async (providerName: string) => {
    const key = keyInputs[providerName]?.trim();
    if (!key) return;
    const account = accountInputs[providerName]?.trim() || undefined;
    try {
      setConfiguringProvider(providerName);
      await api.configureProvider(providerName, key, undefined, account);
      setConfigMessage(`Credentials updated for ${providerName}.`);
      setKeyInputs((prev) => ({ ...prev, [providerName]: "" }));
      setAccountInputs((prev) => ({ ...prev, [providerName]: "" }));
      await loadData();
    } catch (err: unknown) {
      setConfigMessage(`Error: ${(err instanceof Error ? err.message : "Failed to configure key")}`);
    } finally {
      setConfiguringProvider(null);
    }
  };

  const getProviderMeta = (name: string) => {
    const n = name.toLowerCase();
    switch (n) {
      case "gemini":
        return {
          title: "Google Gemini",
          desc: "Gemini 2.5 Flash, 2.0 Flash & Pro via Generative Language API",
          badge: "Official REST",
        };
      case "groq":
        return {
          title: "Groq",
          desc: "Ultra-fast Llama 3.3 70B & Mixtral inference",
          badge: "OpenAI Compatible",
        };
      case "openrouter":
        return {
          title: "OpenRouter",
          desc: "Unified routing to Claude 3.5 Sonnet, GPT-4o, DeepSeek-R1",
          badge: "Multi-Model Router",
        };
      case "cloudflare":
        return {
          title: "Cloudflare Workers AI",
          desc: "Edge-hosted Llama 3.1 70B & Qwen 2.5 with function calling",
          badge: "Workers AI v1",
        };
      case "openai":
        return {
          title: "OpenAI",
          desc: "GPT-4o, o3-mini, and GPT-4-turbo",
          badge: "Direct API",
        };
      case "anthropic":
        return {
          title: "Anthropic",
          desc: "Claude 3.5 Sonnet & Claude 3.5 Haiku direct",
          badge: "Direct REST",
        };
      case "ollama":
        return {
          title: "Ollama",
          desc: "Local machine model execution with zero egress costs",
          badge: "Local Runtime",
        };
      default:
        return {
          title: name.toUpperCase(),
          desc: `${name} inference provider`,
          badge: "Compatible",
        };
    }
  };

  return (
    <div
      className="flex h-screen flex-1 flex-col overflow-hidden"
      style={{ backgroundColor: "var(--orion-bg)", color: "var(--orion-text)" }}
    >
      <PageHeader
        title="Integrations & Credentials"
        subtitle="AI provider connectivity & GitHub App authentication"
        actions={
          <>
            {currentUser ? (
              <div className="flex items-center gap-2">
                <span
                  className="flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-medium"
                  style={{
                    backgroundColor: "var(--orion-input)",
                    borderColor: "var(--orion-border)",
                    color: "var(--orion-text)",
                  }}
                >
                  <UserIcon className="h-3.5 w-3.5 text-[#4CAF74]" />
                  {currentUser.display_name}
                </span>
                <button
                  onClick={handleLogout}
                  disabled={loading}
                  title="Log out"
                  className="flex items-center gap-1 rounded-lg border px-2.5 py-1.5 text-xs hover:text-[#D96B6B] transition"
                  style={{
                    backgroundColor: "var(--orion-input)",
                    borderColor: "var(--orion-border)",
                    color: "var(--orion-text-secondary)",
                  }}
                >
                  <LogOut className="h-3.5 w-3.5" />
                </button>
              </div>
            ) : (
              <button
                onClick={handleConnectGitHub}
                disabled={isConnectingGitHub || loading}
                className="flex items-center gap-1.5 rounded-lg bg-[#238636] hover:bg-[#2EA043] text-white font-medium px-3 py-1.5 text-xs transition shadow-sm"
              >
                <LinkIcon className="h-3.5 w-3.5" />
                {needsGitHubSetup ? "Set up GitHub" : "Connect GitHub"}
              </button>
            )}

            <button
              onClick={loadData}
              disabled={loading}
              className="flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium transition hover:opacity-90"
              style={{
                backgroundColor: "var(--orion-input)",
                borderColor: "var(--orion-border)",
                color: "var(--orion-text)",
              }}
            >
              <RotateCcw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
              Refresh Status
            </button>
          </>
        }
      />

      {configMessage && (
        <div
          className="border-b px-6 py-2.5 text-xs flex items-center justify-between"
          style={{
            backgroundColor: "var(--orion-surface)",
            borderColor: "var(--orion-border)",
            color: "var(--orion-text)",
          }}
        >
          <span>{configMessage}</span>
          <button
            onClick={() => setConfigMessage(null)}
            style={{ color: "var(--orion-text-secondary)" }}
          >
            &times;
          </button>
        </div>
      )}

      {/* Main Content */}
      <div className="flex-1 overflow-y-auto p-6 space-y-6 max-w-6xl">
        {/* Section 1: AI Model Providers */}
        <div>
          <div className="flex items-center justify-between mb-4">
            <div className="flex items-center gap-2">
              <Cpu className="h-4 w-4 text-[#949494]" />
              <h2 className="text-xs font-semibold text-[#F5F5F5] uppercase tracking-wider">
                AI Inference Providers
              </h2>
            </div>
            <span className="text-xs text-[#949494] font-mono">
              {providers.filter((p) => p.has_api_key).length} of {providers.length} configured
            </span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {providers.map((p) => {
              const meta = getProviderMeta(p.name);
              const testResult = testResults[p.name];
              const isTesting = testingProvider === p.name;
              const isConfiguring = configuringProvider === p.name;

              return (
                <div
                  key={p.name}
                  className="p-5 rounded-xl border border-[#303030] bg-[#202020] flex flex-col justify-between"
                >
                  <div>
                    <div className="flex items-center justify-between mb-2">
                      <div className="flex items-center gap-2">
                        <span className="text-sm font-medium text-[#F5F5F5]">{meta.title}</span>
                        <span className="px-2 py-0.5 rounded text-[10px] font-mono bg-[#2B2B2B] text-[#949494] border border-[#3A3A3A]">
                          {meta.badge}
                        </span>
                      </div>

                      <span
                        className={`text-[10px] font-mono px-2 py-0.5 rounded flex items-center gap-1 ${
                          p.has_api_key
                            ? "bg-[#1E3524] text-[#4CAF74] border border-[#2F5E3A]"
                            : "bg-[#282828] text-[#949494] border border-[#383838]"
                        }`}
                      >
                        {p.has_api_key ? (
                          <>
                            <CheckCircle2 className="h-3 w-3" /> Configured
                          </>
                        ) : (
                          <>
                            <AlertTriangle className="h-3 w-3 text-[#D4A557]" /> Not Configured
                          </>
                        )}
                      </span>
                    </div>

                    <p className="text-xs text-[#949494] mb-3">{meta.desc}</p>

                    {/* Supported Models */}
                    <div className="mb-4">
                      <div className="text-[10px] font-mono text-[#949494] mb-1.5 uppercase">
                        Available Model Catalog:
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        {p.models.slice(0, 4).map((m) => (
                          <span
                            key={m}
                            className="text-[10px] font-mono bg-[#262626] border border-[#343434] px-2 py-0.5 rounded text-[#C7C7C7]"
                          >
                            {m}
                          </span>
                        ))}
                      </div>
                    </div>
                  </div>

                  <div>
                    {/* Test Result Message */}
                    {testResult && (
                      <div
                        className={`mb-3 p-2 rounded text-xs flex items-center gap-2 ${
                          testResult.success
                            ? "bg-[#1A2E20] border border-[#2F5E3A] text-[#4CAF74]"
                            : "bg-[#2D1B1B] border border-[#5E2B2B] text-[#D96B6B]"
                        }`}
                      >
                        {testResult.success ? (
                          <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
                        ) : (
                          <XCircle className="h-3.5 w-3.5 shrink-0" />
                        )}
                        <span className="line-clamp-1">{testResult.message}</span>
                      </div>
                    )}

                    {/* Key Replacement & Actions */}
                    <div className="pt-3 border-t border-[#2C2C2C] flex flex-col gap-2">
                      {p.name.toLowerCase() === "cloudflare" ? (
                        <div className="flex flex-col gap-1.5">
                          <div className="flex items-center gap-2">
                            <input
                              type="text"
                              value={accountInputs[p.name] || ""}
                              placeholder="Account ID (or auto-loaded from .env)"
                              onChange={(e) =>
                                setAccountInputs((prev) => ({ ...prev, [p.name]: e.target.value }))
                              }
                              className="flex-1 rounded-lg border border-[#343434] bg-[#262626] px-2.5 py-1 text-xs text-[#F5F5F5] placeholder:text-[#666666] focus:outline-none focus:border-[#555555] transition"
                            />
                          </div>
                          <div className="flex items-center gap-2">
                            <input
                              type="password"
                              value={keyInputs[p.name] || ""}
                              placeholder={p.has_api_key ? "••••••••••••••••" : "API Token (cfat_... or from .env)"}
                              onChange={(e) =>
                                setKeyInputs((prev) => ({ ...prev, [p.name]: e.target.value }))
                              }
                              className="flex-1 rounded-lg border border-[#343434] bg-[#262626] px-2.5 py-1 text-xs text-[#F5F5F5] placeholder:text-[#666666] focus:outline-none focus:border-[#555555] transition"
                            />
                            <button
                              onClick={() => handleSaveKey(p.name)}
                              disabled={isConfiguring || (!keyInputs[p.name]?.trim() && !p.has_api_key)}
                              className="px-2.5 py-1 rounded-lg border border-[#3A3A3A] bg-[#2B2B2B] hover:bg-[#383838] text-xs font-medium text-[#F5F5F5] transition disabled:opacity-40 cursor-pointer"
                            >
                              Save
                            </button>
                            <button
                              onClick={() => handleTestConnection(p.name)}
                              disabled={isTesting}
                              className="px-2.5 py-1 rounded-lg bg-[#383838] hover:bg-[#444444] text-xs font-medium text-[#F5F5F5] transition disabled:opacity-50 flex items-center gap-1 cursor-pointer"
                            >
                              {isTesting ? <RefreshCw className="h-3 w-3 animate-spin" /> : "Test"}
                            </button>
                          </div>
                          <p className="text-[10px] text-[#707070]">
                            Cloudflare Workers AI uses Account ID and API Token. Both are auto-detected from .env.
                          </p>
                        </div>
                      ) : (
                        <div className="flex items-center gap-2">
                          <input
                            type="password"
                            value={keyInputs[p.name] || ""}
                            placeholder={p.has_api_key ? "••••••••••••••••" : "Paste API key to configure..."}
                            onChange={(e) =>
                              setKeyInputs((prev) => ({ ...prev, [p.name]: e.target.value }))
                            }
                            className="flex-1 rounded-lg border border-[#343434] bg-[#262626] px-2.5 py-1 text-xs text-[#F5F5F5] placeholder:text-[#666666] focus:outline-none focus:border-[#555555] transition"
                          />
                          <button
                            onClick={() => handleSaveKey(p.name)}
                            disabled={isConfiguring || !keyInputs[p.name]?.trim()}
                            className="px-2.5 py-1 rounded-lg border border-[#3A3A3A] bg-[#2B2B2B] hover:bg-[#383838] text-xs font-medium text-[#F5F5F5] transition disabled:opacity-40 cursor-pointer"
                          >
                            Save
                          </button>
                          <button
                            onClick={() => handleTestConnection(p.name)}
                            disabled={isTesting}
                            className="px-2.5 py-1 rounded-lg bg-[#383838] hover:bg-[#444444] text-xs font-medium text-[#F5F5F5] transition disabled:opacity-50 flex items-center gap-1 cursor-pointer"
                          >
                            {isTesting ? <RefreshCw className="h-3 w-3 animate-spin" /> : "Test"}
                          </button>
                        </div>
                      )}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* Section 1.5: Cloud Authentication & Multi-Tenant Identity */}
        <div className="pt-4 border-t border-[#303030]">
          <div className="flex items-center justify-between mb-4">
            <div className="flex items-center gap-2">
              <KeyRound className="h-4 w-4 text-[#4CAF74]" />
              <h2 className="text-xs font-semibold text-[#F5F5F5] uppercase tracking-wider">
                Cloud Authentication & Identity
              </h2>
            </div>
            <span className="text-xs text-[#949494] font-mono">
              {isSupabaseConfigured ? "Engine Configured" : "Setup Recommended"}
            </span>
          </div>

          <div className="p-5 rounded-xl border border-[#303030] bg-[#202020] space-y-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-3">
                <div className="h-10 w-10 rounded-lg bg-[#262626] border border-[#383838] flex items-center justify-center">
                  <KeyRound className="h-5 w-5 text-[#4CAF74]" />
                </div>
                <div>
                  <h3 className="text-sm font-medium text-[#F5F5F5]">Managed User Auth & Sessions</h3>
                  <p className="text-xs text-[#949494]">
                    Passwordless Magic Links, GitHub OAuth, and multi-tenant personal workspaces
                  </p>
                </div>
              </div>

              <div className="flex items-center gap-2">
                <button
                  onClick={openAuthModal}
                  className="flex items-center gap-1.5 rounded-lg bg-[#238636] hover:bg-[#2EA043] text-white font-medium px-3 py-1.5 text-xs transition shadow-sm cursor-pointer"
                >
                  <KeyRound className="h-3.5 w-3.5" />
                  {authUser ? "Account / Switch User" : "Sign In"}
                </button>
              </div>
            </div>

            {authUser ? (
              <div className="p-3 rounded-lg bg-[#1D2B20] border border-[#2B4E32] text-xs flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <CheckCircle2 className="h-4 w-4 text-[#4CAF74]" />
                  <span className="text-[#F5F5F5] font-medium">Logged in as {authUser.display_name}</span>
                  {authUser.email && <span className="text-[#949494]">({authUser.email})</span>}
                </div>
                <div className="flex items-center gap-3">
                  <span className="text-[11px] font-mono text-[#888888]">
                    Workspaces: {authUser.workspaces.map((w) => w.workspace_name).join(", ") || "Default"}
                  </span>
                  <button
                    onClick={authSignOut}
                    className="text-[11px] text-[#D96B6B] hover:underline cursor-pointer"
                  >
                    Sign Out
                  </button>
                </div>
              </div>
            ) : (
              <div className="p-3 rounded-lg bg-[#262626] border border-[#333333] text-xs text-[#949494] flex items-center justify-between">
                <span>Not signed in. Click above to sign in or configure your authentication connection.</span>
                <button
                  onClick={openAuthModal}
                  className="text-xs text-[#4CAF74] hover:underline cursor-pointer"
                >
                  Configure
                </button>
              </div>
            )}
          </div>
        </div>

        {/* Section 2: GitHub App Automation */}
        <div className="pt-4 border-t border-[#303030]">
          <div className="flex items-center justify-between mb-4">
            <div className="flex items-center gap-2">
              <FolderGit2 className="h-4 w-4 text-[#949494]" />
              <h2 className="text-xs font-semibold text-[#F5F5F5] uppercase tracking-wider">
                GitHub App Integration
              </h2>
            </div>
            <span className="text-xs text-[#949494] font-mono">
              {repos.length} Enrolled Repositor{repos.length === 1 ? "y" : "ies"}
            </span>
          </div>

          <div className="p-5 rounded-xl border border-[#303030] bg-[#202020] space-y-6">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-3">
                <div className="h-10 w-10 rounded-lg bg-[#262626] border border-[#383838] flex items-center justify-center">
                  <ShieldCheck className="h-5 w-5 text-[#4CAF74]" />
                </div>
                <div>
                  <h3 className="text-sm font-medium text-[#F5F5F5]">ORION GitHub App & Account Linking</h3>
                  <p className="text-xs text-[#949494]">
                    PKCE identity linking & scoped installation tokens for safe background CI repair
                  </p>
                </div>
              </div>

              <div className="flex items-center gap-2">
                {connections.length > 0 ? (
                  <div className="flex items-center gap-2">
                    <span className="px-2.5 py-1 rounded text-xs font-mono bg-[#1E3524] text-[#4CAF74] border border-[#2F5E3A] flex items-center gap-1.5">
                      <CheckCircle2 className="h-3.5 w-3.5" /> @{connections[0].github_username}
                    </span>
                    <button
                      onClick={() => handleDisconnectGitHub(connections[0].id)}
                      className="px-2.5 py-1 rounded text-xs bg-[#2D1B1B] hover:bg-[#3E2424] text-[#D96B6B] border border-[#5E2B2B] transition"
                    >
                      Disconnect
                    </button>
                  </div>
                ) : (
                  <div className="flex items-center gap-2">
                    <button
                      onClick={handleConnectGitHub}
                      disabled={isConnectingGitHub || loading}
                      className="px-3 py-1.5 rounded-lg bg-[#238636] hover:bg-[#2EA043] text-white text-xs font-medium flex items-center gap-1.5 transition shadow-sm"
                    >
                      <LinkIcon className="h-3.5 w-3.5" /> {needsGitHubSetup ? "Set up GitHub" : "Connect GitHub"}
                    </button>
                  </div>
                )}
              </div>
            </div>

            {/* Stateful installation onboarding */}
            <div className="rounded-lg border border-[#2C2C2C] bg-[#191919] p-3 flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
              <div className="flex flex-col gap-1">
                <label className="text-[10px] font-mono uppercase text-[#949494]">
                  Target workspace for the installation
                </label>
                <select
                  value={selectedWorkspaceId}
                  onChange={(e) => setSelectedWorkspaceId(e.target.value)}
                  className="rounded-lg border border-[#383838] bg-[#262626] px-2 py-1 text-xs text-[#F5F5F5] outline-none"
                >
                  {workspaces.length === 0 && (
                    <option value="">No workspaces available (Connect GitHub to link your account)</option>
                  )}
                  {workspaces.map((w) => (
                    <option key={w.workspace_id} value={w.workspace_id}>
                      {w.workspace_name} ({w.role})
                    </option>
                  ))}
                </select>
              </div>
              <div className="flex flex-col items-start gap-1 md:items-end">
                <button
                  onClick={handleInstallApp}
                  disabled={
                    isStartingInstall ||
                    !githubHealth?.app_verified ||
                    !githubHealth?.account_connected ||
                    connections.length === 0 ||
                    !selectedWorkspaceId ||
                    !["admin", "owner"].includes(
                      (workspaces.find((w) => w.workspace_id === selectedWorkspaceId)?.role || "").toLowerCase()
                    )
                  }
                  className="px-3 py-1.5 rounded-lg bg-[#238636] hover:bg-[#2EA043] text-white text-xs font-medium flex items-center gap-1.5 transition shadow-sm disabled:opacity-40"
                >
                  {isStartingInstall ? (
                    <RefreshCw className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <FolderGit2 className="h-3.5 w-3.5" />
                  )}
                  Install GitHub App
                </button>
                <span className="text-[10px] text-[#737373] max-w-xs md:text-right">
                  Requires admin/owner role. GitHub ownership is verified server-side before the
                  installation is bound.
                </span>
              </div>
            </div>

            {/* Health / Diagnostics Banner */}
            {githubHealth && (
              <div
                className={`p-3 rounded-lg text-xs flex flex-col md:flex-row md:items-center justify-between gap-2.5 ${
                  githubHealth.status === "connected"
                    ? "bg-[#1A2E20] border border-[#2F5E3A] text-[#4CAF74]"
                    : githubHealth.status === "error"
                    ? "bg-[#2D1B1B] border border-[#5E2B2B] text-[#D96B6B]"
                    : githubHealth.status === "not_authenticated"
                    ? "bg-[#2A2315] border border-[#54421B] text-[#E0A842]"
                    : "bg-[#262626] border border-[#383838] text-[#949494]"
                }`}
              >
                <div className="flex items-center gap-2">
                  {githubHealth.status === "connected" ? (
                    <CheckCircle2 className="h-4 w-4 shrink-0 text-[#4CAF74]" />
                  ) : githubHealth.status === "error" ? (
                    <XCircle className="h-4 w-4 shrink-0 text-[#D96B6B]" />
                  ) : githubHealth.status === "not_authenticated" ? (
                    <UserIcon className="h-4 w-4 shrink-0 text-[#E0A842]" />
                  ) : (
                    <AlertTriangle className="h-4 w-4 shrink-0 text-[#949494]" />
                  )}
                  <div>
                    <p>{githubHealth.message}</p>
                  </div>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  {connections.length > 0 && !githubHealth.account_connected && (
                    <button onClick={handleConnectGitHub} disabled={isConnectingGitHub}
                      className="px-2 py-1 rounded bg-[#238636] text-white disabled:opacity-40">
                      Reconnect GitHub
                    </button>
                  )}
                  {githubHealth.status === "not_configured" && (
                    <Link href="/setup/github" className="px-2 py-1 rounded bg-[#333333] text-[11px] text-[#F5F5F5]">
                      Administrator setup
                    </Link>
                  )}
                  <button
                    onClick={loadData}
                    className="px-2 py-1 rounded bg-[#333333] hover:bg-[#3E3E3E] text-[11px] text-[#F5F5F5] transition"
                  >
                    Recheck
                  </button>
                </div>
              </div>
            )}

            {/* Installations Overview */}
            {installations.length > 0 && (
              <div>
                <div className="text-[11px] font-mono text-[#949494] mb-2 uppercase">
                  Authorized GitHub App Installations ({installations.length}):
                </div>
                <div className="space-y-2">
                  {installations.map((inst) => (
                    <div
                      key={inst.id}
                      className="p-3 rounded-lg border border-[#2C2C2C] bg-[#191919] flex items-center justify-between"
                    >
                      <div>
                        <div className="text-xs font-medium text-[#F5F5F5]">
                          {inst.installation_owner || `Installation #${inst.github_installation_id}`} ({inst.account_type})
                        </div>
                        <div className="flex flex-wrap items-center gap-1.5 mt-1">
                          {Object.keys(inst.permissions || {}).length === 0 ? (
                            <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-[#262626] text-[#949494]">
                              No permissions reported
                            </span>
                          ) : (
                            Object.entries(inst.permissions).map(([permission, level]) => (
                              <span
                                key={permission}
                                className={`text-[10px] font-mono px-1.5 py-0.5 rounded border ${
                                  String(level).toLowerCase() === "write"
                                    ? "bg-[#1E3524] text-[#4CAF74] border-[#2F5E3A]"
                                    : "bg-[#262626] text-[#A0A0A0] border-[#383838]"
                                }`}
                              >
                                {permission}: {String(level)}
                              </span>
                            ))
                          )}
                        </div>
                      </div>
                      <div className="flex items-center gap-2 shrink-0">
                        <button
                          onClick={() => handleSyncInstallation(inst.id)}
                          disabled={syncingInstallation === inst.id}
                          className="px-2 py-1 rounded text-[10px] font-mono bg-[#262626] text-[#C7C7C7] border border-[#383838] hover:bg-[#2D2D2D] transition disabled:opacity-50 flex items-center gap-1"
                          title="Reconcile tracked repositories with this GitHub installation"
                        >
                          <RefreshCw className={`h-3 w-3 ${syncingInstallation === inst.id ? "animate-spin" : ""}`} />
                          Sync repos
                        </button>
                        <span
                          className={`px-2 py-0.5 rounded text-[10px] font-mono border ${
                            inst.verified
                              ? "bg-[#1E3524] text-[#4CAF74] border-[#2F5E3A]"
                              : "bg-[#332519] text-[#D4A557] border-[#523B28]"
                          }`}
                        >
                          {inst.verified ? "Ownership verified" : "Unverified"}
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Enrolled Repositories with Automation Toggles */}
            <div>
              <div className="text-[11px] font-mono text-[#949494] mb-2 uppercase">
                Enrolled Repositories & Automation Consent ({repos.length}):
              </div>
              {repos.length === 0 ? (
                <div className="p-4 rounded-lg border border-[#2C2C2C] bg-[#1C1C1C] text-center text-xs text-[#949494]">
                  No repositories enrolled yet. Install the ORION GitHub App on your account or organization to begin.
                </div>
              ) : (
                <div className="space-y-3">
                  {repos.map((r) => (
                    <div
                      key={r.id}
                      className="p-3 rounded-lg border border-[#303030] bg-[#1C1C1C] flex flex-col md:flex-row md:items-center justify-between gap-3"
                    >
                      <div className="flex items-center gap-2.5">
                        <FolderGit2 className="h-4 w-4 text-[#949494]" />
                        <div>
                          <div className="flex items-center gap-2">
                            <span className="text-xs font-medium text-[#F5F5F5]">{r.full_name}</span>
                            {r.is_private && (
                              <span className="text-[10px] font-mono px-1.5 py-0.2 rounded bg-[#332519] text-[#D4A557] border border-[#523B28]">
                                Private
                              </span>
                            )}
                          </div>
                          <div className="text-[10px] font-mono text-[#737373]">
                            Branch: {r.default_branch} • Status: {r.enabled ? "Active" : "Disabled"}
                          </div>
                        </div>
                      </div>

                      <div className="flex flex-wrap items-center gap-2">
                        <button
                          onClick={() =>
                            handleToggleAutomation(r.id, { enable_monitoring: !r.enable_monitoring })
                          }
                          className={`px-2.5 py-1 rounded text-xs font-mono transition border ${
                            r.enable_monitoring
                              ? "bg-[#1E3524] text-[#4CAF74] border-[#2F5E3A]"
                              : "bg-[#262626] text-[#737373] border-[#383838]"
                          }`}
                        >
                          CI Monitoring: {r.enable_monitoring ? "ON" : "OFF"}
                        </button>

                        <button
                          onClick={() =>
                            handleToggleAutomation(r.id, { enable_diagnosis: !r.enable_diagnosis })
                          }
                          className={`px-2.5 py-1 rounded text-xs font-mono transition border ${
                            r.enable_diagnosis
                              ? "bg-[#1E3524] text-[#4CAF74] border-[#2F5E3A]"
                              : "bg-[#262626] text-[#737373] border-[#383838]"
                          }`}
                        >
                          Diagnosis: {r.enable_diagnosis ? "ON" : "OFF"}
                        </button>

                        <button
                          onClick={() =>
                            handleToggleAutomation(r.id, { enable_repair: !r.enable_repair })
                          }
                          className={`px-2.5 py-1 rounded text-xs font-mono transition border ${
                            r.enable_repair
                              ? "bg-[#1E3524] text-[#4CAF74] border-[#2F5E3A]"
                              : "bg-[#262626] text-[#737373] border-[#383838]"
                          }`}
                        >
                          Repair: {r.enable_repair ? "ON" : "OFF"}
                        </button>

                        <button
                          onClick={() =>
                            handleToggleAutomation(r.id, { enable_draft_pr: !r.enable_draft_pr })
                          }
                          className={`px-2.5 py-1 rounded text-xs font-mono transition border ${
                            r.enable_draft_pr
                              ? "bg-[#1E2E3D] text-[#58A6FF] border-[#264D73]"
                              : "bg-[#262626] text-[#737373] border-[#383838]"
                          }`}
                        >
                          Draft PRs: {r.enable_draft_pr ? "ON" : "OFF"}
                        </button>

                        <a
                          href={`/repositories?repo=${r.id}`}
                          className="px-2.5 py-1 rounded text-xs font-mono bg-[#262626] text-[#C7C7C7] border border-[#383838] hover:bg-[#2D2D2D] transition"
                        >
                          Manage
                        </a>

                        {r.enabled && (
                          <button
                            onClick={() => handleEmergencyDisable(r.id)}
                            title="Emergency disable automation and cancel active tasks"
                            className="p-1 rounded bg-[#2D1B1B] hover:bg-[#3E2424] text-[#D96B6B] border border-[#5E2B2B] transition"
                          >
                            <PowerOff className="h-3.5 w-3.5" />
                          </button>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      </div>

    </div>
  );
}
