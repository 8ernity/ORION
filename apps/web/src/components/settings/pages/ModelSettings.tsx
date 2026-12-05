"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowDown, ArrowUp, Check, KeyRound, Loader2, RefreshCw, Search, Trash2 } from "lucide-react";
import { api } from "../../../lib/api-client";
import { ProviderInfo } from "../../../types/contracts";
import { useAuth } from "../../auth/AuthProvider";
import { useSettingsTheme } from "../../theme/ThemeProvider";
import { SettingsConfirmDialog, SettingsRow, SettingsSection, SettingsSelect } from "../SettingsPrimitives";

const CATEGORIES = [
  "All",
  "Commercial APIs",
  "Model Routers",
  "Cloud AI Platforms",
  "Open-Source Inference",
  "Local Models",
  "Custom Endpoints",
] as const;

export function ModelSettings({ highlightId }: { highlightId?: string | null }) {
  const { user } = useAuth();
  const { preferences, commitUserPreferences } = useSettingsTheme();
  const [providers, setProviders] = useState<ProviderInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState<string>("All");
  const [configuredOnly, setConfiguredOnly] = useState(false);

  const [editingProvider, setEditingProvider] = useState<string | null>(null);
  const [keyInput, setKeyInput] = useState("");
  const [baseUrlInput, setBaseUrlInput] = useState("");
  const [accountInput, setAccountInput] = useState("");
  const [testing, setTesting] = useState<string | null>(null);
  const [discovering, setDiscovering] = useState<string | null>(null);
  const [removingProvider, setRemovingProvider] = useState<string | null>(null);
  const [diagnostics, setDiagnostics] = useState<Record<string, { ok: boolean; text: string }>>({});
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const primaryWs = user?.workspaces?.[0]?.workspace_id;
  const canAdmin = Boolean(
    user?.workspaces?.some((w) => ["admin", "owner"].includes(w.role.toLowerCase()))
  );

  const fallbackOrder = preferences?.personalization?.model_fallback_order || [
    "openrouter",
    "cloudflare",
    "gemini",
    "groq",
  ];
  const defaultModel = preferences?.personalization?.default_model || "";

  const loadProviders = useCallback(async () => {
    setLoading(true);
    try {
      const list = await api.listProviders(primaryWs);
      setProviders(list);
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : "Failed to load model providers." });
    } finally {
      setLoading(false);
    }
  }, [primaryWs]);

  useEffect(() => {
    void loadProviders();
  }, [loadProviders]);

  const filteredProviders = useMemo(() => {
    const q = search.trim().toLowerCase();
    return providers.filter((p) => {
      if (category !== "All" && (p.category || "Commercial APIs") !== category) return false;
      if (configuredOnly && !p.has_api_key) return false;
      if (!q) return true;
      return (
        p.name.toLowerCase().includes(q) ||
        (p.display_name || "").toLowerCase().includes(q) ||
        p.models.some((m) => m.toLowerCase().includes(q))
      );
    });
  }, [providers, search, category, configuredOnly]);

  const handleSaveKey = async (p: ProviderInfo) => {
    if (!keyInput.trim() && p.auth_method !== "optional_local") return;
    setMsg(null);
    try {
      await api.configureProvider(
        p.name,
        keyInput.trim(),
        baseUrlInput.trim() || undefined,
        accountInput.trim() || undefined
      );
      setEditingProvider(null);
      setKeyInput("");
      setBaseUrlInput("");
      setAccountInput("");
      setMsg({
        ok: true,
        text: `Encrypted configuration saved for ${p.display_name || p.name}. Keys are never returned in plaintext.`,
      });
      await loadProviders();
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : "Failed to save key." });
    }
  };

  const handleTest = async (p: ProviderInfo) => {
    setTesting(p.name);
    try {
      const res = await api.testProvider(p.name, p.default_model || p.models[0]);
      setDiagnostics((prev) => ({
        ...prev,
        [p.name]: { ok: res.success, text: res.message },
      }));
    } catch (err) {
      setDiagnostics((prev) => ({
        ...prev,
        [p.name]: { ok: false, text: err instanceof Error ? err.message : "Connection test failed." },
      }));
    } finally {
      setTesting(null);
    }
  };

  const handleDiscover = async (p: ProviderInfo) => {
    setDiscovering(p.name);
    try {
      const res = await api.discoverProviderModels(p.name, primaryWs, true);
      setDiagnostics((prev) => ({
        ...prev,
        [p.name]: {
          ok: res.verified,
          text: `Discovered ${res.models.length} model(s) [${res.source}]`,
        },
      }));
      await loadProviders();
    } catch (err) {
      setDiagnostics((prev) => ({
        ...prev,
        [p.name]: { ok: false, text: err instanceof Error ? err.message : "Discovery failed." },
      }));
    } finally {
      setDiscovering(null);
    }
  };

  const handleRemove = async () => {
    if (!removingProvider) return;
    const prov = removingProvider;
    setRemovingProvider(null);
    setMsg(null);
    try {
      await api.removeProviderCredential(prov, primaryWs);
      setMsg({ ok: true, text: `Removed credential for ${prov}.` });
      await loadProviders();
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : "Failed to remove credential." });
    }
  };

  const moveFallback = async (idx: number, dir: -1 | 1) => {
    const nextIdx = idx + dir;
    if (nextIdx < 0 || nextIdx >= fallbackOrder.length) return;
    const copy = [...fallbackOrder];
    const [item] = copy.splice(idx, 1);
    copy.splice(nextIdx, 0, item);
    try {
      await commitUserPreferences({
        personalization: { ...preferences?.personalization, model_fallback_order: copy },
      });
      setMsg({ ok: true, text: "Updated fallback order." });
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : "Failed to update fallback order." });
    }
  };

  const allModels = providers.flatMap((p) =>
    p.models.map((m) => ({ value: `${p.name}:${m}`, label: `${p.display_name || p.name}: ${m}` }))
  );

  if (loading) {
    return (
      <div className="py-8 flex items-center gap-2 text-sm" style={{ color: "var(--orion-text-secondary)" }}>
        <Loader2 className="h-4 w-4 animate-spin" /> Loading model providers...
      </div>
    );
  }

  return (
    <div>
      {msg && (
        <div
          className="mb-4 rounded-lg px-3.5 py-2 text-[13px]"
          style={{
            backgroundColor: msg.ok ? "rgba(76, 175, 116, 0.12)" : "rgba(217, 107, 107, 0.14)",
            color: msg.ok ? "#4CAF74" : "#D96B6B",
          }}
        >
          {msg.text}
        </div>
      )}

      <SettingsSection title="Default Model & Fallback Order" description="Controls preferred inference routing when multiple providers are configured.">
        <SettingsRow
          id="fallback-order"
          highlighted={highlightId === "fallback-order"}
          label="Default AI Model"
          description="Selected automatically when starting new sessions."
        >
          <SettingsSelect
            ariaLabel="Default AI model"
            value={defaultModel}
            onChange={(val) =>
              commitUserPreferences({
                personalization: { ...preferences?.personalization, default_model: val },
              })
            }
            options={[{ value: "", label: "Automatic" }, ...allModels]}
          />
        </SettingsRow>

        <SettingsRow label="Fallback Order" description="Priority sequence when primary provider hits rate limits or errors.">
          <div className="flex flex-col gap-1.5 w-64">
            {fallbackOrder.map((prov, idx) => (
              <div
                key={prov}
                className="flex items-center justify-between rounded-lg px-2.5 py-1 text-xs"
                style={{ backgroundColor: "var(--orion-surface)", border: "1px solid var(--orion-border)" }}
              >
                <span className="font-mono capitalize">{idx + 1}. {prov}</span>
                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    disabled={idx === 0}
                    onClick={() => moveFallback(idx, -1)}
                    className="p-0.5 disabled:opacity-30 cursor-pointer"
                    aria-label={`Move ${prov} up`}
                  >
                    <ArrowUp className="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="button"
                    disabled={idx === fallbackOrder.length - 1}
                    onClick={() => moveFallback(idx, 1)}
                    className="p-0.5 disabled:opacity-30 cursor-pointer"
                    aria-label={`Move ${prov} down`}
                  >
                    <ArrowDown className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        </SettingsRow>
      </SettingsSection>

      <SettingsSection title="Provider Credentials" description="API keys are encrypted at rest with post-quantum hybrid ML-KEM-768 + X25519 + AES-256-GCM and never returned in plaintext.">
        {/* Search & Category Filter */}
        <div className="mb-3 space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <div
              className="flex-1 min-w-[200px] flex items-center gap-2 rounded-lg px-3 py-1.5"
              style={{ backgroundColor: "var(--orion-surface)", border: "1px solid var(--orion-border)" }}
            >
              <Search className="h-3.5 w-3.5 opacity-60" />
              <input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search providers or models..."
                className="w-full bg-transparent text-xs outline-none"
              />
            </div>
            <button
              type="button"
              onClick={() => setConfiguredOnly((v) => !v)}
              className="px-3 py-1.5 rounded-lg text-xs cursor-pointer"
              style={{
                backgroundColor: configuredOnly ? "rgba(76,175,116,0.14)" : "var(--orion-surface)",
                color: configuredOnly ? "#4CAF74" : "var(--orion-text-secondary)",
                border: "1px solid var(--orion-border)",
              }}
            >
              Configured Only
            </button>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {CATEGORIES.map((cat) => (
              <button
                key={cat}
                type="button"
                onClick={() => setCategory(cat)}
                className="px-2.5 py-1 rounded-md text-[11px] cursor-pointer"
                style={{
                  backgroundColor: category === cat ? "var(--orion-accent-dim)" : "var(--orion-surface)",
                  color: category === cat ? "var(--orion-accent)" : "var(--orion-text-secondary)",
                  border: "1px solid var(--orion-border)",
                }}
              >
                {cat}
              </button>
            ))}
          </div>
        </div>

        {filteredProviders.map((p, idx) => {
          const diag = diagnostics[p.name] ?? (
            p.last_tested_at && p.last_test_ok !== null && p.last_test_ok !== undefined
              ? { ok: Boolean(p.last_test_ok), text: p.last_test_message || "Tested" }
              : undefined
          );
          const isEditing = editingProvider === p.name;
          const needsBaseUrl = Boolean(p.allow_custom_base_url || p.required_fields?.includes("base_url"));
          const needsAccount = Boolean(
            p.required_fields?.includes("account_id") ||
              p.name === "cloudflare" ||
              p.name === "bedrock" ||
              p.name === "vertex_ai"
          );

          return (
            <SettingsRow
              key={p.name}
              id={idx === 0 ? "provider-keys" : undefined}
              highlighted={highlightId === "provider-keys" && idx === 0}
              label={`${p.display_name || p.name.toUpperCase()} (${p.category || "Provider"})`}
              description={
                diag
                  ? diag.text
                  : `${p.has_api_key ? "Configured (key masked)" : "Not configured"} • ${p.models.slice(0, 3).join(", ")}`
              }
              vertical={isEditing}
            >
              {isEditing ? (
                <div className="flex flex-wrap items-center gap-2">
                  {needsBaseUrl && (
                    <input
                      type="text"
                      placeholder={p.default_base_url || "https://endpoint.example.com/v1"}
                      value={baseUrlInput}
                      onChange={(e) => setBaseUrlInput(e.target.value)}
                      className="w-60 rounded-lg px-3 py-1.5 text-xs font-mono focus:outline-none"
                      style={{ backgroundColor: "var(--orion-input)", border: "1px solid var(--orion-border)" }}
                    />
                  )}
                  {needsAccount && (
                    <input
                      type="text"
                      placeholder={p.name === "bedrock" ? "AWS Region (us-east-1)" : "Account / Project ID"}
                      value={accountInput}
                      onChange={(e) => setAccountInput(e.target.value)}
                      className="w-44 rounded-lg px-3 py-1.5 text-xs font-mono focus:outline-none"
                      style={{ backgroundColor: "var(--orion-input)", border: "1px solid var(--orion-border)" }}
                    />
                  )}
                  <input
                    type="password"
                    placeholder={
                      p.auth_method === "optional_local"
                        ? "Optional API key"
                        : `Enter ${p.display_name || p.name} API key`
                    }
                    value={keyInput}
                    onChange={(e) => setKeyInput(e.target.value)}
                    className="flex-1 min-w-[200px] rounded-lg px-3 py-1.5 text-xs font-mono focus:outline-none"
                    style={{ backgroundColor: "var(--orion-input)", border: "1px solid var(--orion-border)" }}
                  />
                  <button
                    type="button"
                    onClick={() => void handleSaveKey(p)}
                    className="inline-flex items-center gap-1 rounded-lg px-3 py-1.5 text-xs font-medium cursor-pointer"
                    style={{ backgroundColor: "var(--orion-accent)", color: "var(--orion-accent-foreground)" }}
                  >
                    <Check className="h-3.5 w-3.5" />
                    <span>Save</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setEditingProvider(null);
                      setKeyInput("");
                      setBaseUrlInput("");
                      setAccountInput("");
                    }}
                    className="rounded-lg px-3 py-1.5 text-xs cursor-pointer"
                    style={{ backgroundColor: "var(--orion-surface)" }}
                  >
                    Cancel
                  </button>
                </div>
              ) : (
                <div className="flex flex-wrap items-center justify-end gap-2">
                  <span
                    className="rounded-md px-2 py-0.5 text-[11px] font-medium"
                    style={{
                      backgroundColor: p.has_api_key ? "rgba(76,175,116,0.14)" : "var(--orion-surface)",
                      color: p.has_api_key ? "#4CAF74" : "var(--orion-text-secondary)",
                    }}
                  >
                    {p.has_api_key ? "Configured" : "Unconfigured"}
                  </span>
                  {p.supports_discovery !== false && (
                    <button
                      type="button"
                      disabled={discovering === p.name}
                      onClick={() => void handleDiscover(p)}
                      className="rounded-lg px-2.5 py-1.5 text-xs cursor-pointer disabled:opacity-45 inline-flex items-center gap-1"
                      style={{ backgroundColor: "var(--orion-surface)", border: "1px solid var(--orion-border)" }}
                    >
                      <RefreshCw className={`h-3 w-3 ${discovering === p.name ? "animate-spin" : ""}`} />
                      <span>Discover</span>
                    </button>
                  )}
                  <button
                    type="button"
                    disabled={!canAdmin || testing === p.name}
                    onClick={() => void handleTest(p)}
                    className="rounded-lg px-2.5 py-1.5 text-xs cursor-pointer disabled:opacity-45"
                    style={{ backgroundColor: "var(--orion-surface)", border: "1px solid var(--orion-border)" }}
                  >
                    {testing === p.name ? "Testing..." : "Test"}
                  </button>
                  <button
                    type="button"
                    disabled={!canAdmin}
                    onClick={() => {
                      setEditingProvider(p.name);
                      setKeyInput("");
                      setBaseUrlInput(p.configured_base_url || p.default_base_url || "");
                      setAccountInput(p.configured_account_id || "");
                    }}
                    className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs cursor-pointer disabled:opacity-45"
                    style={{ backgroundColor: "var(--orion-surface)", border: "1px solid var(--orion-border)" }}
                  >
                    <KeyRound className="h-3 w-3" />
                    <span>{p.has_api_key ? "Replace" : "Configure"}</span>
                  </button>
                  {p.has_api_key && canAdmin && (
                    <button
                      type="button"
                      onClick={() => setRemovingProvider(p.name)}
                      className="rounded-lg p-1.5 cursor-pointer"
                      style={{ backgroundColor: "var(--orion-surface)", color: "#D96B6B", border: "1px solid var(--orion-border)" }}
                      title={`Remove ${p.name} credential`}
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  )}
                </div>
              )}
            </SettingsRow>
          );
        })}
      </SettingsSection>

      <SettingsConfirmDialog
        isOpen={Boolean(removingProvider)}
        title={`Remove ${removingProvider} credential?`}
        message="This permanently removes the encrypted API key from your workspace database."
        confirmLabel="Remove Credential"
        onCancel={() => setRemovingProvider(null)}
        onConfirm={handleRemove}
      />
    </div>
  );
}
