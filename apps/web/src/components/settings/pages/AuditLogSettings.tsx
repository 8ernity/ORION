"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Download, Loader2 } from "lucide-react";
import { api } from "../../../lib/api-client";
import { RepositorySummary } from "../../../types/contracts";
import { AuditEventRecord } from "../../../types/settings";
import { SettingsRow, SettingsSection, SettingsSelect } from "../SettingsPrimitives";

export function AuditLogSettings({ highlightId }: { highlightId?: string | null }) {
  const [events, setEvents] = useState<AuditEventRecord[]>([]);
  const [repos, setRepos] = useState<RepositorySummary[]>([]);
  const [repoFilter, setRepoFilter] = useState("");
  const [actionFilter, setActionFilter] = useState("");
  const [decisionFilter, setDecisionFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const loadLogs = useCallback(async () => {
    setLoading(true);
    try {
      const [evts, repoList] = await Promise.all([
        api.listAuditEvents({
          repo_id: repoFilter || undefined,
          action: actionFilter || undefined,
          decision: decisionFilter || undefined,
          limit: 50,
        }),
        api.listRepos().catch(() => []),
      ]);
      setEvents(evts);
      setRepos(repoList);
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : "Failed to load audit events." });
    } finally {
      setLoading(false);
    }
  }, [repoFilter, actionFilter, decisionFilter]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void loadLogs();
    }, 0);
    return () => window.clearTimeout(timer);
  }, [loadLogs]);

  const handleExport = async () => {
    setMsg(null);
    try {
      const data = await api.exportAuditEvents(repoFilter || undefined, actionFilter || undefined);
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `orion-audit-logs-${new Date().toISOString().slice(0, 10)}.json`;
      a.click();
      URL.revokeObjectURL(url);
      setMsg({ ok: true, text: "Exported audit trail JSON." });
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : "Failed to export audit logs." });
    }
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
      <SettingsSection
        title="Audit Trail (Append-Only)"
        description="Sanitized security, approval, credential, policy, and agent action records scoped to your workspaces."
      >
        <SettingsRow
          id="audit-trail"
          highlighted={highlightId === "audit-trail"}
          label="Filters & Export"
          description="Filter events by repository, action prefix, or decision."
          vertical
        >
          <div className="flex flex-wrap items-center gap-2">
            <SettingsSelect
              ariaLabel="Repository filter"
              value={repoFilter}
              onChange={setRepoFilter}
              options={[
                { value: "", label: "All repositories" },
                ...repos.map((r) => ({ value: r.id, label: r.full_name })),
              ]}
            />
            <input
              type="text"
              placeholder="Action filter (e.g. policy, auth, provider)"
              value={actionFilter}
              onChange={(e) => setActionFilter(e.target.value)}
              className="w-56 rounded-lg px-3 py-1.5 text-xs focus:outline-none"
              style={{ backgroundColor: "var(--orion-input)", border: "1px solid var(--orion-border)" }}
            />
            <SettingsSelect
              ariaLabel="Decision filter"
              value={decisionFilter}
              onChange={setDecisionFilter}
              options={[
                { value: "", label: "All decisions" },
                { value: "allowed", label: "Allowed" },
                { value: "denied", label: "Denied" },
                { value: "requires_approval", label: "Requires Approval" },
              ]}
            />
            <button
              type="button"
              onClick={handleExport}
              className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium cursor-pointer ml-auto"
              style={{ backgroundColor: "var(--orion-surface)", border: "1px solid var(--orion-border)" }}
            >
              <Download className="h-3.5 w-3.5" />
              <span>Export JSON</span>
            </button>
          </div>
        </SettingsRow>
      </SettingsSection>

      {loading ? (
        <div className="py-6 flex items-center gap-2 text-sm" style={{ color: "var(--orion-text-secondary)" }}>
          <Loader2 className="h-4 w-4 animate-spin" /> Loading audit records...
        </div>
      ) : events.length === 0 ? (
        <div className="py-4 text-[13px]" style={{ color: "var(--orion-text-secondary)" }}>
          No audit events match the selected filters.
        </div>
      ) : (
        <div className="divide-y rounded-lg border overflow-hidden" style={{ borderColor: "var(--orion-border)" }}>
          {events.map((ev) => (
            <div key={ev.id} className="px-3.5 py-2.5 text-xs space-y-1" style={{ borderColor: "var(--orion-border)" }}>
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono font-medium" style={{ color: "var(--orion-text)" }}>
                  {ev.action}
                </span>
                <span
                  className="rounded px-2 py-0.5 text-[11px] font-medium"
                  style={{
                    backgroundColor: ev.decision === "denied" ? "rgba(217,107,107,0.14)" : "var(--orion-surface)",
                    color: ev.decision === "denied" ? "#D96B6B" : "#4CAF74",
                  }}
                >
                  {ev.decision}
                </span>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]" style={{ color: "var(--orion-text-secondary)" }}>
                <span>Actor: {ev.actor_type} ({ev.actor_id.slice(0, 12)})</span>
                <span>{new Date(ev.occurred_at).toLocaleString()}</span>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
