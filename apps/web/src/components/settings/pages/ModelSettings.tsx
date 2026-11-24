"use client";

import React, { useCallback, useEffect, useState } from "react";
import { ArrowDown, ArrowUp, Check, KeyRound, Loader2, Trash2 } from "lucide-react";
import { api } from "../../../lib/api-client";
import { ProviderInfo } from "../../../types/contracts";
import { useAuth } from "../../auth/AuthProvider";
import { useSettingsTheme } from "../../theme/ThemeProvider";
import { SettingsConfirmDialog, SettingsRow, SettingsSection, SettingsSelect } from "../SettingsPrimitives";

export function ModelSettings({ highlightId }: { highlightId?: string | null }) {
  const { user } = useAuth();
  const { preferences, commitUserPreferences } = useSettingsTheme();
  const [providers, setProviders] = useState<ProviderInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [editingProvider, setEditingProvider] = useState<string | null>(null);
  const [keyInput, setKeyInput] = useState("");
  const [accountInput, setAccountInput] = useState("");
  const [testing, setTesting] = useState<string | null>(null);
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
      const list = await api.listProviders();
      setProviders(list);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadProviders();
  }, [loadProviders]);

  const handleSaveKey = async (providerName: string) => {
    if (!keyInput.trim()) return;
    setMsg(null);
    try {
      await api.configureProvider(providerName, keyInput.trim(), primaryWs, undefined, accountInput.trim() || undefined);
      setEditingProvider(null);
      setKeyInput("");
      setAccountInput("");
      setMsg({ ok: true, text: `Encrypted credential saved for ${providerName}. Keys are never returned in plaintext.` });
      await loadProviders();
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : "Failed to save key." });
    }
  };

  const handleTest = async (providerName: string, modelName?: string) => {
    setTesting(providerName);
    try {
      const res = await api.testProviderConnection(providerName, modelName, primaryWs);
      setDiagnostics((prev) => ({
        ...prev,
        [providerName]: { ok: res.success, text: res.message },
      }));
    } catch (err) {
      setDiagnostics((prev) => ({
        ...prev,
        [providerName]: { ok: false, text: err instanceof Error ? err.message : "Connection test failed." },
      }));
    } finally {
      setTesting(null);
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
    p.models.map((m) => ({ value: `${p.name}:${m}`, label: `${p.name}: ${m}` }))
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

      <SettingsSection title="Provider Credentials" description="API keys are encrypted at rest with Fernet and never returned in plaintext.">
        {providers.map((p, idx) => {
          const diag = diagnostics[p.name];
          const isEditing = editingProvider === p.name;
          return (
            <SettingsRow
              key={p.name}
              id={idx === 0 ? "provider-keys" : undefined}
              highlighted={highlightId === "provider-keys" && idx === 0}
              label={p.name.toUpperCase()}
              description={
                diag
                  ? diag.text
                  : `${p.has_api_key ? "Configured (key masked)" : "Not configured"} • Models: ${p.models.slice(0, 2).join(", ")}`
              }
              vertical={isEditing}
            >
              {isEditing ? (
                <div className="flex flex-wrap items-center gap-2">
                  {p.name === "cloudflare" && (
                    <input
                      type="text"
                      placeholder="Account ID"
                      value={accountInput}
                      onChange={(e) => setAccountInput(e.target.value)}
                      className="w-40 rounded-lg px-3 py-1.5 text-xs font-mono focus:outline-none"
                      style={{ backgroundColor: "var(--orion-input)", border: "1px solid var(--orion-border)" }}
                    />
                  )}
                  <input
                    type="password"
                    placeholder={`Enter new ${p.name} API key`}
                    value={keyInput}
                    onChange={(e) => setKeyInput(e.target.value)}
                    className="flex-1 min-w-[200px] rounded-lg px-3 py-1.5 text-xs font-mono focus:outline-none"
                    style={{ backgroundColor: "var(--orion-input)", border: "1px solid var(--orion-border)" }}
                  />
                  <button
                    type="button"
                    onClick={() => handleSaveKey(p.name)}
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
                  <button
                    type="button"
                    disabled={!canAdmin || testing === p.name}
                    onClick={() => handleTest(p.name, p.models[0])}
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
