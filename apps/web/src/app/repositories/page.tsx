"use client";

import React, { Suspense, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { PageHeader } from "../../components/layout/PageHeader";
import { useSearchParams } from "next/navigation";
import {
  AlertTriangle,
  CheckCircle2,
  FolderGit2,
  GitBranch,
  Play,
  PowerOff,
  RefreshCw,
  RotateCcw,
  Save,
  ShieldCheck,
  Sliders,
  Terminal,
} from "lucide-react";
import { api } from "../../lib/api-client";
import { getStoredActiveRepoId, pickPreferredRepoId, setStoredActiveRepoId } from "../../lib/active-repo";
import { RepositoryAutomation } from "../../types/contracts";

const WORKFLOWS = [
  "CI_REPAIR",
  "ISSUE_TO_PR",
  "PR_REVIEW",
  "DEPENDENCY_UPDATE",
  "SECURITY_REMEDIATION",
];

type EditableFields = Pick<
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
>;

function toEditable(repo: RepositoryAutomation): EditableFields {
  return {
    enable_monitoring: repo.enable_monitoring,
    enable_diagnosis: repo.enable_diagnosis,
    enable_repair: repo.enable_repair,
    enable_draft_pr: repo.enable_draft_pr,
    require_approval: repo.require_approval,
    model_name: repo.model_name ?? "",
    max_runtime_minutes: repo.max_runtime_minutes,
    max_cost_usd: repo.max_cost_usd,
    max_repair_attempts: repo.max_repair_attempts,
    allowed_workflows: repo.allowed_workflows ?? [],
    allowed_branches: repo.allowed_branches ?? [],
  };
}

function Toggle({
  label,
  description,
  checked,
  onChange,
  tone = "green",
}: {
  label: string;
  description: string;
  checked: boolean;
  onChange: (next: boolean) => void;
  tone?: "green" | "blue" | "amber";
}) {
  const active =
    tone === "amber"
      ? "border-[#523B28] bg-[#332519] text-[#D4A557]"
      : tone === "blue"
      ? "border-[#264D73] bg-[#1E2E3D] text-[#58A6FF]"
      : "border-[#2F5E3A] bg-[#1E3524] text-[#4CAF74]";
  return (
    <button
      type="button"
      onClick={() => onChange(!checked)}
      className={`w-full rounded-lg border px-3 py-2 text-left transition ${
        checked ? active : "border-[#383838] bg-[#232323] text-[#949494] hover:border-[#444444]"
      }`}
    >
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-medium">{label}</span>
        <span className="text-[10px] font-mono">{checked ? "ON" : "OFF"}</span>
      </div>
      <p className="mt-0.5 text-[10px] leading-snug opacity-80">{description}</p>
    </button>
  );
}

function AutomationContent() {
  const searchParams = useSearchParams();
  const [repos, setRepos] = useState<RepositoryAutomation[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [draft, setDraft] = useState<EditableFields | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  const selected = useMemo(
    () => repos.find((r) => r.id === selectedId) || null,
    [repos, selectedId]
  );

  const loadData = async (preferredId?: string) => {
    try {
      setLoading(true);
      const list = await api.listAutomationRepositories();
      setRepos(list);
      const requested = preferredId || searchParams.get("repo");
      const nextId = pickPreferredRepoId(list, requested, selectedId, getStoredActiveRepoId());
      setSelectedId(nextId);
      const nextRepo = list.find((r) => r.id === nextId);
      setDraft(nextRepo ? toEditable(nextRepo) : null);
    } catch (err) {
      setMessage(`Failed to load repositories: ${(err as Error).message}`);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    const timer = setTimeout(() => { void loadData(); }, 0);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const selectRepo = (repo: RepositoryAutomation) => {
    setSelectedId(repo.id);
    setStoredActiveRepoId(repo.id);
    setDraft(toEditable(repo));
    setMessage(null);
  };

  const patchDraft = (patch: Partial<EditableFields>) => {
    setDraft((prev) => (prev ? { ...prev, ...patch } : prev));
  };

  const handleSave = async () => {
    if (!selected || !draft) return;
    try {
      setSaving(true);
      const updated = await api.updateRepositoryAutomation(selected.id, {
        ...draft,
        model_name: draft.model_name?.trim() || null,
      });
      setRepos((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
      setDraft(toEditable(updated));
      setMessage(`Automation policy saved for ${updated.full_name}.`);
    } catch (err) {
      setMessage(`Save failed: ${(err as Error).message}`);
    } finally {
      setSaving(false);
    }
  };

  const handleEmergencyDisable = async () => {
    if (!selected) return;
    try {
      setSaving(true);
      await api.emergencyDisableRepo(selected.id);
      setMessage(
        `Emergency disable applied to ${selected.full_name}. Active tasks were cancelled and approvals revoked.`
      );
      await loadData(selected.id);
    } catch (err) {
      setMessage(`Emergency disable failed: ${(err as Error).message}`);
    } finally {
      setSaving(false);
    }
  };

  const toggleWorkflow = (workflow: string) => {
    if (!draft) return;
    const current = new Set(draft.allowed_workflows || []);
    if (current.has(workflow)) current.delete(workflow);
    else current.add(workflow);
    patchDraft({ allowed_workflows: Array.from(current) });
  };

  return (
    <div
      className="flex h-screen flex-1 flex-col overflow-hidden"
      style={{ backgroundColor: "var(--orion-bg)", color: "var(--orion-text)" }}
    >
      <PageHeader
        title="Repository Automation"
        subtitle="Consent, budgets, repair scope & Draft PR guardrails"
        actions={
          <>
            <Link
              href="/ci-monitor"
              className="flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition hover:opacity-90"
              style={{
                backgroundColor: "var(--orion-input)",
                borderColor: "var(--orion-border)",
                color: "var(--orion-text)",
              }}
            >
              <Terminal className="h-3.5 w-3.5" />
              CI Monitor
            </Link>
            <button
              onClick={() => loadData(selectedId || undefined)}
              disabled={loading}
              className="flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition hover:opacity-90"
              style={{
                backgroundColor: "var(--orion-input)",
                borderColor: "var(--orion-border)",
                color: "var(--orion-text)",
              }}
            >
              <RotateCcw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
              Refresh
            </button>
          </>
        }
      />

      {message && (
        <div
          className="flex items-center justify-between border-b px-6 py-2 text-xs"
          style={{
            backgroundColor: "var(--orion-surface)",
            borderColor: "var(--orion-border)",
            color: "var(--orion-text)",
          }}
        >
          <span>{message}</span>
          <button
            onClick={() => setMessage(null)}
            style={{ color: "var(--orion-text-secondary)" }}
          >
            &times;
          </button>
        </div>
      )}

      <div className="flex-1 overflow-hidden">
        {loading && repos.length === 0 ? (
          <div className="flex h-full items-center justify-center text-xs text-[#949494]">
            <RefreshCw className="mr-2 h-4 w-4 animate-spin" /> Loading automation policies...
          </div>
        ) : repos.length === 0 ? (
          <div className="flex h-full flex-col items-center justify-center gap-3 p-8 text-center">
            <FolderGit2 className="h-8 w-8 text-[#666666]" />
            <div className="text-sm text-[#F5F5F5]">No repositories are enrolled yet.</div>
            <p className="max-w-md text-xs text-[#949494]">
              Install the ORION GitHub App, then sync the installation from Integrations to make
              repositories available for automation consent.
            </p>
            <Link
              href="/integrations"
              className="rounded-lg border border-[#3A3A3A] bg-[#2B2B2B] px-3 py-1.5 text-xs font-medium text-[#F5F5F5] transition hover:bg-[#383838]"
            >
              Open Integrations
            </Link>
          </div>
        ) : (
          <div className="grid h-full grid-cols-1 lg:grid-cols-[320px_1fr]">
            <aside className="overflow-y-auto border-r border-[#303030] bg-[#1B1B1B] p-3">
              <div className="mb-2 px-2 text-[10px] font-semibold uppercase tracking-wider text-[#949494]">
                Repositories ({repos.length})
              </div>
              <div className="space-y-1.5">
                {repos.map((repo) => (
                  <button
                    key={repo.id}
                    onClick={() => selectRepo(repo)}
                    className={`w-full rounded-lg border px-3 py-2 text-left transition ${
                      repo.id === selectedId
                        ? "border-[#F5F5F5] bg-[#2D2D2D]"
                        : "border-[#303030] bg-[#202020] hover:border-[#404040]"
                    }`}
                  >
                    <div className="flex items-center gap-2">
                      <FolderGit2 className="h-3.5 w-3.5 shrink-0 text-[#949494]" />
                      <span className="truncate text-xs font-medium text-[#F5F5F5]">
                        {repo.full_name}
                      </span>
                    </div>
                    <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[10px] font-mono">
                      <span
                        className={`rounded px-1.5 py-0.5 ${
                          repo.enabled
                            ? "bg-[#1E3524] text-[#4CAF74]"
                            : "bg-[#2D1B1B] text-[#D96B6B]"
                        }`}
                      >
                        {repo.enabled ? "ACTIVE" : "DISABLED"}
                      </span>
                      {repo.enable_monitoring && (
                        <span className="rounded bg-[#262626] px-1.5 py-0.5 text-[#A0A0A0]">CI</span>
                      )}
                      {repo.enable_repair && (
                        <span className="rounded bg-[#262626] px-1.5 py-0.5 text-[#A0A0A0]">REPAIR</span>
                      )}
                      {repo.enable_draft_pr && (
                        <span className="rounded bg-[#1E2E3D] px-1.5 py-0.5 text-[#58A6FF]">DRAFT PR</span>
                      )}
                    </div>
                  </button>
                ))}
              </div>
            </aside>

            <main className="overflow-y-auto p-6">
              {selected && draft ? (
                <div className="mx-auto max-w-4xl space-y-5">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <div className="flex items-center gap-2">
                        <h2 className="text-sm font-semibold text-[#F5F5F5]">{selected.full_name}</h2>
                        {selected.is_private && (
                          <span className="rounded border border-[#523B28] bg-[#332519] px-1.5 py-0.5 text-[10px] font-mono text-[#D4A557]">
                            Private
                          </span>
                        )}
                      </div>
                      <p className="mt-1 font-mono text-[10px] text-[#737373]">
                        Default branch: {selected.default_branch} · Installation:{" "}
                        {selected.installation_id.slice(0, 8)} · Last sync:{" "}
                        {selected.last_synced_at
                          ? new Date(selected.last_synced_at).toLocaleString()
                          : "never"}
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      <Link
                        href={`/ci-monitor?repo=${selected.id}`}
                        className="flex items-center gap-1.5 rounded-lg border border-[#303030] bg-[#262626] px-2.5 py-1 text-xs text-[#C7C7C7] transition hover:bg-[#2D2D2D]"
                      >
                        <Play className="h-3 w-3" /> CI runs
                      </Link>
                      <button
                        onClick={handleEmergencyDisable}
                        disabled={saving}
                        className="flex items-center gap-1.5 rounded-lg border border-[#5E2B2B] bg-[#2D1B1B] px-2.5 py-1 text-xs text-[#D96B6B] transition hover:bg-[#3E2424] disabled:opacity-50"
                      >
                        <PowerOff className="h-3 w-3" /> Emergency disable
                      </button>
                    </div>
                  </div>

                  <section className="rounded-xl border border-[#303030] bg-[#202020] p-4">
                    <div className="mb-3 flex items-center gap-2">
                      <ShieldCheck className="h-4 w-4 text-[#4CAF74]" />
                      <h3 className="text-xs font-semibold uppercase tracking-wider text-[#F5F5F5]">
                        Autonomous consent
                      </h3>
                    </div>
                    <div className="grid grid-cols-1 gap-2 md:grid-cols-2 xl:grid-cols-3">
                      <Toggle
                        label="CI monitoring"
                        description="Ingest failed workflow runs for this repository."
                        checked={draft.enable_monitoring}
                        onChange={(v) => patchDraft({ enable_monitoring: v })}
                      />
                      <Toggle
                        label="Diagnosis"
                        description="Allow failure analysis and log inspection."
                        checked={draft.enable_diagnosis}
                        onChange={(v) => patchDraft({ enable_diagnosis: v })}
                      />
                      <Toggle
                        label="Repair"
                        description="Allow scoped code changes in an isolated sandbox."
                        checked={draft.enable_repair}
                        onChange={(v) => patchDraft({ enable_repair: v })}
                      />
                      <Toggle
                        label="Draft pull requests"
                        description="Publish verified fixes as draft PRs only."
                        checked={draft.enable_draft_pr}
                        onChange={(v) => patchDraft({ enable_draft_pr: v })}
                        tone="blue"
                      />
                      <Toggle
                        label="Require human approval"
                        description="Pause delivery for an operator decision first."
                        checked={draft.require_approval}
                        onChange={(v) => patchDraft({ require_approval: v })}
                        tone="amber"
                      />
                      <div className="rounded-lg border border-[#383838] bg-[#232323] px-3 py-2">
                        <div className="text-xs font-medium text-[#F5F5F5]">Repository state</div>
                        <div className="mt-1 flex items-center gap-1.5 text-[10px] font-mono text-[#949494]">
                          {selected.enabled ? (
                            <>
                              <CheckCircle2 className="h-3 w-3 text-[#4CAF74]" /> Eligible for delivery
                            </>
                          ) : (
                            <>
                              <AlertTriangle className="h-3 w-3 text-[#D4A557]" /> Disabled — no writes
                            </>
                          )}
                        </div>
                      </div>
                    </div>
                  </section>

                  <section className="rounded-xl border border-[#303030] bg-[#202020] p-4">
                    <div className="mb-3 flex items-center gap-2">
                      <Sliders className="h-4 w-4 text-[#949494]" />
                      <h3 className="text-xs font-semibold uppercase tracking-wider text-[#F5F5F5]">
                        Budgets & runtime
                      </h3>
                    </div>
                    <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                      <label className="block">
                        <span className="mb-1 block text-xs font-medium text-[#C7C7C7]">
                          Model override
                        </span>
                        <input
                          value={draft.model_name || ""}
                          onChange={(e) => patchDraft({ model_name: e.target.value })}
                          placeholder="Provider default"
                          className="w-full rounded-lg border border-[#303030] bg-[#262626] px-3 py-2 text-xs text-[#F5F5F5] placeholder:text-[#666666] focus:border-[#404040] focus:outline-none"
                        />
                      </label>
                      <label className="block">
                        <span className="mb-1 block text-xs font-medium text-[#C7C7C7]">
                          Max runtime (minutes)
                        </span>
                        <input
                          type="number"
                          min={1}
                          max={240}
                          value={draft.max_runtime_minutes}
                          onChange={(e) =>
                            patchDraft({ max_runtime_minutes: parseInt(e.target.value) || 1 })
                          }
                          className="w-full rounded-lg border border-[#303030] bg-[#262626] px-3 py-2 text-xs font-mono text-[#F5F5F5] focus:border-[#404040] focus:outline-none"
                        />
                      </label>
                      <label className="block">
                        <span className="mb-1 block text-xs font-medium text-[#C7C7C7]">
                          Max model spend (USD)
                        </span>
                        <input
                          type="number"
                          min={0}
                          max={100}
                          step="0.5"
                          value={draft.max_cost_usd}
                          onChange={(e) =>
                            patchDraft({ max_cost_usd: parseFloat(e.target.value) || 0 })
                          }
                          className="w-full rounded-lg border border-[#303030] bg-[#262626] px-3 py-2 text-xs font-mono text-[#F5F5F5] focus:border-[#404040] focus:outline-none"
                        />
                      </label>
                      <label className="block">
                        <span className="mb-1 block text-xs font-medium text-[#C7C7C7]">
                          Max repair attempts
                        </span>
                        <input
                          type="number"
                          min={1}
                          max={10}
                          value={draft.max_repair_attempts}
                          onChange={(e) =>
                            patchDraft({ max_repair_attempts: parseInt(e.target.value) || 1 })
                          }
                          className="w-full rounded-lg border border-[#303030] bg-[#262626] px-3 py-2 text-xs font-mono text-[#F5F5F5] focus:border-[#404040] focus:outline-none"
                        />
                      </label>
                    </div>
                  </section>

                  <section className="rounded-xl border border-[#303030] bg-[#202020] p-4">
                    <div className="mb-3 flex items-center gap-2">
                      <GitBranch className="h-4 w-4 text-[#949494]" />
                      <h3 className="text-xs font-semibold uppercase tracking-wider text-[#F5F5F5]">
                        Workflow & branch scope
                      </h3>
                    </div>
                    <div className="mb-4 flex flex-wrap gap-2">
                      {WORKFLOWS.map((workflow) => {
                        const on = (draft.allowed_workflows || []).includes(workflow);
                        return (
                          <button
                            key={workflow}
                            type="button"
                            onClick={() => toggleWorkflow(workflow)}
                            className={`rounded-full border px-2.5 py-1 text-[10px] font-mono transition ${
                              on
                                ? "border-[#2F5E3A] bg-[#1E3524] text-[#4CAF74]"
                                : "border-[#383838] bg-[#232323] text-[#949494] hover:border-[#444444]"
                            }`}
                          >
                            {workflow}
                          </button>
                        );
                      })}
                    </div>
                    <label className="block">
                      <span className="mb-1 block text-xs font-medium text-[#C7C7C7]">
                        Allowed target branch patterns
                      </span>
                      <input
                        value={(draft.allowed_branches || []).join(", ")}
                        onChange={(e) =>
                          patchDraft({
                            allowed_branches: e.target.value
                              .split(",")
                              .map((s) => s.trim())
                              .filter(Boolean),
                          })
                        }
                        placeholder="orion/*"
                        className="w-full rounded-lg border border-[#303030] bg-[#262626] px-3 py-2 text-xs font-mono text-[#F5F5F5] placeholder:text-[#666666] focus:border-[#404040] focus:outline-none"
                      />
                      <span className="mt-1 block text-[10px] text-[#949494]">
                        Default and protected branches are always rejected at delivery time.
                      </span>
                    </label>
                    <div className="mt-4 flex items-center justify-end border-t border-[#2C2C2C] pt-3">
                      <button
                        onClick={handleSave}
                        disabled={saving}
                        className="flex items-center gap-1.5 rounded-lg bg-[#238636] px-3 py-1.5 text-xs font-medium text-white transition hover:bg-[#2EA043] disabled:opacity-50"
                      >
                        <Save className="h-3.5 w-3.5" />
                        {saving ? "Saving..." : "Save automation policy"}
                      </button>
                    </div>
                  </section>
                </div>
              ) : (
                <div className="flex h-full items-center justify-center text-xs text-[#949494]">
                  Select a repository to edit its automation policy.
                </div>
              )}
            </main>
          </div>
        )}
      </div>
    </div>
  );
}

export default function RepositoryAutomationPage() {
  return (
    <Suspense fallback={<div className="p-8 text-xs text-[#949494]">Loading automation...</div>}>
      <AutomationContent />
    </Suspense>
  );
}
