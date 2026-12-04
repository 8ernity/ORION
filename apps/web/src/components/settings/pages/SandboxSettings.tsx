"use client";

import React, { useEffect, useState } from "react";
import { Check, Loader2, RefreshCw } from "lucide-react";
import { api } from "../../../lib/api-client";
import {
  checkDesktopRuntimeStatus,
  getDesktopBackendTarget,
  getDeviceSettings,
  isTauriDesktop,
  saveDeviceSettings,
  setDesktopBackendTarget,
} from "../../../lib/desktop-adapter";
import { DeviceLocalSettings, WorkspaceSandboxPreferences } from "../../../types/settings";
import { useAuth } from "../../auth/AuthProvider";
import { SettingsRow, SettingsSection, SettingsSelect, SettingsSwitch } from "../SettingsPrimitives";

export function SandboxSettings({ highlightId }: { highlightId?: string | null }) {
  const { user } = useAuth();
  const isDesktop = isTauriDesktop();
  const [readiness, setReadiness] = useState<{
    backendOk: boolean;
    dockerAvailable: boolean;
    message: string;
  }>({ backendOk: false, dockerAvailable: false, message: "Probing runtime..." });
  const [desktopRuntime, setDesktopRuntime] = useState<{ docker_available: boolean; git_available: boolean; message: string } | null>(null);
  const [deviceCfg, setDeviceCfg] = useState<DeviceLocalSettings | null>(null);
  const [backendUrlInput, setBackendUrlInput] = useState(api.baseUrl);
  const [wsVersion, setWsVersion] = useState(1);
  const [sandboxPrefs, setSandboxPrefs] = useState<WorkspaceSandboxPreferences | null>(null);
  const [timeoutDraft, setTimeoutDraft] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const primaryWs = user?.workspaces?.[0];
  const canEditWs = Boolean(primaryWs && ["admin", "owner"].includes(primaryWs.role.toLowerCase()));

  const refreshHealth = async () => {
    const ready = await api.getReadiness().catch(() => null);
    if (!ready) {
      setReadiness({ backendOk: false, dockerAvailable: false, message: "Backend API unreachable." });
    } else {
      const dockerDep = ready.dependencies?.find((d) => d.name === "sandbox_docker");
      const dockerOk = Boolean(dockerDep?.details?.docker_available);
      setReadiness({
        backendOk: true,
        dockerAvailable: dockerOk,
        message: dockerOk ? "Docker sandbox engine available." : "Docker daemon unavailable on backend host.",
      });
    }
    if (isDesktop) {
      const dr = await checkDesktopRuntimeStatus().catch(() => null);
      setDesktopRuntime(dr);
    }
  };

  useEffect(() => {
    let mounted = true;
    const timer = window.setTimeout(() => {
      Promise.all([
        refreshHealth(),
        getDeviceSettings().then((d) => mounted && setDeviceCfg(d)).catch(() => {}),
        getDesktopBackendTarget()
          .then((t) => {
            if (mounted && t?.url) setBackendUrlInput(t.url);
          })
          .catch(() => {}),
        primaryWs
          ? api.getWorkspacePreferences(primaryWs.workspace_id).then((env) => {
              if (!mounted) return;
              setSandboxPrefs(env.preferences.sandbox);
              setWsVersion(env.version);
            })
          : Promise.resolve(),
      ]).finally(() => {
        if (mounted) setLoading(false);
      });
    }, 0);
    return () => {
      mounted = false;
      window.clearTimeout(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [primaryWs?.workspace_id]);

  const saveWsSandbox = async (patch: Partial<WorkspaceSandboxPreferences>) => {
    if (!primaryWs || !sandboxPrefs) return;
    setMsg(null);
    try {
      const next = { ...sandboxPrefs, ...patch };
      const res = await api.updateWorkspacePreferences(primaryWs.workspace_id, { sandbox: next }, wsVersion);
      setSandboxPrefs(res.preferences.sandbox);
      setWsVersion(res.version);
      setMsg({ ok: true, text: "Sandbox limits saved." });
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : "Failed to update sandbox settings." });
    }
  };

  const handleSaveBackendTarget = async () => {
    setMsg(null);
    try {
      const clean = backendUrlInput.trim().replace(/\/+$/, "");
      let parsed: URL;
      try {
        parsed = new URL(clean);
      } catch {
        throw new Error("Enter a valid http:// or https:// backend URL.");
      }
      if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
        throw new Error("Backend API URL must start with http:// or https://.");
      }
      if (isDesktop) {
        const res = await setDesktopBackendTarget(clean);
        api.baseUrl = res.url;
      } else {
        api.baseUrl = clean;
      }
      await refreshHealth();
      setMsg({ ok: true, text: `Backend API target updated to ${clean}.` });
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : "Invalid backend URL." });
    }
  };

  const commitTaskTimeout = () => {
    if (timeoutDraft === null || !sandboxPrefs) return;
    const raw = timeoutDraft;
    setTimeoutDraft(null);
    const parsed = Number(raw);
    const clamped = Number.isFinite(parsed) ? Math.min(3600, Math.max(30, parsed)) : 300;
    if (clamped !== sandboxPrefs.task_timeout_seconds) {
      void saveWsSandbox({ task_timeout_seconds: clamped });
    }
  };

  if (loading) {
    return (
      <div className="py-8 flex items-center gap-2 text-sm" style={{ color: "var(--orion-text-secondary)" }}>
        <Loader2 className="h-4 w-4 animate-spin" /> Checking Docker & sandbox health...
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

      <SettingsSection title="Execution Runtime & Health" description="Real live status probed from the API server and local Tauri runtime.">
        <SettingsRow
          id="docker-runtime"
          highlighted={highlightId === "docker-runtime"}
          label="Backend Docker Runtime"
          description={readiness.message}
        >
          <div className="flex items-center gap-2">
            <span
              className="rounded-md px-2.5 py-1 text-xs font-medium"
              style={{
                backgroundColor: readiness.dockerAvailable ? "rgba(76,175,116,0.14)" : "rgba(212,165,87,0.14)",
                color: readiness.dockerAvailable ? "#4CAF74" : "#D4A557",
              }}
            >
              {readiness.dockerAvailable ? "Docker Ready" : readiness.backendOk ? "Docker Offline" : "API Offline"}
            </span>
            <button
              type="button"
              onClick={refreshHealth}
              className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs cursor-pointer"
              style={{ backgroundColor: "var(--orion-surface)", border: "1px solid var(--orion-border)" }}
            >
              <RefreshCw className="h-3.5 w-3.5" />
              <span>Refresh</span>
            </button>
          </div>
        </SettingsRow>

        {isDesktop && desktopRuntime && (
          <SettingsRow
            label="Local Desktop Docker"
            description={desktopRuntime.message}
          >
            <span
              className="rounded-md px-2.5 py-1 text-xs font-medium"
              style={{
                backgroundColor: desktopRuntime.docker_available ? "rgba(76,175,116,0.14)" : "rgba(212,165,87,0.14)",
                color: desktopRuntime.docker_available ? "#4CAF74" : "#D4A557",
              }}
            >
              {desktopRuntime.docker_available ? "Available" : "Unavailable"}
            </span>
          </SettingsRow>
        )}

        <SettingsRow
          label="Selected Execution Runtime"
          description="Choose Docker container isolation or local isolated sandbox adapter."
        >
          <SettingsSelect
            ariaLabel="Selected execution runtime"
            disabled={!canEditWs || !sandboxPrefs}
            value={sandboxPrefs?.default_runtime || "docker"}
            onChange={(val) => {
              void saveWsSandbox({ default_runtime: val as "docker" | "local_isolated" });
              if (deviceCfg) {
                void saveDeviceSettings({ ...deviceCfg, preferred_runtime: val as "docker" | "local_isolated" }).then(setDeviceCfg);
              }
            }}
            options={[
              { value: "docker", label: "Docker Container" },
              { value: "local_isolated", label: "Local Isolated Directory" },
            ]}
          />
        </SettingsRow>
      </SettingsSection>

      <SettingsSection title="Resource Limits, Network & Cleanup" description="Container CPU, memory, timeout, and snapshot lifecycle settings.">
        <SettingsRow
          id="sandbox-limits"
          highlighted={highlightId === "sandbox-limits"}
          label="Backend API Target URL"
          description="Authoritative ORION API endpoint (Port 8000 default; HTTPS required for remote hosts)."
        >
          <div className="flex items-center gap-2">
            <input
              type="text"
              value={backendUrlInput}
              onChange={(e) => setBackendUrlInput(e.target.value)}
              className="w-60 rounded-lg px-3 py-1.5 text-xs font-mono focus:outline-none"
              style={{ backgroundColor: "var(--orion-input)", border: "1px solid var(--orion-border)" }}
            />
            <button
              type="button"
              onClick={handleSaveBackendTarget}
              className="inline-flex items-center gap-1 rounded-lg px-3 py-1.5 text-xs font-medium cursor-pointer"
              style={{ backgroundColor: "var(--orion-accent)", color: "var(--orion-accent-foreground)" }}
            >
              <Check className="h-3.5 w-3.5" />
              <span>Save</span>
            </button>
          </div>
        </SettingsRow>

        <SettingsRow label="Max CPU Cores" description="CPU quota per isolated task container.">
          <SettingsSelect
            ariaLabel="Max CPU cores"
            disabled={!canEditWs || !sandboxPrefs}
            value={String(sandboxPrefs?.max_cpu_cores ?? 2)}
            onChange={(val) => saveWsSandbox({ max_cpu_cores: Number(val) })}
            options={[
              { value: "1", label: "1 vCPU" },
              { value: "2", label: "2 vCPU" },
              { value: "4", label: "4 vCPU" },
              { value: "8", label: "8 vCPU" },
            ]}
          />
        </SettingsRow>

        <SettingsRow label="Max Memory (MB)" description="RAM ceiling enforced on execution containers.">
          <SettingsSelect
            ariaLabel="Max memory"
            disabled={!canEditWs || !sandboxPrefs}
            value={String(sandboxPrefs?.max_memory_mb ?? 1024)}
            onChange={(val) => saveWsSandbox({ max_memory_mb: Number(val) })}
            options={[
              { value: "512", label: "512 MB" },
              { value: "1024", label: "1024 MB" },
              { value: "2048", label: "2048 MB" },
              { value: "4096", label: "4096 MB" },
            ]}
          />
        </SettingsRow>

        <SettingsRow label="Task Command Timeout (seconds)" description="Max single command duration (30–3600s).">
          <input
            type="number"
            min={30}
            max={3600}
            disabled={!canEditWs || !sandboxPrefs}
            value={timeoutDraft ?? String(sandboxPrefs?.task_timeout_seconds ?? 300)}
            onChange={(e) => setTimeoutDraft(e.target.value)}
            onBlur={commitTaskTimeout}
            onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }}
            className="w-24 rounded-lg px-3 py-1.5 text-[13px] font-mono text-right focus:outline-none disabled:opacity-50"
            style={{ backgroundColor: "var(--orion-input)", border: "1px solid var(--orion-border)" }}
          />
        </SettingsRow>

        <SettingsRow label="Network Isolation (--net=none)" description="Block outbound network access inside execution containers.">
          <SettingsSwitch
            label="Network isolation"
            disabled={!canEditWs || !sandboxPrefs}
            checked={Boolean(sandboxPrefs?.network_restricted)}
            onChange={(checked) => saveWsSandbox({ network_restricted: checked })}
          />
        </SettingsRow>

        <SettingsRow label="Auto-Cleanup Temporary Snapshots" description="Clean stale pinned snapshots on idle or restart.">
          <SettingsSwitch
            label="Auto cleanup snapshots"
            disabled={!canEditWs || !sandboxPrefs}
            checked={Boolean(sandboxPrefs?.auto_cleanup_snapshots)}
            onChange={(checked) => saveWsSandbox({ auto_cleanup_snapshots: checked })}
          />
        </SettingsRow>
      </SettingsSection>
    </div>
  );
}
