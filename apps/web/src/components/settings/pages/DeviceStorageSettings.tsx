"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Loader2, Trash2 } from "lucide-react";
import { api } from "../../../lib/api-client";
import {
  cleanupDeviceCache,
  getDeviceSettings,
  getDeviceStorageStats,
  isTauriDesktop,
  saveDeviceSettings,
} from "../../../lib/desktop-adapter";
import {
  DeviceLocalSettings,
  DeviceRegistrationItem,
  DeviceStorageStats,
} from "../../../types/settings";
import { SettingsConfirmDialog, SettingsRow, SettingsSection, SettingsSelect, SettingsSwitch } from "../SettingsPrimitives";

function formatBytes(bytes: number): string {
  if (!bytes) return "0 B";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function DeviceStorageSettings({ highlightId }: { highlightId?: string | null }) {
  const isDesktop = isTauriDesktop();
  const [stats, setStats] = useState<DeviceStorageStats | null>(null);
  const [deviceCfg, setDeviceCfg] = useState<DeviceLocalSettings | null>(null);
  const [devices, setDevices] = useState<DeviceRegistrationItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [confirmCleanup, setConfirmCleanup] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [st, cfg, devList] = await Promise.all([
        getDeviceStorageStats(),
        getDeviceSettings(),
        api.listMyDevices().catch(() => []),
      ]);
      setStats(st);
      setDeviceCfg(cfg);
      setDevices(devList);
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

  const updateDevice = async (patch: Partial<DeviceLocalSettings>) => {
    if (!deviceCfg) return;
    setMsg(null);
    try {
      const next = { ...deviceCfg, ...patch };
      const saved = await saveDeviceSettings(next);
      setDeviceCfg(saved);
      await api
        .upsertMyDevice(saved.device_id, {
          device_name: saved.device_name,
          platform: isDesktop ? "windows-desktop" : "web",
          app_version: "0.3.0",
          preferences: {
            storage_limit_mb: saved.storage_limit_mb,
            auto_cleanup_snapshots: saved.auto_cleanup_snapshots,
            auto_cleanup_days: saved.auto_cleanup_days,
          },
        })
        .catch(() => {});
      setMsg({ ok: true, text: "Saved device storage policy." });
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : "Failed to save storage setting." });
    }
  };

  const handleCleanup = async () => {
    setConfirmCleanup(false);
    setMsg(null);
    try {
      if (isDesktop) {
        const res = await cleanupDeviceCache();
        setMsg({
          ok: true,
          text: `Removed ${res.removed_snapshots} cached snapshot(s) (${formatBytes(res.freed_bytes)} freed). User repositories untouched.`,
        });
      } else {
        let clearedCaches = 0;
        if (typeof caches !== "undefined") {
          const keys = await caches.keys();
          await Promise.all(keys.map((key) => caches.delete(key)));
          clearedCaches = keys.length;
        }
        sessionStorage.removeItem("orion_last_non_settings_url");
        setMsg({
          ok: true,
          text:
            clearedCaches > 0
              ? `Cleared ${clearedCaches} browser cache store(s) and transient UI state.`
              : "Cleared cached browser navigation state (theme & credentials preserved).",
        });
      }
      await loadAll();
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : "Cleanup failed." });
    }
  };

  if (loading) {
    return (
      <div className="py-8 flex items-center gap-2 text-sm" style={{ color: "var(--orion-text-secondary)" }}>
        <Loader2 className="h-4 w-4 animate-spin" /> Inspecting device storage...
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
        title={isDesktop ? "Desktop Snapshot & Cache Storage" : "Browser Storage Usage"}
        description={
          isDesktop
            ? "Cleanup only deletes ORION-managed temporary snapshot caches; user-owned repository directories are never touched."
            : "Browser clients can inspect and clear origin storage; native OS disk paths require ORION Desktop."
        }
      >
        <SettingsRow
          id="snapshot-cache"
          highlighted={highlightId === "snapshot-cache"}
          label={isDesktop ? "Cached Repository Snapshots" : "Browser Origin Storage"}
          description={
            isDesktop
              ? `${stats?.snapshot_count || 0} snapshot directory(s) at ${stats?.snapshots_dir}`
              : "Estimated browser cache and IndexedDB usage for this origin."
          }
        >
          <div className="flex items-center gap-3">
            <span className="text-[13px] font-mono" style={{ color: "var(--orion-text)" }}>
              {formatBytes(stats?.snapshots_bytes || 0)}
            </span>
            <button
              type="button"
              onClick={() => setConfirmCleanup(true)}
              className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium cursor-pointer"
              style={{ backgroundColor: "var(--orion-surface)", color: "#D96B6B", border: "1px solid var(--orion-border)" }}
            >
              <Trash2 className="h-3.5 w-3.5" />
              <span>Clear Cache</span>
            </button>
          </div>
        </SettingsRow>

        <SettingsRow
          label="Config & Temporary Files"
          description={stats?.config_dir || "Local device config directory"}
        >
          <span className="text-[13px] font-mono" style={{ color: "var(--orion-text-secondary)" }}>
            {formatBytes(stats?.temp_bytes || 0)}
          </span>
        </SettingsRow>

        {deviceCfg && (
          <>
            <SettingsRow label="Snapshot Cache Limit" description="Target ceiling for locally materialized snapshots.">
              <SettingsSelect
                ariaLabel="Snapshot cache limit"
                disabled={!isDesktop}
                value={String(deviceCfg.storage_limit_mb)}
                onChange={(val) => updateDevice({ storage_limit_mb: Number(val) })}
                options={[
                  { value: "512", label: "512 MB" },
                  { value: "2048", label: "2 GB" },
                  { value: "5120", label: "5 GB" },
                  { value: "10240", label: "10 GB" },
                ]}
              />
            </SettingsRow>

            <SettingsRow label="Automatic Cache Cleanup" description="Prune unused ORION snapshots older than configured days.">
              <div className="flex items-center gap-2">
                <SettingsSelect
                  ariaLabel="Cleanup schedule"
                  disabled={!isDesktop}
                  value={String(deviceCfg.auto_cleanup_days)}
                  onChange={(val) => updateDevice({ auto_cleanup_days: Number(val) })}
                  options={[
                    { value: "7", label: "After 7 days" },
                    { value: "14", label: "After 14 days" },
                    { value: "30", label: "After 30 days" },
                  ]}
                />
                <SettingsSwitch
                  label="Auto cleanup"
                  disabled={!isDesktop}
                  checked={deviceCfg.auto_cleanup_snapshots}
                  onChange={(checked) => updateDevice({ auto_cleanup_snapshots: checked })}
                />
              </div>
            </SettingsRow>
          </>
        )}
      </SettingsSection>

      {devices.length > 0 && (
        <SettingsSection title="Registered Devices" description="Device-scoped registrations remain isolated per host.">
          {devices.map((d) => (
            <SettingsRow
              key={d.id}
              label={`${d.device_name} (${d.platform})`}
              description={`ID: ${d.device_id} • Last seen: ${new Date(d.last_seen_at).toLocaleString()}`}
            >
              <span className="text-xs font-mono" style={{ color: "var(--orion-text-secondary)" }}>
                v{d.app_version}
              </span>
            </SettingsRow>
          ))}
        </SettingsSection>
      )}

      <SettingsConfirmDialog
        isOpen={confirmCleanup}
        title="Clear ORION cache?"
        message={
          isDesktop
            ? "Removes temporary cached snapshots inside ORION's internal snapshots folder. User-owned repository folders are never deleted."
            : "Clears cached browser preferences for this origin."
        }
        confirmLabel="Clear Cache"
        onCancel={() => setConfirmCleanup(false)}
        onConfirm={handleCleanup}
      />
    </div>
  );
}
