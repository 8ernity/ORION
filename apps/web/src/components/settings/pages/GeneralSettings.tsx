"use client";

import React, { useEffect, useState } from "react";
import { api } from "../../../lib/api-client";
import { setStoredActiveRepoId } from "../../../lib/active-repo";
import {
  getDeviceSettings,
  isTauriDesktop,
  saveDeviceSettings,
} from "../../../lib/desktop-adapter";
import { RepositorySummary } from "../../../types/contracts";
import { DeviceLocalSettings, GeneralPreferences } from "../../../types/settings";
import { useAuth } from "../../auth/AuthProvider";
import { useSettingsTheme } from "../../theme/ThemeProvider";
import { SettingsRow, SettingsSection, SettingsSelect, SettingsSwitch } from "../SettingsPrimitives";

export function GeneralSettings({ highlightId }: { highlightId?: string | null }) {
  const { user } = useAuth();
  const { preferences, commitUserPreferences } = useSettingsTheme();
  const [repos, setRepos] = useState<RepositorySummary[]>([]);
  const [deviceCfg, setDeviceCfg] = useState<DeviceLocalSettings | null>(null);
  const [statusMsg, setStatusMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const isDesktop = isTauriDesktop();

  const general: GeneralPreferences = preferences?.general || {
    default_mode: "chat",
    default_workspace_id: null,
    default_repo_id: null,
    language: "en",
    timestamp_format: "relative",
    auto_save_editor: true,
    restore_last_session: true,
    confirm_destructive: true,
    default_execution_location: "hosted",
  };

  useEffect(() => {
    void api.listRepos().then(setRepos).catch(() => setRepos([]));
    void getDeviceSettings().then(setDeviceCfg).catch(() => {});
  }, []);

  const updateGeneral = async (patch: Partial<GeneralPreferences>) => {
    setStatusMsg(null);
    try {
      await commitUserPreferences({ general: { ...general, ...patch } });
      setStatusMsg({ ok: true, text: "Saved general preference." });
    } catch (err) {
      setStatusMsg({ ok: false, text: err instanceof Error ? err.message : "Failed to save preference." });
    }
  };

  const updateDesktopOption = async (patch: Partial<DeviceLocalSettings>) => {
    if (!deviceCfg) return;
    setStatusMsg(null);
    try {
      const next = { ...deviceCfg, ...patch };
      const saved = await saveDeviceSettings(next);
      setDeviceCfg(saved);
      setStatusMsg({ ok: true, text: "Saved desktop preference." });
    } catch (err) {
      setStatusMsg({ ok: false, text: err instanceof Error ? err.message : "Failed to save desktop setting." });
    }
  };

  return (
    <div>
      {statusMsg && (
        <div
          className="mb-4 rounded-lg px-3.5 py-2 text-[13px]"
          style={{
            backgroundColor: statusMsg.ok ? "rgba(76, 175, 116, 0.12)" : "rgba(217, 107, 107, 0.14)",
            color: statusMsg.ok ? "#4CAF74" : "#D96B6B",
          }}
        >
          {statusMsg.text}
        </div>
      )}

      <SettingsSection title="Workspace Defaults" description="Configure startup defaults synchronized across your devices.">
        <SettingsRow
          id="default-mode"
          highlighted={highlightId === "default-mode"}
          label="Default Operating Mode"
          description="Select whether new sessions start in Chat (discussion) or Work (autonomous coding)."
        >
          <SettingsSelect
            ariaLabel="Default operating mode"
            value={general.default_mode}
            onChange={(val) => updateGeneral({ default_mode: val as "chat" | "work" })}
            options={[
              { value: "chat", label: "Chat Mode" },
              { value: "work", label: "Work Mode (Autonomous)" },
            ]}
          />
        </SettingsRow>

        <SettingsRow
          id="default-workspace-repo"
          highlighted={highlightId === "default-workspace-repo"}
          label="Default Workspace"
          description="Preferred workspace for newly created conversations."
        >
          <SettingsSelect
            ariaLabel="Default workspace"
            value={general.default_workspace_id || ""}
            onChange={(val) => updateGeneral({ default_workspace_id: val || null })}
            options={[
              { value: "", label: "First accessible workspace" },
              ...(user?.workspaces || []).map((w) => ({
                value: w.workspace_id,
                label: w.workspace_name,
              })),
            ]}
          />
        </SettingsRow>

        <SettingsRow
          label="Default Repository"
          description="Pre-selected GitHub repository when starting a new session."
        >
          <SettingsSelect
            ariaLabel="Default repository"
            value={general.default_repo_id || ""}
            onChange={(val) => {
              void updateGeneral({ default_repo_id: val || null });
              setStoredActiveRepoId(val || null);
            }}
            options={[
              { value: "", label: "No default repository" },
              ...repos.map((r) => ({ value: r.id, label: r.full_name })),
            ]}
          />
        </SettingsRow>

        <SettingsRow
          label="Default Task Execution Location"
          description="Choose hosted server isolation or local desktop container execution where supported."
        >
          <SettingsSelect
            ariaLabel="Default task execution location"
            value={general.default_execution_location}
            onChange={(val) => updateGeneral({ default_execution_location: val as "hosted" | "local" })}
            options={[
              { value: "hosted", label: "Hosted Server Sandbox" },
              { value: "local", label: "Local Desktop Docker" },
            ]}
          />
        </SettingsRow>
      </SettingsSection>

      <SettingsSection title="Language, Editor & Safety" description="Behavior preferences across conversations and workspace files.">
        <SettingsRow
          id="timestamp-format"
          highlighted={highlightId === "timestamp-format"}
          label="Language"
          description="Preferred interface language."
        >
          <SettingsSelect
            ariaLabel="Interface language"
            value={general.language}
            onChange={(val) => updateGeneral({ language: val })}
            options={[
              { value: "en", label: "English (US)" },
              { value: "en-gb", label: "English (UK)" },
            ]}
          />
        </SettingsRow>

        <SettingsRow label="Timestamp Format" description="Display format for sessions, logs, and messages.">
          <SettingsSelect
            ariaLabel="Timestamp format"
            value={general.timestamp_format}
            onChange={(val) =>
              updateGeneral({ timestamp_format: val as GeneralPreferences["timestamp_format"] })
            }
            options={[
              { value: "relative", label: "Relative (e.g. 5m ago)" },
              { value: "absolute_24h", label: "24-Hour (2026-11-24 23:00)" },
              { value: "absolute_12h", label: "12-Hour (Nov 24, 11:00 PM)" },
            ]}
          />
        </SettingsRow>

        <SettingsRow
          label="Auto-Save Editor Changes"
          description="Automatically persist modified sandbox files before verification runs."
        >
          <SettingsSwitch
            label="Auto-save editor changes"
            checked={general.auto_save_editor}
            onChange={(checked) => updateGeneral({ auto_save_editor: checked })}
          />
        </SettingsRow>

        <SettingsRow
          label="Restore Last Session"
          description="Re-open your most recent active conversation on app launch."
        >
          <SettingsSwitch
            label="Restore last session"
            checked={general.restore_last_session}
            onChange={(checked) => updateGeneral({ restore_last_session: checked })}
          />
        </SettingsRow>

        <SettingsRow
          label="Confirm Before Destructive Actions"
          description="Require explicit confirmation before deleting conversations, credentials, or emergency-stopping repos."
        >
          <SettingsSwitch
            label="Confirm destructive actions"
            checked={general.confirm_destructive}
            onChange={(checked) => updateGeneral({ confirm_destructive: checked })}
          />
        </SettingsRow>
      </SettingsSection>

      <SettingsSection
        title="Desktop Application"
        description={
          isDesktop
            ? "Device-local Windows desktop startup and window preferences."
            : "Available in the ORION Tauri Windows Desktop application."
        }
      >
        <SettingsRow
          id="desktop-startup"
          highlighted={highlightId === "desktop-startup"}
          label="Launch on System Startup"
          description={
            isDesktop
              ? "Registers ORION Desktop in Windows current-user startup (HKCU)."
              : "Requires the ORION Desktop Windows app."
          }
        >
          <SettingsSwitch
            label="Launch on startup"
            disabled={!isDesktop || !deviceCfg?.autostart_supported}
            checked={Boolean(deviceCfg?.launch_on_startup)}
            onChange={(checked) => updateDesktopOption({ launch_on_startup: checked })}
          />
        </SettingsRow>

        <SettingsRow
          label="Start Minimized"
          description="Minimize window immediately when launched at startup."
        >
          <SettingsSwitch
            label="Start minimized"
            disabled={!isDesktop || !deviceCfg?.launch_on_startup}
            checked={Boolean(deviceCfg?.start_minimized)}
            onChange={(checked) => updateDesktopOption({ start_minimized: checked })}
          />
        </SettingsRow>

        <SettingsRow
          label="Close to System Tray"
          description={
            deviceCfg?.close_to_tray_supported
              ? "Keep ORION running in the tray when closed."
              : "System tray icon is not enabled in this build; closing exits the desktop window."
          }
        >
          <SettingsSwitch
            label="Close to tray"
            disabled={!deviceCfg?.close_to_tray_supported}
            checked={false}
            onChange={() => {}}
          />
        </SettingsRow>
      </SettingsSection>
    </div>
  );
}
