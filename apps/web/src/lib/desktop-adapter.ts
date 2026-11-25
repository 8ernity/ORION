/**
 * Platform adapter isolating Tauri 2 native desktop commands from Web browser behavior.
 */

import { DeviceLocalSettings, DeviceStorageStats } from "../types/settings";

interface TauriInternals {
  invoke: <T = unknown>(cmd: string, args?: Record<string, unknown>) => Promise<T>;
}

function getTauriInternals(): TauriInternals | null {
  if (typeof window === "undefined") return null;
  const w = window as Window & { __TAURI_INTERNALS__?: TauriInternals };
  return w.__TAURI_INTERNALS__ ?? null;
}

export function isTauriDesktop(): boolean {
  return getTauriInternals() !== null;
}

async function invokeTauri<T>(cmd: string, args?: Record<string, unknown>): Promise<T> {
  const tauri = getTauriInternals();
  if (!tauri || typeof tauri.invoke !== "function") {
    throw new Error("Tauri desktop runtime is not available.");
  }
  return tauri.invoke<T>(cmd, args);
}

const DEFAULT_WEB_DEVICE_SETTINGS: DeviceLocalSettings = {
  device_id: "web-browser",
  device_name: "Web Browser",
  launch_on_startup: false,
  start_minimized: false,
  close_to_tray: false,
  preferred_runtime: "docker",
  local_workspace_path: "",
  storage_limit_mb: 2048,
  auto_cleanup_snapshots: true,
  auto_cleanup_days: 14,
  autostart_supported: false,
  close_to_tray_supported: false,
};

export async function getDeviceSettings(): Promise<DeviceLocalSettings> {
  if (isTauriDesktop()) {
    return invokeTauri<DeviceLocalSettings>("get_device_settings");
  }
  if (typeof window !== "undefined") {
    try {
      const raw = localStorage.getItem("orion_web_device_settings");
      if (raw) {
        return { ...DEFAULT_WEB_DEVICE_SETTINGS, ...(JSON.parse(raw) as Partial<DeviceLocalSettings>) };
      }
    } catch {
      // Ignore malformed localStorage
    }
  }
  return DEFAULT_WEB_DEVICE_SETTINGS;
}

export async function saveDeviceSettings(next: DeviceLocalSettings): Promise<DeviceLocalSettings> {
  if (isTauriDesktop()) {
    return invokeTauri<DeviceLocalSettings>("save_device_settings", { settings: next });
  }
  if (typeof window !== "undefined") {
    localStorage.setItem("orion_web_device_settings", JSON.stringify(next));
  }
  return next;
}

export async function getDeviceStorageStats(): Promise<DeviceStorageStats> {
  if (isTauriDesktop()) {
    return invokeTauri<DeviceStorageStats>("get_device_storage_stats");
  }
  let webBytes = 0;
  if (typeof navigator !== "undefined" && navigator.storage?.estimate) {
    try {
      const est = await navigator.storage.estimate();
      webBytes = est.usage || 0;
    } catch {
      webBytes = 0;
    }
  }
  return {
    snapshots_dir: "Browser origin storage (managed by browser)",
    snapshots_bytes: webBytes,
    snapshot_count: 0,
    config_dir: "localStorage",
    temp_bytes: 0,
  };
}

export async function cleanupDeviceCache(
  olderThanDays?: number
): Promise<{ removed_snapshots: number; freed_bytes: number }> {
  if (isTauriDesktop()) {
    return invokeTauri<{ removed_snapshots: number; freed_bytes: number }>("cleanup_device_cache", {
      olderThanDays: olderThanDays ?? null,
    });
  }
  return { removed_snapshots: 0, freed_bytes: 0 };
}

export async function getDesktopBackendTarget(): Promise<{ url: string; is_local: boolean } | null> {
  if (!isTauriDesktop()) return null;
  return invokeTauri<{ url: string; is_local: boolean }>("get_backend_target");
}

export async function setDesktopBackendTarget(url: string): Promise<{ url: string; is_local: boolean }> {
  return invokeTauri<{ url: string; is_local: boolean }>("set_backend_target", { url });
}

export async function checkDesktopRuntimeStatus(): Promise<{
  docker_available: boolean;
  git_available: boolean;
  version: string;
  message: string;
} | null> {
  if (!isTauriDesktop()) return null;
  return invokeTauri("check_local_runtime_status");
}
