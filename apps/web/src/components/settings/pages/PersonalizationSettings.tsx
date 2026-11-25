"use client";

import React, { useEffect, useState } from "react";
import { Check, Loader2, ShieldAlert } from "lucide-react";
import { api } from "../../../lib/api-client";
import { ProviderInfo } from "../../../types/contracts";
import { PersonalizationPreferences } from "../../../types/settings";
import { useAuth } from "../../auth/AuthProvider";
import { useSettingsTheme } from "../../theme/ThemeProvider";
import { SettingsRow, SettingsSection, SettingsSelect, SettingsSwitch } from "../SettingsPrimitives";

export function PersonalizationSettings({ highlightId }: { highlightId?: string | null }) {
  const { user } = useAuth();
  const { preferences, commitUserPreferences } = useSettingsTheme();
  const [providers, setProviders] = useState<ProviderInfo[]>([]);
  const [customInstDraft, setCustomInstDraft] = useState<string | null>(null);
  const [frameworkConvDraft, setFrameworkConvDraft] = useState<string | null>(null);
  const [languagesDraft, setLanguagesDraft] = useState<string | null>(null);
  const [sharedInst, setSharedInst] = useState("");
  const [wsVersion, setWsVersion] = useState(1);
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const primaryWs = user?.workspaces?.[0];
  const canEditWorkspace = Boolean(primaryWs && ["admin", "owner"].includes(primaryWs.role.toLowerCase()));

  const pers: PersonalizationPreferences = preferences?.personalization || {
    custom_instructions: "",
    coding_languages: ["Python", "TypeScript"],
    framework_conventions: "",
    coding_style: "clean_modular",
    test_before_change: true,
    response_verbosity: "balanced",
    reasoning_effort: "medium",
    default_model: "",
    model_fallback_order: ["openrouter", "cloudflare", "gemini", "groq"],
  };

  const customInst = customInstDraft ?? (pers.custom_instructions || "");
  const frameworkConv = frameworkConvDraft ?? (pers.framework_conventions || "");
  const languagesText = languagesDraft ?? (pers.coding_languages || []).join(", ");

  useEffect(() => {
    void api.listProviders().then(setProviders).catch(() => setProviders([]));
    if (primaryWs) {
      void api
        .getWorkspacePreferences(primaryWs.workspace_id)
        .then((env) => {
          setWsVersion(env.version);
          setSharedInst(env.preferences?.personalization?.shared_instructions || "");
        })
        .catch(() => {});
    }
  }, [primaryWs]);

  const savePersonal = async (patch: Partial<PersonalizationPreferences>) => {
    setMsg(null);
    setSaving(true);
    try {
      await commitUserPreferences({ personalization: { ...pers, ...patch } });
      if ("custom_instructions" in patch) setCustomInstDraft(null);
      if ("framework_conventions" in patch) setFrameworkConvDraft(null);
      if ("coding_languages" in patch) setLanguagesDraft(null);
      setMsg({ ok: true, text: "Personalization preferences saved." });
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : "Failed to save personalization." });
    } finally {
      setSaving(false);
    }
  };

  const saveWorkspaceInstructions = async () => {
    if (!primaryWs) return;
    setMsg(null);
    setSaving(true);
    try {
      const res = await api.updateWorkspacePreferences(
        primaryWs.workspace_id,
        { personalization: { shared_instructions: sharedInst } },
        wsVersion
      );
      setWsVersion(res.version);
      setMsg({ ok: true, text: "Workspace-level instructions saved." });
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : "Failed to save workspace instructions." });
    } finally {
      setSaving(false);
    }
  };

  const allModels = providers.flatMap((p) => p.models.map((m) => ({ value: `${p.name}:${m}`, label: `${p.name}: ${m}` })));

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

      <div
        className="mb-4 flex items-start gap-2.5 rounded-lg px-3.5 py-2.5 text-[12.5px]"
        style={{ backgroundColor: "var(--orion-surface)", border: "1px solid var(--orion-border)" }}
      >
        <ShieldAlert className="h-4 w-4 shrink-0 mt-0.5" style={{ color: "var(--orion-accent)" }} />
        <span style={{ color: "var(--orion-text-secondary)" }}>
          Custom instructions are applied strictly as non-authoritative coding/formatting preferences. They never override system security boundaries, RBAC, tool permissions, or GitHub write approvals.
        </span>
      </div>

      <SettingsSection title="Personal Instructions" description="Applied to your own interactive sessions.">
        <SettingsRow
          id="custom-instructions"
          highlighted={highlightId === "custom-instructions"}
          label="Custom Agent Instructions"
          description="Describe coding conventions, review priorities, or formatting guidelines (max 4,000 chars)."
          vertical
        >
          <div className="space-y-2">
            <textarea
              rows={4}
              value={customInst}
              onChange={(e) => setCustomInstDraft(e.target.value)}
              placeholder="e.g., Prefer concise explanations, explicit TypeScript types, and small helper functions..."
              className="w-full rounded-lg p-3 text-[13px] focus:outline-none"
              style={{
                backgroundColor: "var(--orion-input)",
                color: "var(--orion-text)",
                border: "1px solid var(--orion-border)",
              }}
            />
            <div className="flex justify-end">
              <button
                type="button"
                disabled={saving}
                onClick={() => savePersonal({ custom_instructions: customInst })}
                className="inline-flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 text-xs font-medium cursor-pointer"
                style={{ backgroundColor: "var(--orion-accent)", color: "var(--orion-accent-foreground)" }}
              >
                {saving ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Check className="h-3.5 w-3.5" />}
                <span>Save Instructions</span>
              </button>
            </div>
          </div>
        </SettingsRow>

        <SettingsRow label="Preferred Coding Languages" description="Comma-separated primary languages.">
          <div className="flex items-center gap-2">
            <input
              type="text"
              value={languagesText}
              onChange={(e) => setLanguagesDraft(e.target.value)}
              className="w-56 rounded-lg px-3 py-1.5 text-[13px] focus:outline-none"
              style={{
                backgroundColor: "var(--orion-input)",
                color: "var(--orion-text)",
                border: "1px solid var(--orion-border)",
              }}
            />
            <button
              type="button"
              onClick={() =>
                savePersonal({
                  coding_languages: languagesText
                    .split(",")
                    .map((s) => s.trim())
                    .filter(Boolean),
                })
              }
              className="rounded-lg px-3 py-1.5 text-xs font-medium cursor-pointer"
              style={{ backgroundColor: "var(--orion-surface)", border: "1px solid var(--orion-border)" }}
            >
              Apply
            </button>
          </div>
        </SettingsRow>

        <SettingsRow label="Framework Conventions" description="Preferred patterns (e.g. FastAPI, App Router, Pytest).">
          <div className="flex items-center gap-2">
            <input
              type="text"
              value={frameworkConv}
              onChange={(e) => setFrameworkConvDraft(e.target.value)}
              placeholder="FastAPI async + Pytest fixtures"
              className="w-56 rounded-lg px-3 py-1.5 text-[13px] focus:outline-none"
              style={{
                backgroundColor: "var(--orion-input)",
                color: "var(--orion-text)",
                border: "1px solid var(--orion-border)",
              }}
            />
            <button
              type="button"
              onClick={() => savePersonal({ framework_conventions: frameworkConv })}
              className="rounded-lg px-3 py-1.5 text-xs font-medium cursor-pointer"
              style={{ backgroundColor: "var(--orion-surface)", border: "1px solid var(--orion-border)" }}
            >
              Apply
            </button>
          </div>
        </SettingsRow>
      </SettingsSection>

      <SettingsSection title="Style, Reasoning & Default Model" description="Control response verbosity and model selection.">
        <SettingsRow
          id="model-personalization"
          highlighted={highlightId === "model-personalization"}
          label="Coding Style"
          description="Preferred patch structure and commenting style."
        >
          <SettingsSelect
            ariaLabel="Coding style"
            value={pers.coding_style}
            onChange={(val) => savePersonal({ coding_style: val as PersonalizationPreferences["coding_style"] })}
            options={[
              { value: "clean_modular", label: "Clean & Modular" },
              { value: "concise", label: "Minimal / Concise" },
              { value: "thorough_documented", label: "Thoroughly Documented" },
            ]}
          />
        </SettingsRow>

        <SettingsRow label="Test Before Change" description="Prefer reproducing or running baseline checks before edits.">
          <SettingsSwitch
            label="Test before change"
            checked={pers.test_before_change}
            onChange={(checked) => savePersonal({ test_before_change: checked })}
          />
        </SettingsRow>

        <SettingsRow label="Response Verbosity" description="Default level of explanation detail.">
          <SettingsSelect
            ariaLabel="Response verbosity"
            value={pers.response_verbosity}
            onChange={(val) =>
              savePersonal({ response_verbosity: val as PersonalizationPreferences["response_verbosity"] })
            }
            options={[
              { value: "concise", label: "Concise" },
              { value: "balanced", label: "Balanced" },
              { value: "detailed", label: "Detailed" },
            ]}
          />
        </SettingsRow>

        <SettingsRow label="Reasoning Effort" description="Preferred reasoning depth for supported models.">
          <SettingsSelect
            ariaLabel="Reasoning effort"
            value={pers.reasoning_effort}
            onChange={(val) =>
              savePersonal({ reasoning_effort: val as PersonalizationPreferences["reasoning_effort"] })
            }
            options={[
              { value: "low", label: "Low (Fast)" },
              { value: "medium", label: "Medium" },
              { value: "high", label: "High (Deep)" },
            ]}
          />
        </SettingsRow>

        <SettingsRow label="Default Model" description="Preferred model selected automatically for new sessions.">
          <SettingsSelect
            ariaLabel="Default model"
            value={pers.default_model}
            onChange={(val) => savePersonal({ default_model: val })}
            options={[{ value: "", label: "Automatic (Best configured)" }, ...allModels]}
          />
        </SettingsRow>
      </SettingsSection>

      {primaryWs && (
        <SettingsSection
          title={`Workspace Instructions (${primaryWs.workspace_name})`}
          description={canEditWorkspace ? "Shared across workspace members." : "Read-only (Workspace Admin required to edit)."}
        >
          <SettingsRow
            label="Shared Workspace Guidelines"
            description="Team-wide conventions included alongside personal preferences."
            vertical
          >
            <div className="space-y-2">
              <textarea
                rows={3}
                disabled={!canEditWorkspace}
                value={sharedInst}
                onChange={(e) => setSharedInst(e.target.value)}
                placeholder="Shared team repository conventions..."
                className="w-full rounded-lg p-3 text-[13px] focus:outline-none disabled:opacity-60"
                style={{
                  backgroundColor: "var(--orion-input)",
                  color: "var(--orion-text)",
                  border: "1px solid var(--orion-border)",
                }}
              />
              {canEditWorkspace && (
                <div className="flex justify-end">
                  <button
                    type="button"
                    disabled={saving}
                    onClick={saveWorkspaceInstructions}
                    className="rounded-lg px-3.5 py-1.5 text-xs font-medium cursor-pointer"
                    style={{ backgroundColor: "var(--orion-surface)", border: "1px solid var(--orion-border)" }}
                  >
                    Save Workspace Instructions
                  </button>
                </div>
              )}
            </div>
          </SettingsRow>
        </SettingsSection>
      )}
    </div>
  );
}
