"use client";

import React, { useMemo, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Cpu,
  Eye,
  KeyRound,
  RefreshCw,
  Search,
  Sparkles,
  Trash2,
  Wrench,
  XCircle,
} from "lucide-react";
import { api } from "../../lib/api-client";
import type { ProviderInfo } from "../../types/contracts";

const PROVIDER_CATEGORIES = [
  "All",
  "Commercial APIs",
  "Model Routers",
  "Cloud AI Platforms",
  "Open-Source Inference",
  "Local Models",
  "Custom Endpoints",
] as const;

interface ProviderCatalogSectionProps {
  providers: ProviderInfo[];
  onRefresh: () => Promise<void>;
  onNotice?: (message: string) => void;
}

export function ProviderCatalogSection({
  providers,
  onRefresh,
  onNotice,
}: ProviderCatalogSectionProps) {
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState<string>("All");
  const [configuredOnly, setConfiguredOnly] = useState(false);
  const [capFilter, setCapFilter] = useState<"all" | "tools" | "vision" | "json">("all");

  const [keyInputs, setKeyInputs] = useState<Record<string, string>>({});
  const [baseUrlInputs, setBaseUrlInputs] = useState<Record<string, string>>({});
  const [accountInputs, setAccountInputs] = useState<Record<string, string>>({});

  const [testingProvider, setTestingProvider] = useState<string | null>(null);
  const [savingProvider, setSavingProvider] = useState<string | null>(null);
  const [discoveringProvider, setDiscoveringProvider] = useState<string | null>(null);
  const [removingProvider, setRemovingProvider] = useState<string | null>(null);

  const [testResults, setTestResults] = useState<
    Record<string, { success: boolean; message: string }>
  >({});
  const [discoveryResults, setDiscoveryResults] = useState<
    Record<string, { models: string[]; source: string; verified: boolean; message?: string }>
  >({});

  const filteredProviders = useMemo(() => {
    const q = search.trim().toLowerCase();
    return providers.filter((p) => {
      if (category !== "All" && (p.category || "Commercial APIs") !== category) return false;
      if (configuredOnly && !p.has_api_key) return false;
      if (capFilter !== "all" && p.model_specs?.length) {
        const hasCap = p.model_specs.some((m) => {
          if (capFilter === "tools") return m.supports_tool_calls;
          if (capFilter === "vision") return m.supports_vision;
          if (capFilter === "json") return m.supports_structured_output;
          return true;
        });
        if (!hasCap) return false;
      }
      if (!q) return true;
      return (
        p.name.toLowerCase().includes(q) ||
        (p.display_name || "").toLowerCase().includes(q) ||
        (p.category || "").toLowerCase().includes(q) ||
        p.models.some((m) => m.toLowerCase().includes(q))
      );
    });
  }, [providers, search, category, configuredOnly, capFilter]);

  const handleSave = async (p: ProviderInfo) => {
    const key = (keyInputs[p.name] || "").trim();
    const baseUrl =
      (baseUrlInputs[p.name] ?? p.configured_base_url ?? p.default_base_url ?? "").trim() || undefined;
    const accountId =
      (accountInputs[p.name] ?? p.configured_account_id ?? "").trim() || undefined;

    if (!key && p.auth_method !== "optional_local") return;
    setSavingProvider(p.name);
    try {
      await api.configureProvider(p.name, key, baseUrl, accountId);
      setKeyInputs((prev) => ({ ...prev, [p.name]: "" }));
      onNotice?.(`Encrypted configuration saved for ${p.display_name || p.name}.`);
      await onRefresh();
    } catch (err) {
      onNotice?.(`Error: ${err instanceof Error ? err.message : "Failed to save provider"}`);
    } finally {
      setSavingProvider(null);
    }
  };

  const handleTest = async (p: ProviderInfo) => {
    setTestingProvider(p.name);
    try {
      const customKey = (keyInputs[p.name] || "").trim() || undefined;
      const customAccount = (accountInputs[p.name] || "").trim() || undefined;
      const customBaseUrl = (baseUrlInputs[p.name] || "").trim() || undefined;
      const res = await api.testProvider(
        p.name,
        p.default_model || p.models[0],
        customKey,
        customAccount,
        customBaseUrl
      );
      setTestResults((prev) => ({
        ...prev,
        [p.name]: { success: res.success, message: res.message },
      }));
      await onRefresh();
    } catch (err) {
      setTestResults((prev) => ({
        ...prev,
        [p.name]: {
          success: false,
          message: err instanceof Error ? err.message : "Connection test failed",
        },
      }));
    } finally {
      setTestingProvider(null);
    }
  };

  const handleDiscover = async (p: ProviderInfo) => {
    setDiscoveringProvider(p.name);
    try {
      const res = await api.discoverProviderModels(p.name, undefined, true);
      setDiscoveryResults((prev) => ({ ...prev, [p.name]: res }));
      await onRefresh();
    } catch (err) {
      onNotice?.(`Error: ${err instanceof Error ? err.message : "Model discovery failed"}`);
    } finally {
      setDiscoveringProvider(null);
    }
  };

  const handleRemove = async (p: ProviderInfo) => {
    setRemovingProvider(p.name);
    try {
      await api.removeProviderCredential(p.name);
      onNotice?.(`Removed credential for ${p.display_name || p.name}.`);
      await onRefresh();
    } catch (err) {
      onNotice?.(`Error: ${err instanceof Error ? err.message : "Failed to remove credential"}`);
    } finally {
      setRemovingProvider(null);
    }
  };

  return (
    <div className="@container">
      {/* Header + Counters */}
      <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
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

      {/* Filter & Search Toolbar */}
      <div className="mb-4 space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex-1 min-w-[220px] flex items-center gap-2 rounded-lg border border-[#343434] bg-[#202020] px-3 py-1.5">
            <Search className="h-3.5 w-3.5 text-[#888888]" />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search providers or model IDs..."
              className="w-full bg-transparent text-xs text-[#F5F5F5] placeholder:text-[#666666] outline-none"
            />
          </div>

          <button
            type="button"
            onClick={() => setConfiguredOnly((c) => !c)}
            className={`px-3 py-1.5 rounded-lg text-xs border transition cursor-pointer ${
              configuredOnly
                ? "border-[#4CAF74] bg-[#1E3524] text-[#4CAF74]"
                : "border-[#343434] bg-[#202020] text-[#949494] hover:text-[#F5F5F5]"
            }`}
          >
            Configured Only
          </button>

          <div className="flex items-center gap-1 rounded-lg border border-[#343434] bg-[#202020] p-0.5 text-[11px]">
            {(
              [
                { id: "all", label: "All Caps", icon: Sparkles },
                { id: "tools", label: "Tools", icon: Wrench },
                { id: "vision", label: "Vision", icon: Eye },
              ] as const
            ).map((item) => {
              const Icon = item.icon;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setCapFilter(item.id)}
                  className={`flex items-center gap-1 px-2 py-1 rounded-md cursor-pointer ${
                    capFilter === item.id
                      ? "bg-[#2F2F2F] text-[#F5F5F5]"
                      : "text-[#888888] hover:text-[#F5F5F5]"
                  }`}
                >
                  <Icon className="h-3 w-3" />
                  <span>{item.label}</span>
                </button>
              );
            })}
          </div>
        </div>

        {/* Category Pills */}
        <div className="flex flex-wrap gap-1.5">
          {PROVIDER_CATEGORIES.map((cat) => (
            <button
              key={cat}
              type="button"
              onClick={() => setCategory(cat)}
              className={`px-2.5 py-1 rounded-md text-[11px] font-medium border transition cursor-pointer ${
                category === cat
                  ? "bg-[#2C2C2C] border-[#505050] text-[#F5F5F5]"
                  : "bg-[#1A1A1A] border-[#2C2C2C] text-[#8E8E8E] hover:text-[#D5D5D5]"
              }`}
            >
              {cat}
            </button>
          ))}
        </div>
      </div>

      {/* Responsive Provider Card Grid (2 -> 3 -> 4 columns based on available width) */}
      <div className="grid grid-cols-1 md:grid-cols-2 @[920px]:grid-cols-3 @[1320px]:grid-cols-4 gap-4">
        {filteredProviders.map((p) => {
          const testResult = testResults[p.name] ?? (
            p.last_tested_at && p.last_test_ok !== null && p.last_test_ok !== undefined
              ? { success: Boolean(p.last_test_ok), message: p.last_test_message || "Tested" }
              : undefined
          );
          const discovery = discoveryResults[p.name];
          const modelsList = discovery?.models?.length ? discovery.models : p.models;
          const isTesting = testingProvider === p.name;
          const isSaving = savingProvider === p.name;
          const isDiscovering = discoveringProvider === p.name;
          const isRemoving = removingProvider === p.name;

          const needsBaseUrl = Boolean(p.allow_custom_base_url || p.required_fields?.includes("base_url"));
          const needsAccount = Boolean(
            p.required_fields?.includes("account_id") ||
              p.name === "cloudflare" ||
              p.name === "bedrock" ||
              p.name === "vertex_ai"
          );

          const accountPlaceholder =
            p.name === "bedrock"
              ? "AWS Region (e.g. us-east-1)"
              : p.name === "vertex_ai"
                ? "GCP Project@Region (e.g. my-proj@us-central1)"
                : "Account ID";

          return (
            <div
              key={p.name}
              className="p-5 rounded-xl border border-[#303030] bg-[#202020] flex flex-col justify-between"
            >
              <div>
                <div className="flex items-center justify-between gap-2 mb-2">
                  <div className="flex items-center gap-2 min-w-0">
                    <span className="text-sm font-medium text-[#F5F5F5] truncate">
                      {p.display_name || p.name}
                    </span>
                    <span className="px-2 py-0.5 rounded text-[10px] font-mono bg-[#2B2B2B] text-[#949494] border border-[#3A3A3A] shrink-0">
                      {p.provider_type === "native" ? "Native" : "OpenAI-Compat"}
                    </span>
                  </div>

                  <span
                    className={`text-[10px] font-mono px-2 py-0.5 rounded flex items-center gap-1 shrink-0 ${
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

                <p className="text-xs text-[#949494] mb-3">
                  {p.setup_hint || `${p.category || "Provider"} inference integration`}
                </p>

                {/* Model Catalog + Discovery */}
                <div className="mb-4">
                  <div className="flex items-center justify-between mb-1.5">
                    <span className="text-[10px] font-mono text-[#949494] uppercase">
                      Model Catalog ({modelsList.length})
                      {discovery && (
                        <span className="ml-1.5 text-[#58A6FF]">
                          [{discovery.source}]
                        </span>
                      )}
                    </span>
                    {p.supports_discovery !== false && (
                      <button
                        type="button"
                        disabled={isDiscovering}
                        onClick={() => void handleDiscover(p)}
                        className="text-[10px] font-mono text-[#949494] hover:text-[#F5F5F5] flex items-center gap-1 cursor-pointer disabled:opacity-50"
                      >
                        <RefreshCw className={`h-2.5 w-2.5 ${isDiscovering ? "animate-spin" : ""}`} />
                        <span>Discover</span>
                      </button>
                    )}
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {modelsList.slice(0, 4).map((m) => (
                      <span
                        key={m}
                        className="text-[10px] font-mono bg-[#262626] border border-[#343434] px-2 py-0.5 rounded text-[#C7C7C7] max-w-[200px] truncate"
                      >
                        {m}
                      </span>
                    ))}
                  </div>
                </div>
              </div>

              <div>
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

                <div className="pt-3 border-t border-[#2C2C2C] flex flex-col gap-2">
                  {needsBaseUrl && (
                    <input
                      type="text"
                      value={baseUrlInputs[p.name] ?? p.configured_base_url ?? p.default_base_url ?? ""}
                      placeholder="https://endpoint.example.com/v1"
                      onChange={(e) =>
                        setBaseUrlInputs((prev) => ({ ...prev, [p.name]: e.target.value }))
                      }
                      className="w-full rounded-lg border border-[#343434] bg-[#262626] px-2.5 py-1 text-xs font-mono text-[#F5F5F5] placeholder:text-[#666666] focus:outline-none focus:border-[#555555]"
                    />
                  )}
                  {needsAccount && (
                    <input
                      type="text"
                      value={accountInputs[p.name] ?? p.configured_account_id ?? ""}
                      placeholder={accountPlaceholder}
                      onChange={(e) =>
                        setAccountInputs((prev) => ({ ...prev, [p.name]: e.target.value }))
                      }
                      className="w-full rounded-lg border border-[#343434] bg-[#262626] px-2.5 py-1 text-xs font-mono text-[#F5F5F5] placeholder:text-[#666666] focus:outline-none focus:border-[#555555]"
                    />
                  )}
                  <div className="flex items-center gap-2">
                    <div className="relative flex-1 min-w-0">
                      <KeyRound className="h-3 w-3 text-[#666666] absolute left-2.5 top-2" />
                      <input
                        type="password"
                        value={keyInputs[p.name] || ""}
                        placeholder={
                          p.auth_method === "optional_local"
                            ? "Optional local API key"
                            : p.has_api_key
                              ? "•••••••••••••••• (replace key)"
                              : p.auth_method === "aws_sigv4"
                                ? "ACCESS_KEY:SECRET_KEY"
                                : "Paste API key..."
                        }
                        onChange={(e) =>
                          setKeyInputs((prev) => ({ ...prev, [p.name]: e.target.value }))
                        }
                        className="w-full rounded-lg border border-[#343434] bg-[#262626] pl-7 pr-2.5 py-1 text-xs text-[#F5F5F5] placeholder:text-[#666666] focus:outline-none focus:border-[#555555]"
                      />
                    </div>
                    <button
                      type="button"
                      onClick={() => void handleSave(p)}
                      disabled={
                        isSaving ||
                        (!keyInputs[p.name]?.trim() && p.auth_method !== "optional_local")
                      }
                      className="px-2.5 py-1 rounded-lg border border-[#3A3A3A] bg-[#2B2B2B] hover:bg-[#383838] text-xs font-medium text-[#F5F5F5] transition disabled:opacity-40 cursor-pointer"
                    >
                      {isSaving ? "Saving..." : "Save"}
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleTest(p)}
                      disabled={isTesting}
                      className="px-2.5 py-1 rounded-lg bg-[#383838] hover:bg-[#444444] text-xs font-medium text-[#F5F5F5] transition disabled:opacity-50 flex items-center gap-1 cursor-pointer"
                    >
                      {isTesting ? <RefreshCw className="h-3 w-3 animate-spin" /> : "Test"}
                    </button>
                    {p.has_api_key && (
                      <button
                        type="button"
                        disabled={isRemoving}
                        onClick={() => void handleRemove(p)}
                        title="Remove configured credential"
                        className="p-1 rounded-lg border border-[#3A3A3A] bg-[#2B2B2B] hover:bg-[#3A2020] text-[#D96B6B] cursor-pointer disabled:opacity-40"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    )}
                  </div>
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
