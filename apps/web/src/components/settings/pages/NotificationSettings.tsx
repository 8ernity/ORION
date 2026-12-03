"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Bell, CheckCheck, Loader2 } from "lucide-react";
import { api } from "../../../lib/api-client";
import { RepositorySummary } from "../../../types/contracts";
import {
  NotificationPreferencesData,
  NotificationRecordItem,
} from "../../../types/settings";
import { SettingsRow, SettingsSection, SettingsSelect, SettingsSwitch } from "../SettingsPrimitives";

const EVENT_LABELS: { key: keyof NotificationPreferencesData["events"]; label: string; desc: string }[] = [
  { key: "agent_task_completed", label: "Agent task completed", desc: "Notify when an autonomous task finishes." },
  { key: "agent_failed", label: "Agent failed", desc: "Notify when a run or session fails." },
  { key: "human_approval_required", label: "Human approval required", desc: "Notify when R2-R4 actions await review." },
  { key: "ci_pipeline_failure", label: "CI/CD pipeline failure", desc: "Notify on GitHub Actions workflow failures." },
  { key: "critical_vulnerability", label: "New critical vulnerability", desc: "Notify when a critical security finding is raised." },
  { key: "security_scan_completed", label: "Security scan completed", desc: "Notify when scheduled or push scans conclude." },
  { key: "repo_connection_lost", label: "Repository connection lost", desc: "Notify if a GitHub App installation becomes inactive." },
  { key: "monitoring_failure", label: "Scheduled monitoring failure", desc: "Notify if continuous monitoring jobs fail." },
  { key: "draft_pr_created", label: "Draft PR created", desc: "Notify when ORION opens a candidate Draft PR." },
];

export function NotificationSettings({ highlightId }: { highlightId?: string | null }) {
  const [prefs, setPrefs] = useState<NotificationPreferencesData | null>(null);
  const [version, setVersion] = useState(1);
  const [items, setItems] = useState<NotificationRecordItem[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [repos, setRepos] = useState<RepositorySummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [prefEnv, notifRes, repoList] = await Promise.all([
        api.getNotificationPreferences(),
        api.listNotifications(),
        api.listRepos().catch(() => []),
      ]);
      setPrefs(prefEnv.preferences);
      setVersion(prefEnv.version);
      setItems(notifRes.items);
      setUnreadCount(notifRes.unread_count);
      setRepos(repoList);
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : "Failed to load notifications." });
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void loadAll();
    }, 0);
    return () => window.clearTimeout(timer);
  }, [loadAll]);

  const savePatch = async (patch: Record<string, unknown>) => {
    setMsg(null);
    try {
      const res = await api.updateNotificationPreferences(patch, version);
      setPrefs(res.preferences);
      setVersion(res.version);
      setMsg({ ok: true, text: "Notification preferences saved." });
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : "Failed to save notification setting." });
    }
  };

  const enableDesktopNotifications = async (checked: boolean) => {
    if (checked && typeof window !== "undefined" && "Notification" in window) {
      const perm = await Notification.requestPermission();
      if (perm !== "granted") {
        setMsg({ ok: false, text: `System notification permission is '${perm}'.` });
        return;
      }
    }
    await savePatch({ channels: { desktop_native: checked } });
  };

  if (loading || !prefs) {
    return (
      <div className="py-8 flex items-center gap-2 text-sm" style={{ color: "var(--orion-text-secondary)" }}>
        <Loader2 className="h-4 w-4 animate-spin" /> Loading notifications...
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

      <SettingsSection
        title={`In-App Notification Center (${unreadCount} unread)`}
        description="Real notifications materialized from backend approvals, security scans, and task runs."
      >
        <SettingsRow
          id="notification-center"
          highlighted={highlightId === "notification-center"}
          label="Recent Backend Events"
          description="Click an unread item to mark it read."
          vertical
        >
          <div className="space-y-2">
            <div className="flex justify-end">
              <button
                type="button"
                disabled={unreadCount === 0}
                onClick={async () => {
                  setMsg(null);
                  try {
                    await api.markAllNotificationsRead();
                    await loadAll();
                  } catch (err) {
                    setMsg({ ok: false, text: err instanceof Error ? err.message : "Failed to mark notifications read." });
                  }
                }}
                className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1 text-xs font-medium cursor-pointer disabled:opacity-40"
                style={{
                  backgroundColor: "var(--orion-surface)",
                  border: "1px solid var(--orion-border)",
                }}
              >
                <CheckCheck className="h-3.5 w-3.5" />
                <span>Mark all read</span>
              </button>
            </div>
            {items.length === 0 ? (
              <div className="text-[13px] py-2" style={{ color: "var(--orion-text-secondary)" }}>
                No backend notification events recorded yet.
              </div>
            ) : (
              <div className="max-h-60 overflow-y-auto divide-y rounded-lg border" style={{ borderColor: "var(--orion-border)" }}>
                {items.slice(0, 12).map((n) => (
                  <button
                    key={n.id}
                    type="button"
                    onClick={async () => {
                      if (!n.is_read) {
                        setMsg(null);
                        try {
                          await api.markNotificationRead(n.id);
                          await loadAll();
                        } catch (err) {
                          setMsg({ ok: false, text: err instanceof Error ? err.message : "Failed to mark notification read." });
                        }
                      }
                    }}
                    className="w-full text-left px-3 py-2.5 flex items-start justify-between gap-3 transition cursor-pointer"
                    style={{
                      backgroundColor: n.is_read ? "transparent" : "var(--orion-surface)",
                      borderColor: "var(--orion-border)",
                    }}
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-2 text-[13px] font-medium">
                        <Bell className="h-3.5 w-3.5 shrink-0" style={{ color: n.is_read ? "var(--orion-text-secondary)" : "var(--orion-accent)" }} />
                        <span>{n.title}</span>
                      </div>
                      <p className="text-[12px] mt-0.5 truncate" style={{ color: "var(--orion-text-secondary)" }}>
                        {n.message}
                      </p>
                    </div>
                    <span className="text-[11px] shrink-0" style={{ color: "var(--orion-text-secondary)" }}>
                      {n.is_read ? "Read" : "Unread"}
                    </span>
                  </button>
                ))}
              </div>
            )}
          </div>
        </SettingsRow>
      </SettingsSection>

      <SettingsSection title="Delivery Channels & Schedule" description="Where and when ORION surfaces alerts.">
        <SettingsRow
          id="notification-events"
          highlighted={highlightId === "notification-events"}
          label="In-App Notification Center"
          description="Show real-time alerts inside ORION Web and Desktop."
        >
          <SettingsSwitch
            label="In-app notifications"
            checked={prefs.channels.in_app}
            onChange={(checked) => savePatch({ channels: { in_app: checked } })}
          />
        </SettingsRow>

        <SettingsRow
          label="Desktop / Browser Notifications"
          description="Use native OS notifications when browser or desktop permission is granted."
        >
          <SettingsSwitch
            label="Desktop notifications"
            checked={prefs.channels.desktop_native}
            onChange={enableDesktopNotifications}
          />
        </SettingsRow>

        <SettingsRow
          label="Email Notifications"
          description="Email delivery is unavailable because no SMTP/email provider is configured on this server."
        >
          <SettingsSwitch label="Email notifications" checked={false} disabled onChange={() => {}} />
        </SettingsRow>

        <SettingsRow label="Minimum Severity" description="Filter lower-severity operational notifications.">
          <SettingsSelect
            ariaLabel="Minimum severity"
            value={prefs.min_severity}
            onChange={(val) => savePatch({ min_severity: val })}
            options={[
              { value: "info", label: "Info & Above" },
              { value: "warning", label: "Warning & Above" },
              { value: "high", label: "High & Critical" },
              { value: "critical", label: "Critical Only" },
            ]}
          />
        </SettingsRow>

        <SettingsRow label="Delivery Frequency" description="Immediate delivery or batched summaries.">
          <SettingsSelect
            ariaLabel="Delivery frequency"
            value={prefs.frequency}
            onChange={(val) => savePatch({ frequency: val })}
            options={[
              { value: "realtime", label: "Real-time" },
              { value: "digest", label: "Digest Summary" },
            ]}
          />
        </SettingsRow>

        <SettingsRow label="Quiet Hours" description="Suppress non-critical desktop alerts during quiet hours.">
          <div className="flex items-center gap-2">
            <input
              type="time"
              value={prefs.quiet_hours.start}
              onChange={(e) => savePatch({ quiet_hours: { ...prefs.quiet_hours, start: e.target.value } })}
              className="rounded-lg px-2 py-1 text-xs"
              style={{ backgroundColor: "var(--orion-input)", border: "1px solid var(--orion-border)" }}
            />
            <span className="text-xs">to</span>
            <input
              type="time"
              value={prefs.quiet_hours.end}
              onChange={(e) => savePatch({ quiet_hours: { ...prefs.quiet_hours, end: e.target.value } })}
              className="rounded-lg px-2 py-1 text-xs"
              style={{ backgroundColor: "var(--orion-input)", border: "1px solid var(--orion-border)" }}
            />
            <SettingsSwitch
              label="Enable quiet hours"
              checked={prefs.quiet_hours.enabled}
              onChange={(checked) => savePatch({ quiet_hours: { ...prefs.quiet_hours, enabled: checked } })}
            />
          </div>
        </SettingsRow>
      </SettingsSection>

      <SettingsSection title="Event Triggers" description="Select which ORION lifecycle events generate alerts.">
        {EVENT_LABELS.map((evt) => (
          <SettingsRow key={evt.key} label={evt.label} description={evt.desc}>
            <SettingsSwitch
              label={evt.label}
              checked={Boolean(prefs.events[evt.key])}
              onChange={(checked) => savePatch({ events: { [evt.key]: checked } })}
            />
          </SettingsRow>
        ))}
      </SettingsSection>

      {repos.length > 0 && (
        <SettingsSection title="Per-Repository Overrides" description="Mute or unmute notifications for specific repositories.">
          {repos.map((r) => {
            const muted = Boolean(prefs.repo_overrides?.[r.id]?.muted);
            return (
              <SettingsRow key={r.id} label={r.full_name} description="Receive alerts for scans, tasks, and PRs in this repo.">
                <SettingsSwitch
                  label={`Enable alerts for ${r.full_name}`}
                  checked={!muted}
                  onChange={(enabled) =>
                    savePatch({ repo_overrides: { [r.id]: { muted: !enabled } } })
                  }
                />
              </SettingsRow>
            );
          })}
        </SettingsSection>
      )}
    </div>
  );
}
