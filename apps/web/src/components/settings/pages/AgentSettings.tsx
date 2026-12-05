"use client";

import React, { useCallback, useEffect, useState } from "react";
import { AlertTriangle, Loader2, ShieldOff } from "lucide-react";
import { api } from "../../../lib/api-client";
import { getStoredActiveRepoId, pickPreferredRepoId, setStoredActiveRepoId } from "../../../lib/active-repo";
import { RepositoryAutomation } from "../../../types/contracts";
import { WorkspaceAgentPreferences } from "../../../types/settings";
import { useAuth } from "../../auth/AuthProvider";
import {
  SettingsConfirmDialog,
  SettingsRow,
  SettingsSection,
  SettingsSelect,
  SettingsSwitch,
} from "../SettingsPrimitives";

type NumericAgentField = "max_concurrent_tasks" | "max_runtime_minutes" | "ai_cost_budget_usd" | "retry_limits";

export function AgentSettings({ highlightId }: { highlightId?: string | null }) {
  const { user } = useAuth();
  const [wsVersion, setWsVersion] = useState(1);
  const [agent, setAgent] = useState<WorkspaceAgentPreferences | null>(null);
  const [numericDrafts, setNumericDrafts] = useState<Partial<Record<NumericAgentField, string>>>({});
  const [repos, setRepos] = useState<RepositoryAutomation[]>([]);
  const [selectedRepoId, setSelectedRepoId] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [confirmStop, setConfirmStop] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const selectedWs = user?.workspaces?.[0];
  const effectiveWsId = selectedWs?.workspace_id || "";
  const canEdit = Boolean(selectedWs && ["admin", "owner"].includes(selectedWs.role.toLowerCase()));

  const loadData = useCallback(async () => {
    const activeWs = effectiveWsId;
    if (!activeWs) {
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      const [wsEnv, repoList] = await Promise.all([
        api.getWorkspacePreferences(activeWs),
        api.listAutomationRepositories().catch(() => []),
      ]);
      setAgent(wsEnv.preferences.agent);
      setWsVersion(wsEnv.version);
      setRepos(repoList);
      const nextRepoId = pickPreferredRepoId(
        repoList,
        selectedRepoId,
        getStoredActiveRepoId(),
      );
      if (nextRepoId && nextRepoId !== selectedRepoId) {
        setSelectedRepoId(nextRepoId);
      }
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : "Failed to load agent preferences." });
    } finally {
      setLoading(false);
    }
  }, [effectiveWsId, selectedRepoId]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void loadData();
    }, 0);
    return () => window.clearTimeout(timer);
  }, [loadData]);

  const saveAgentPatch = async (patch: Partial<WorkspaceAgentPreferences>) => {
    const activeWs = effectiveWsId;
    if (!activeWs || !agent) return;
    setMsg(null);
    try {
      const next = { ...agent, ...patch };
      const res = await api.updateWorkspacePreferences(activeWs, { agent: next }, wsVersion);
      setAgent(res.preferences.agent);
      setWsVersion(res.version);
      setMsg({ ok: true, text: "Agent policy preferences saved & audited." });
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : "Failed to update agent settings." });
    }
  };

  const applyProfile = (profile: WorkspaceAgentPreferences["default_autonomy_level"]) => {
    if (profile === "read_only") {
      void saveAgentPatch({
        default_autonomy_level: profile,
        allow_read_only_analysis: true,
        allow_file_modification: false,
        allow_terminal_execution: false,
        require_github_approval: true,
      });
    } else if (profile === "suggest_changes") {
      void saveAgentPatch({
        default_autonomy_level: profile,
        allow_read_only_analysis: true,
        allow_file_modification: true,
        allow_terminal_execution: false,
        require_github_approval: true,
      });
    } else if (profile === "sandbox_execution") {
      void saveAgentPatch({
        default_autonomy_level: profile,
        allow_read_only_analysis: true,
        allow_file_modification: true,
        allow_terminal_execution: true,
        require_github_approval: true,
      });
    } else {
      void saveAgentPatch({
        default_autonomy_level: "approval_controlled",
        allow_read_only_analysis: true,
        allow_file_modification: true,
        allow_terminal_execution: true,
        require_github_approval: true,
      });
    }
  };

  const handleEmergencyStop = async () => {
    setConfirmStop(false);
    if (!selectedRepoId) return;
    setMsg(null);
    try {
      await api.emergencyDisableRepo(selectedRepoId);
      setMsg({ ok: true, text: "Emergency stop executed: active tasks cancelled, pending approvals revoked, automation disabled." });
      await loadData();
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : "Emergency stop failed." });
    }
  };

  if (loading || !agent) {
    return (
      <div className="py-8 flex items-center gap-2 text-sm" style={{ color: "var(--orion-text-secondary)" }}>
        <Loader2 className="h-4 w-4 animate-spin" /> Loading agent permissions...
      </div>
    );
  }

  const commitNumericField = (field: NumericAgentField, fallback: number, min: number, max: number) => {
    const raw = numericDrafts[field];
    if (raw === undefined || !agent) return;
    setNumericDrafts((prev) => {
      const next = { ...prev };
      delete next[field];
      return next;
    });
    const parsed = Number(raw);
    const bounded = Number.isFinite(parsed) ? Math.min(max, Math.max(min, parsed)) : fallback;
    if (bounded !== agent[field]) {
      void saveAgentPatch({ [field]: bounded });
    }
  };

  const toggleWorkflow = (wf: string) => {
    const current = new Set(agent.allowed_workflows || []);
    if (current.has(wf)) current.delete(wf);
    else current.add(wf);
    void saveAgentPatch({ allowed_workflows: Array.from(current) });
  };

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

      {!canEdit && (
        <div
          className="mb-4 flex items-center gap-2 rounded-lg px-3.5 py-2 text-[12.5px]"
          style={{ backgroundColor: "var(--orion-surface)", border: "1px solid var(--orion-border)", color: "var(--orion-text-secondary)" }}
        >
          <AlertTriangle className="h-4 w-4 text-[#D4A557]" />
          <span>Workspace Admin/Owner role is required to modify autonomous agent policies.</span>
        </div>
      )}

      <SettingsSection title="Autonomy & Execution Permissions" description="Server-enforced workspace boundaries; UI switches cannot bypass RBAC or GitHub write approvals.">
        <SettingsRow
          id="autonomy-profile"
          highlighted={highlightId === "autonomy-profile"}
          label="Default Autonomy Profile"
          description="Sets baseline tool and sandbox permissions for new autonomous runs."
        >
          <SettingsSelect
            ariaLabel="Autonomy profile"
            disabled={!canEdit}
            value={agent.default_autonomy_level}
            onChange={(val) => applyProfile(val as WorkspaceAgentPreferences["default_autonomy_level"])}
            options={[
              { value: "read_only", label: "Read Only" },
              { value: "suggest_changes", label: "Suggest Changes" },
              { value: "sandbox_execution", label: "Sandbox Execution" },
              { value: "approval_controlled", label: "Approval-Controlled Automation" },
            ]}
          />
        </SettingsRow>

        <SettingsRow label="Read-Only Source Analysis" description="Allow direct GitHub tree and blob inspection.">
          <SettingsSwitch
            label="Allow read-only analysis"
            disabled={!canEdit}
            checked={agent.allow_read_only_analysis}
            onChange={(checked) => saveAgentPatch({ allow_read_only_analysis: checked })}
          />
        </SettingsRow>

        <SettingsRow label="Sandbox File Modification" description="Allow writing candidate patches inside isolated sandboxes.">
          <SettingsSwitch
            label="Allow file modification"
            disabled={!canEdit}
            checked={agent.allow_file_modification}
            onChange={(checked) => saveAgentPatch({ allow_file_modification: checked })}
          />
        </SettingsRow>

        <SettingsRow label="Sandbox Terminal Execution" description="Allow running tests, linters, and build commands inside isolated containers.">
          <SettingsSwitch
            label="Allow terminal execution"
            disabled={!canEdit}
            checked={agent.allow_terminal_execution}
            onChange={(checked) => saveAgentPatch({ allow_terminal_execution: checked })}
          />
        </SettingsRow>

        <SettingsRow
          label="Require Human Approval for External Writes"
          description="GitHub pushes, branch creation, and Draft PRs require human approval."
        >
          <SettingsSwitch
            label="Require GitHub approval"
            disabled={!canEdit}
            checked={agent.require_github_approval}
            onChange={(checked) => saveAgentPatch({ require_github_approval: checked })}
          />
        </SettingsRow>

        <SettingsRow
          label="Chat Security Remediation"
          description="Allow ORION Chat to scan and fix vulnerabilities across connected repos without manual per-repo toggles."
        >
          <SettingsSwitch
            label="Allow chat security fixes"
            disabled={!canEdit}
            checked={agent.allow_chat_security_fixes ?? true}
            onChange={(checked) => saveAgentPatch({ allow_chat_security_fixes: checked })}
          />
        </SettingsRow>

        <SettingsRow
          label="Chat Draft PR Proposals"
          description="Allow ORION Chat to prepare Draft PRs requiring inline Approve & Open Draft PR confirmation."
        >
          <SettingsSwitch
            label="Allow chat draft PRs"
            disabled={!canEdit}
            checked={agent.allow_chat_draft_prs ?? true}
            onChange={(checked) => saveAgentPatch({ allow_chat_draft_prs: checked })}
          />
        </SettingsRow>

        <SettingsRow
          label="Workflow & Lockfile Fixes in Chat"
          description="Allow Chat remediation to pin .github/workflows actions and run npm audit lockfile fixes."
        >
          <SettingsSwitch
            label="Allow workflow and lockfile fixes"
            disabled={!canEdit}
            checked={agent.allow_workflow_and_lockfile_fixes ?? true}
            onChange={(checked) => saveAgentPatch({ allow_workflow_and_lockfile_fixes: checked })}
          />
        </SettingsRow>
      </SettingsSection>

      <SettingsSection title="Limits, Workflows & Automation" description="Concurrency, runtime, cost limits, and automated triggers.">
        <SettingsRow
          id="agent-budgets"
          highlighted={highlightId === "agent-budgets"}
          label="Maximum Concurrent Tasks"
          description="Upper bound on parallel agent tasks (1–10)."
        >
          <input
            type="number"
            min={1}
            max={10}
            disabled={!canEdit}
            value={numericDrafts.max_concurrent_tasks ?? String(agent.max_concurrent_tasks)}
            onChange={(e) => setNumericDrafts((prev) => ({ ...prev, max_concurrent_tasks: e.target.value }))}
            onBlur={() => commitNumericField("max_concurrent_tasks", 1, 1, 10)}
            onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }}
            className="w-24 rounded-lg px-3 py-1.5 text-[13px] font-mono text-right focus:outline-none disabled:opacity-50"
            style={{ backgroundColor: "var(--orion-input)", border: "1px solid var(--orion-border)" }}
          />
        </SettingsRow>

        <SettingsRow label="Max Runtime per Task (minutes)" description="Automatic timeout ceiling for autonomous runs.">
          <input
            type="number"
            min={5}
            max={240}
            disabled={!canEdit}
            value={numericDrafts.max_runtime_minutes ?? String(agent.max_runtime_minutes)}
            onChange={(e) => setNumericDrafts((prev) => ({ ...prev, max_runtime_minutes: e.target.value }))}
            onBlur={() => commitNumericField("max_runtime_minutes", 45, 5, 240)}
            onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }}
            className="w-24 rounded-lg px-3 py-1.5 text-[13px] font-mono text-right focus:outline-none disabled:opacity-50"
            style={{ backgroundColor: "var(--orion-input)", border: "1px solid var(--orion-border)" }}
          />
        </SettingsRow>

        <SettingsRow label="AI Cost Budget (USD)" description="Workspace target spend cap per period.">
          <input
            type="number"
            min={0}
            step={1}
            disabled={!canEdit}
            value={numericDrafts.ai_cost_budget_usd ?? String(agent.ai_cost_budget_usd)}
            onChange={(e) => setNumericDrafts((prev) => ({ ...prev, ai_cost_budget_usd: e.target.value }))}
            onBlur={() => commitNumericField("ai_cost_budget_usd", 0, 0, 10000)}
            onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }}
            className="w-24 rounded-lg px-3 py-1.5 text-[13px] font-mono text-right focus:outline-none disabled:opacity-50"
            style={{ backgroundColor: "var(--orion-input)", border: "1px solid var(--orion-border)" }}
          />
        </SettingsRow>

        <SettingsRow label="Retry Limit" description="Maximum automatic remediation retries on verification failure.">
          <input
            type="number"
            min={0}
            max={10}
            disabled={!canEdit}
            value={numericDrafts.retry_limits ?? String(agent.retry_limits)}
            onChange={(e) => setNumericDrafts((prev) => ({ ...prev, retry_limits: e.target.value }))}
            onBlur={() => commitNumericField("retry_limits", 0, 0, 10)}
            onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }}
            className="w-24 rounded-lg px-3 py-1.5 text-[13px] font-mono text-right focus:outline-none disabled:opacity-50"
            style={{ backgroundColor: "var(--orion-input)", border: "1px solid var(--orion-border)" }}
          />
        </SettingsRow>

        <SettingsRow label="Allowed Workflows" description="Select workflows permitted in this workspace.">
          <div className="flex flex-wrap justify-end gap-1.5">
            {["ISSUE_TO_PR", "CI_REPAIR", "PR_REVIEW", "SECURITY_REMEDIATION"].map((wf) => {
              const active = agent.allowed_workflows?.includes(wf);
              return (
                <button
                  key={wf}
                  type="button"
                  disabled={!canEdit}
                  onClick={() => toggleWorkflow(wf)}
                  className="rounded-md px-2.5 py-1 text-[11px] font-mono cursor-pointer disabled:opacity-50"
                  style={{
                    backgroundColor: active ? "var(--orion-accent)" : "var(--orion-surface)",
                    color: active ? "var(--orion-accent-foreground)" : "var(--orion-text-secondary)",
                    border: "1px solid var(--orion-border)",
                  }}
                >
                  {wf}
                </button>
              );
            })}
          </div>
        </SettingsRow>

        <SettingsRow label="Auto-Investigate CI Failures" description="Automatically diagnose failed GitHub Actions workflows.">
          <SettingsSwitch
            label="Auto-investigate CI failures"
            disabled={!canEdit}
            checked={agent.auto_investigate_ci}
            onChange={(checked) => saveAgentPatch({ auto_investigate_ci: checked })}
          />
        </SettingsRow>

        <SettingsRow label="Auto-Generate Candidate Patches" description="Generate candidate patches for verified bugs/findings awaiting approval.">
          <SettingsSwitch
            label="Auto-generate candidate patches"
            disabled={!canEdit}
            checked={agent.auto_generate_patches}
            onChange={(checked) => saveAgentPatch({ auto_generate_patches: checked })}
          />
        </SettingsRow>
      </SettingsSection>

      {repos.length > 0 && (
        <SettingsSection title="Emergency Stop" description="Immediately cancel active tasks, revoke approvals, and disable automation on a repository.">
          <SettingsRow label="Emergency Stop Repository" description="Halts all autonomous execution for the selected repository.">
            <div className="flex items-center gap-2">
              <SettingsSelect
                ariaLabel="Repository for emergency stop"
                value={selectedRepoId}
                onChange={(id) => {
                  setSelectedRepoId(id);
                  setStoredActiveRepoId(id);
                }}
                options={repos.map((r) => ({ value: r.id, label: r.full_name }))}
              />
              <button
                type="button"
                disabled={!canEdit || !selectedRepoId}
                onClick={() => setConfirmStop(true)}
                className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium cursor-pointer disabled:opacity-50"
                style={{ backgroundColor: "#D96B6B", color: "#FFFFFF" }}
              >
                <ShieldOff className="h-3.5 w-3.5" />
                <span>Emergency Stop</span>
              </button>
            </div>
          </SettingsRow>
        </SettingsSection>
      )}

      <SettingsConfirmDialog
        isOpen={confirmStop}
        title="Trigger Emergency Stop?"
        message="This will immediately disable automation and monitoring for the selected repository, cancel all in-flight tasks, and revoke pending approvals."
        confirmLabel="Execute Emergency Stop"
        onCancel={() => setConfirmStop(false)}
        onConfirm={handleEmergencyStop}
      />
    </div>
  );
}
