"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Loader2, LogOut, ShieldAlert, Trash2 } from "lucide-react";
import { api } from "../../../lib/api-client";
import { AuthSessionItem } from "../../../types/settings";
import { useAuth } from "../../auth/AuthProvider";
import { SettingsConfirmDialog, SettingsRow, SettingsSection } from "../SettingsPrimitives";

export function AccountSettings({ highlightId }: { highlightId?: string | null }) {
  const { signOut } = useAuth();
  const [sessions, setSessions] = useState<AuthSessionItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ ok: boolean; text: string } | null>(null);
  const [confirmAll, setConfirmAll] = useState(false);

  const loadSessions = useCallback(async () => {
    setLoading(true);
    try {
      const list = await api.listMySessions();
      setSessions(list);
    } catch (err) {
      setNotice({ ok: false, text: err instanceof Error ? err.message : "Failed to load sessions." });
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void loadSessions();
    }, 0);
    return () => window.clearTimeout(timer);
  }, [loadSessions]);

  const handleRevokeOne = async (id: string) => {
    setBusy(id);
    setNotice(null);
    try {
      await api.revokeMySession(id);
      setNotice({ ok: true, text: `Session ${id.slice(0, 8)} revoked immediately.` });
      await loadSessions();
    } catch (err) {
      setNotice({ ok: false, text: err instanceof Error ? err.message : "Failed to revoke session." });
    } finally {
      setBusy(null);
    }
  };

  const handleRevokeOthers = async () => {
    setBusy("others");
    setNotice(null);
    try {
      const res = await api.revokeOtherSessions();
      setNotice({ ok: true, text: `${res.revoked_count} other ORION session(s) revoked. ${res.notice}` });
      await loadSessions();
    } catch (err) {
      setNotice({ ok: false, text: err instanceof Error ? err.message : "Failed to revoke other sessions." });
    } finally {
      setBusy(null);
    }
  };

  const handleRevokeAll = async () => {
    setConfirmAll(false);
    setBusy("all");
    try {
      await api.revokeAllSessions();
      await signOut();
    } catch (err) {
      setNotice({ ok: false, text: err instanceof Error ? err.message : "Failed to revoke all sessions." });
      setBusy(null);
    }
  };

  const activeSessions = sessions.filter((s) => !s.revoked_at);

  return (
    <div>
      {notice && (
        <div
          className="mb-4 rounded-lg px-3.5 py-2 text-[13px]"
          style={{
            backgroundColor: notice.ok ? "rgba(76, 175, 116, 0.12)" : "rgba(217, 107, 107, 0.14)",
            color: notice.ok ? "#4CAF74" : "#D96B6B",
            border: `1px solid ${notice.ok ? "rgba(76, 175, 116, 0.35)" : "rgba(217, 107, 107, 0.35)"}`,
          }}
        >
          {notice.text}
        </div>
      )}

      <SettingsSection
        title="Security Notice"
        description="ORION server sessions are enforced via revocable database records."
      >
        <SettingsRow
          label="ORION vs Identity Provider Sessions"
          description="Revoking ORION sessions immediately blocks API/token reuse against this backend. External Supabase or GitHub OAuth sessions remain separate until signed out at the provider."
        >
          <span
            className="inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs"
            style={{ backgroundColor: "var(--orion-surface)", color: "#4CAF74" }}
          >
            <ShieldAlert className="h-3.5 w-3.5" /> Server-Backed
          </span>
        </SettingsRow>
      </SettingsSection>

      <SettingsSection
        title={`Active ORION Sessions (${activeSessions.length})`}
        description="Devices currently holding valid ORION server session tokens."
      >
        {loading ? (
          <div className="py-6 flex items-center gap-2 text-sm" style={{ color: "var(--orion-text-secondary)" }}>
            <Loader2 className="h-4 w-4 animate-spin" /> Loading active sessions...
          </div>
        ) : activeSessions.length === 0 ? (
          <div className="py-4 text-[13px]" style={{ color: "var(--orion-text-secondary)" }}>
            No revocable server sessions found for this token type.
          </div>
        ) : (
          activeSessions.map((sess) => (
            <SettingsRow
              key={sess.id}
              id={sess.is_current ? "active-sessions" : undefined}
              highlighted={highlightId === "active-sessions" && sess.is_current}
              label={`${sess.method.toUpperCase()} Session ${sess.is_current ? "(Current)" : ""}`}
              description={`${sess.user_agent || "Unknown client"} • IP: ${sess.ip_address || "unknown"} • Last active: ${new Date(sess.last_seen_at).toLocaleString()}`}
            >
              {sess.is_current ? (
                <span
                  className="rounded-md px-2.5 py-1 text-xs font-medium"
                  style={{ backgroundColor: "rgba(16,163,127,0.16)", color: "#10A37F" }}
                >
                  This session
                </span>
              ) : (
                <button
                  type="button"
                  disabled={busy === sess.id}
                  onClick={() => handleRevokeOne(sess.id)}
                  className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium cursor-pointer disabled:opacity-50"
                  style={{
                    backgroundColor: "var(--orion-surface)",
                    color: "#D96B6B",
                    border: "1px solid var(--orion-border)",
                  }}
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  <span>Revoke</span>
                </button>
              )}
            </SettingsRow>
          ))
        )}
      </SettingsSection>

      <SettingsSection title="Bulk Session Controls" description="End access across other or all ORION clients.">
        <SettingsRow
          label="Sign Out Other ORION Sessions"
          description="Keep this session active and revoke all other active ORION sessions."
        >
          <button
            type="button"
            disabled={busy === "others"}
            onClick={handleRevokeOthers}
            className="rounded-lg px-3.5 py-1.5 text-[13px] font-medium cursor-pointer disabled:opacity-50"
            style={{
              backgroundColor: "var(--orion-surface)",
              color: "var(--orion-text)",
              border: "1px solid var(--orion-border)",
            }}
          >
            Sign Out Others
          </button>
        </SettingsRow>

        <SettingsRow
          id="revoke-all-sessions"
          highlighted={highlightId === "revoke-all-sessions"}
          label="Sign Out Everywhere (ORION Server)"
          description="Immediately revokes every active ORION session including this one and logs out locally."
        >
          <button
            type="button"
            disabled={busy === "all"}
            onClick={() => setConfirmAll(true)}
            className="inline-flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 text-[13px] font-medium cursor-pointer"
            style={{ backgroundColor: "#D96B6B", color: "#FFFFFF" }}
          >
            <LogOut className="h-3.5 w-3.5" />
            <span>Revoke All Sessions</span>
          </button>
        </SettingsRow>
      </SettingsSection>

      <SettingsConfirmDialog
        isOpen={confirmAll}
        title="Sign out of all ORION sessions?"
        message="This will immediately revoke every ORION server session across web and desktop and sign you out here. External Supabase/GitHub sessions are not terminated automatically."
        confirmLabel="Revoke All"
        onCancel={() => setConfirmAll(false)}
        onConfirm={handleRevokeAll}
      />
    </div>
  );
}
