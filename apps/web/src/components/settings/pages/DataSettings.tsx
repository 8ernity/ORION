"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Archive, Download, Loader2, Trash2 } from "lucide-react";
import { api } from "../../../lib/api-client";
import { SessionSummary } from "../../../types/contracts";
import { DataRetentionPreferences, ExportJobSummary } from "../../../types/settings";
import { useAuth } from "../../auth/AuthProvider";
import { useSettingsTheme } from "../../theme/ThemeProvider";
import { SettingsConfirmDialog, SettingsRow, SettingsSection, SettingsSelect, SettingsSwitch } from "../SettingsPrimitives";

export function DataSettings({ highlightId }: { highlightId?: string | null }) {
  const { signOut } = useAuth();
  const { preferences, commitUserPreferences } = useSettingsTheme();
  const [exports, setExports] = useState<ExportJobSummary[]>([]);
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const [loading, setLoading] = useState(true);
  const [creatingKind, setCreatingKind] = useState<string | null>(null);
  const [confirmClearAll, setConfirmClearAll] = useState(false);
  const [confirmDeleteAccount, setConfirmDeleteAccount] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const retention: DataRetentionPreferences = preferences?.data_retention || {
    retention_days: 90,
    archive_inactive_days: 30,
    include_reasoning_in_exports: true,
  };

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [expList, sessList] = await Promise.all([
        api.listDataExports().catch(() => []),
        api.listSessions().catch(() => []),
      ]);
      setExports(expList);
      setSessions(sessList);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void loadData();
    }, 0);
    return () => window.clearTimeout(timer);
  }, [loadData]);

  const triggerExport = async (kind: "chat_history" | "settings" | "task_history") => {
    setCreatingKind(kind);
    setMsg(null);
    try {
      const job = await api.createDataExport(kind);
      const bundle = await api.downloadDataExport(job.id);
      const blob = new Blob([JSON.stringify(bundle, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `orion-${kind}-${job.id.slice(0, 8)}.json`;
      a.click();
      URL.revokeObjectURL(url);
      setMsg({ ok: true, text: `Exported sanitized ${kind.replace("_", " ")} bundle.` });
      await loadData();
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : "Export failed." });
    } finally {
      setCreatingKind(null);
    }
  };

  const toggleSelect = (id: string) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const handleArchiveSelected = async () => {
    if (selectedIds.size === 0) return;
    try {
      const res = await api.archiveConversations(Array.from(selectedIds));
      setSelectedIds(new Set());
      setMsg({ ok: true, text: `Archived ${res.archived_count} conversation(s).` });
      await loadData();
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : "Failed to archive." });
    }
  };

  const handleDeleteSelected = async () => {
    if (selectedIds.size === 0) return;
    try {
      const res = await api.deleteConversations(Array.from(selectedIds));
      setSelectedIds(new Set());
      setMsg({ ok: true, text: `Deleted ${res.deleted_count} conversation(s).` });
      await loadData();
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : "Failed to delete conversations." });
    }
  };

  if (loading) {
    return (
      <div className="py-8 flex items-center gap-2 text-sm" style={{ color: "var(--orion-text-secondary)" }}>
        <Loader2 className="h-4 w-4 animate-spin" /> Loading data controls...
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

      <SettingsSection title="Sanitized Data Exports" description="Scoped strictly to your workspaces; credentials and tokens are never included.">
        <SettingsRow
          id="data-exports"
          highlighted={highlightId === "data-exports"}
          label="Export Data Bundles"
          description="Generate and download JSON snapshots of your chats, settings, or task history."
        >
          <div className="flex flex-wrap items-center gap-2">
            {(["chat_history", "settings", "task_history"] as const).map((kind) => (
              <button
                key={kind}
                type="button"
                disabled={Boolean(creatingKind)}
                onClick={() => triggerExport(kind)}
                className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium cursor-pointer disabled:opacity-50"
                style={{ backgroundColor: "var(--orion-surface)", border: "1px solid var(--orion-border)" }}
              >
                <Download className="h-3.5 w-3.5" />
                <span>{creatingKind === kind ? "Exporting..." : kind.replace("_", " ")}</span>
              </button>
            ))}
          </div>
        </SettingsRow>

        {exports.length > 0 && (
          <SettingsRow label="Recent Export Jobs" description="Previous sanitized export checksums." vertical>
            <div className="text-xs space-y-1 font-mono" style={{ color: "var(--orion-text-secondary)" }}>
              {exports.slice(0, 4).map((e) => (
                <div key={e.id}>
                  {e.kind} • {e.size_bytes} bytes • sha256:{e.sha256.slice(0, 12)}
                </div>
              ))}
            </div>
          </SettingsRow>
        )}
      </SettingsSection>

      <SettingsSection title="Retention & Conversation Cleanup" description="Manage archived or active conversations and retention windows.">
        <SettingsRow label="Retention Period" description="Target retention horizon for workspace sessions.">
          <SettingsSelect
            ariaLabel="Retention period"
            value={String(retention.retention_days)}
            onChange={(val) =>
              commitUserPreferences({
                data_retention: { ...retention, retention_days: Number(val) },
              })
            }
            options={[
              { value: "30", label: "30 days" },
              { value: "90", label: "90 days" },
              { value: "365", label: "1 year" },
            ]}
          />
        </SettingsRow>

        <SettingsRow label="Include Reasoning in Exports" description="Include assistant reasoning blocks in exported transcripts.">
          <SettingsSwitch
            label="Include reasoning"
            checked={retention.include_reasoning_in_exports}
            onChange={(checked) =>
              commitUserPreferences({
                data_retention: { ...retention, include_reasoning_in_exports: checked },
              })
            }
          />
        </SettingsRow>

        <SettingsRow
          id="conversation-cleanup"
          highlighted={highlightId === "conversation-cleanup"}
          label={`Manage Conversations (${sessions.length})`}
          description="Select sessions to archive or permanently delete."
          vertical
        >
          <div className="space-y-2">
            {sessions.length > 0 && (
              <div className="max-h-48 overflow-y-auto rounded-lg border divide-y" style={{ borderColor: "var(--orion-border)" }}>
                {sessions.map((s) => (
                  <label
                    key={s.id}
                    className="flex items-center justify-between px-3 py-2 text-xs cursor-pointer"
                    style={{ borderColor: "var(--orion-border)" }}
                  >
                    <span className="flex items-center gap-2 truncate">
                      <input
                        type="checkbox"
                        checked={selectedIds.has(s.id)}
                        onChange={() => toggleSelect(s.id)}
                      />
                      <span className="truncate">{s.title}</span>
                    </span>
                    <span className="text-[11px] capitalize" style={{ color: "var(--orion-text-secondary)" }}>
                      {s.status}
                    </span>
                  </label>
                ))}
              </div>
            )}
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  disabled={selectedIds.size === 0}
                  onClick={handleArchiveSelected}
                  className="inline-flex items-center gap-1 rounded-lg px-3 py-1.5 text-xs font-medium cursor-pointer disabled:opacity-40"
                  style={{ backgroundColor: "var(--orion-surface)", border: "1px solid var(--orion-border)" }}
                >
                  <Archive className="h-3.5 w-3.5" />
                  <span>Archive Selected</span>
                </button>
                <button
                  type="button"
                  disabled={selectedIds.size === 0}
                  onClick={handleDeleteSelected}
                  className="inline-flex items-center gap-1 rounded-lg px-3 py-1.5 text-xs font-medium cursor-pointer disabled:opacity-40"
                  style={{ backgroundColor: "var(--orion-surface)", color: "#D96B6B", border: "1px solid var(--orion-border)" }}
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  <span>Delete Selected</span>
                </button>
              </div>
              <button
                type="button"
                disabled={sessions.length === 0}
                onClick={() => setConfirmClearAll(true)}
                className="rounded-lg px-3 py-1.5 text-xs font-medium cursor-pointer disabled:opacity-40"
                style={{ backgroundColor: "#D96B6B", color: "#FFFFFF" }}
              >
                Clear All History
              </button>
            </div>
          </div>
        </SettingsRow>
      </SettingsSection>

      <SettingsSection title="Danger Zone" description="Irreversible personal account removal.">
        <SettingsRow label="Delete Account" description="Revokes all sessions, removes personal preferences, and anonymizes your user record.">
          <button
            type="button"
            onClick={() => setConfirmDeleteAccount(true)}
            className="rounded-lg px-3.5 py-1.5 text-xs font-medium cursor-pointer"
            style={{ backgroundColor: "#D96B6B", color: "#FFFFFF" }}
          >
            Delete Account
          </button>
        </SettingsRow>
      </SettingsSection>

      <SettingsConfirmDialog
        isOpen={confirmClearAll}
        title="Clear all workspace conversations?"
        message="This permanently deletes all conversation sessions and messages in your accessible workspaces."
        confirmLabel="Clear History"
        requireText="CLEAR HISTORY"
        onCancel={() => setConfirmClearAll(false)}
        onConfirm={async () => {
          setConfirmClearAll(false);
          try {
            const res = await api.deleteConversations([], true, "CLEAR HISTORY");
            setMsg({ ok: true, text: `Cleared ${res.deleted_count} conversation(s).` });
            await loadData();
          } catch (err) {
            setMsg({ ok: false, text: err instanceof Error ? err.message : "Failed to clear history." });
          }
        }}
      />

      <SettingsConfirmDialog
        isOpen={confirmDeleteAccount}
        title="Delete your ORION account?"
        message="This revokes every active session, deletes your preferences/shortcuts/notifications, and anonymizes your account permanently."
        confirmLabel="Delete Account"
        requireText="DELETE MY ACCOUNT"
        onCancel={() => setConfirmDeleteAccount(false)}
        onConfirm={async () => {
          setConfirmDeleteAccount(false);
          try {
            await api.deleteMyAccount("DELETE MY ACCOUNT");
            await signOut();
          } catch (err) {
            setMsg({ ok: false, text: err instanceof Error ? err.message : "Account deletion failed." });
          }
        }}
      />
    </div>
  );
}
