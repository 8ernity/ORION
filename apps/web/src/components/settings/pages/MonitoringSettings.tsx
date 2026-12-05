"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { AlertTriangle, ExternalLink, Loader2, Play, RefreshCw, Save } from "lucide-react";
import { api, ApiError } from "../../../lib/api-client";
import type { MonitoringHealth } from "../../../types/api-generated";
import { RepositorySummary, ScanResponse } from "../../../types/contracts";
import { SettingsRow, SettingsSection, SettingsSelect, SettingsSwitch } from "../SettingsPrimitives";
import { useAuth } from "../../auth/AuthProvider";

type LoadFailure = { message: string; unauthorized: boolean; unreachable: boolean };

function toFailure(err: unknown, fallback: string): LoadFailure {
  const message = err instanceof Error ? err.message : fallback;
  return {
    message,
    unauthorized: err instanceof ApiError && err.status === 401,
    unreachable: message.startsWith("Cannot connect to ORION API server"),
  };
}

function statusSummary(status: MonitoringHealth | null, failure: LoadFailure | null): string {
  if (failure) return `Worker status unavailable: ${failure.message}`;
  if (!status) return "Unable to verify background worker status.";
  if (status.operational) return status.message;
  const missing = [
    !status.broker_ready && "Redis broker unreachable",
    !status.worker_ready && "no recent worker heartbeat",
    !status.scheduler_ready && "no recent scheduler heartbeat",
  ].filter(Boolean);
  return missing.length ? `${status.message} Detected: ${missing.join("; ")}.` : status.message;
}

export function MonitoringSettings({ highlightId }: { highlightId?: string | null }) {
  const [repos, setRepos] = useState<RepositorySummary[]>([]);
  const requestedRepoId = useSearchParams().get("repo");
  const storedRepoId =
    typeof window !== "undefined" ? window.localStorage?.getItem("orion_active_repo_id") || null : null;
  const [pickedSelection, setPickedSelection] = useState<{ base: string | null; id: string } | null>(null);
  const baseSelectionId = requestedRepoId ?? storedRepoId;
  const activeRepoId = pickedSelection && pickedSelection.base === requestedRepoId ? pickedSelection.id : baseSelectionId;
  const selectedRepo = activeRepoId
    ? repos.find(repo => repo.id === activeRepoId)
    : repos.length === 1 ? repos[0] : undefined;
  const selectedRepoId = selectedRepo?.id ?? "";
  const [monitorStatus, setMonitorStatus] = useState<MonitoringHealth | null>(null);
  const [loadedRepoId, setLoadedRepoId] = useState("");
  const activeLoad = useRef<symbol | null>(null);
  const [scans, setScans] = useState<ScanResponse[] | null>(null);
  const [enabled, setEnabled] = useState(false);
  const [autoRepair, setAutoRepair] = useState(false);
  const [frequency, setFrequency] = useState("hourly");
  const [branchesText, setBranchesText] = useState("main");
  const [scanners, setScanners] = useState<string[]>(["sast", "sca", "secrets", "workflows"]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [scanning, setScanning] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [reposFailure, setReposFailure] = useState<LoadFailure | null>(null);
  const [statusFailure, setStatusFailure] = useState<LoadFailure | null>(null);
  const [reloading, setReloading] = useState(false);
  const { signOut } = useAuth();

  const loadRepoState = useCallback(async (repo: RepositorySummary) => {
    const request = Symbol();
    activeLoad.current = request;
    setLoadedRepoId("");
    setScans(null);
    try {
      const [overview, scanList] = await Promise.all([
        api.getRepoSecurityOverview(repo.id),
        api.listRepoScans(repo.id).catch(() => null),
      ]);
      if (request !== activeLoad.current) return;
      const cfg = overview.monitoring_config;
      setEnabled(Boolean(overview.monitoring_enabled));
      setFrequency(cfg?.scan_frequency ?? "hourly");
      setBranchesText(cfg?.monitored_branches?.join(", ") || repo.default_branch || "main");
      setScanners(cfg?.active_scanners ?? ["sast", "sca", "secrets", "workflows"]);
      setAutoRepair(Boolean(cfg?.auto_repair));
      setScans(scanList);
      setLoadedRepoId(repo.id);
    } catch (err) {
      if (request === activeLoad.current) setMsg({ ok: false, text: err instanceof Error ? err.message : "Unable to load monitoring settings." });
    }
  }, []);

  const applyOverview = useCallback(
    (
      repoResult: PromiseSettledResult<RepositorySummary[]>,
      statusResult: PromiseSettledResult<MonitoringHealth>,
    ) => {
      if (repoResult.status === "fulfilled") {
        setRepos(repoResult.value);
        setReposFailure(null);
      } else {
        setRepos([]);
        setReposFailure(toFailure(repoResult.reason, "Unable to load repositories."));
      }
      if (statusResult.status === "fulfilled") {
        setMonitorStatus(statusResult.value);
        setStatusFailure(null);
      } else {
        setMonitorStatus(null);
        setStatusFailure(toFailure(statusResult.reason, "Unable to check background monitoring services."));
      }
    },
    []
  );

  const loadOverview = useCallback(
    () => Promise.allSettled([api.listRepos(), api.getMonitoringStatus()] as const),
    []
  );

  useEffect(() => {
    let mounted = true;
    void loadOverview().then(([repoResult, statusResult]) => {
      if (!mounted) return;
      applyOverview(repoResult, statusResult);
      setLoading(false);
    });
    return () => {
      mounted = false;
    };
  }, [applyOverview, loadOverview]);

  const retryOverview = async () => {
    setReloading(true);
    try {
      const [repoResult, statusResult] = await loadOverview();
      applyOverview(repoResult, statusResult);
    } finally {
      setReloading(false);
    }
  };

  const useDefaultBackend = () => {
    api.resetBaseUrl();
    window.location.reload();
  };

  useEffect(() => {
    let mounted = true;
    if (selectedRepo) {
      void Promise.resolve().then(() => {
        if (mounted) void loadRepoState(selectedRepo);
      });
    }
    return () => {
      mounted = false;
      activeLoad.current = null;
    };
  }, [selectedRepo, loadRepoState]);

  useEffect(() => {
    if (loading) return;
    let mounted = true;
    let refreshing = false;
    const timer = window.setInterval(async () => {
      if (refreshing || document.hidden) return;
      refreshing = true;
      try {
        const request = activeLoad.current;
        const includeScans = Boolean(selectedRepoId && loadedRepoId === selectedRepoId);
        const [statusResult, historyResult] = await Promise.allSettled([
          api.getMonitoringStatus(),
          includeScans ? api.listRepoScans(selectedRepoId) : Promise.resolve(null),
        ]);
        if (!mounted) return;
        if (statusResult.status === "fulfilled") {
          setMonitorStatus(statusResult.value);
          setStatusFailure(null);
        } else {
          setMonitorStatus(null);
          setStatusFailure(toFailure(statusResult.reason, "Unable to check background monitoring services."));
        }
        if (includeScans && request === activeLoad.current && historyResult.status === "fulfilled") {
          setScans(historyResult.value);
        }
      } finally {
        refreshing = false;
      }
    }, 10000);
    return () => { mounted = false; window.clearInterval(timer); };
  }, [loading, selectedRepoId, loadedRepoId]);

  const handleSave = async () => {
    if (!selectedRepo || loadedRepoId !== selectedRepoId) return;
    setSaving(true);
    setMsg(null);
    try {
      const branches = branchesText
        .split(",")
        .map((b) => b.trim())
        .filter(Boolean);
      await api.configureMonitoring(selectedRepoId, {
        enabled,
        auto_repair: enabled && autoRepair,
        scan_frequency: frequency,
        monitored_branches: branches.length ? branches : [selectedRepo.default_branch || "main"],
        active_scanners: scanners.length ? scanners : ["sast"],
      });
      setMsg({ ok: true, text: "Continuous monitoring rules persisted to repository state." });
      await loadRepoState(selectedRepo);
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : "Failed to save monitoring config." });
    } finally {
      setSaving(false);
    }
  };

  const handleScanNow = async () => {
    if (!selectedRepo || loadedRepoId !== selectedRepoId) return;
    setScanning(true);
    setMsg(null);
    try {
      const scan = await api.triggerRepoScan(selectedRepoId);
      setMsg({ ok: true, text: `Security scan queued/completed (status: ${scan.status}).` });
      await loadRepoState(selectedRepo);
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : "Failed to trigger scan." });
    } finally {
      setScanning(false);
    }
  };

  const toggleScanner = (sc: string) => {
    setScanners((prev) => (prev.includes(sc) ? prev.filter((x) => x !== sc) : [...prev, sc]));
  };

  if (loading) {
    return (
      <div className="py-8 flex items-center gap-2 text-sm" style={{ color: "var(--orion-text-secondary)" }}>
        <Loader2 className="h-4 w-4 animate-spin" /> Loading continuous monitoring configuration...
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

      <SettingsSection title="Background Service Status" description="Reads live Redis / Celery worker / Beat readiness without duplicating the Security Dashboard.">
        <SettingsRow
          label="Monitoring Worker Health"
          description={statusSummary(monitorStatus, statusFailure)}
        >
          <div className="flex items-center gap-2">
            <span
              className="rounded-md px-2.5 py-1 text-xs font-medium"
              style={{
                backgroundColor: statusFailure
                  ? "rgba(217,107,107,0.14)"
                  : monitorStatus?.operational ? "rgba(76,175,116,0.14)" : "rgba(212,165,87,0.14)",
                color: statusFailure ? "#D96B6B" : monitorStatus?.operational ? "#4CAF74" : "#D4A557",
              }}
            >
              {statusFailure ? "Status Unavailable" : monitorStatus?.operational ? "Operational" : "Degraded / Worker Offline"}
            </span>
            <button
              type="button"
              onClick={() => void retryOverview()}
              disabled={reloading}
              className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs font-medium cursor-pointer disabled:opacity-50"
              style={{ backgroundColor: "var(--orion-surface)", border: "1px solid var(--orion-border)" }}
            >
              <RefreshCw className={`h-3 w-3 ${reloading ? "animate-spin" : ""}`} />
              <span>{reloading ? "Checking..." : "Recheck"}</span>
            </button>
            <Link
              href="/security"
              className="inline-flex items-center gap-1 rounded-lg px-3 py-1.5 text-xs font-medium"
              style={{ backgroundColor: "var(--orion-surface)", border: "1px solid var(--orion-border)" }}
            >
              <span>Security Dashboard</span>
              <ExternalLink className="h-3 w-3" />
            </Link>
          </div>
        </SettingsRow>
      </SettingsSection>

      {monitorStatus?.repair_runner_message && <p className="mb-3 text-sm">
        {monitorStatus.repair_runner_message} {monitorStatus.github_writes_enabled === false && "Draft PR publication is disabled on this worker."}
      </p>}

      {reposFailure && (
        <div
          className="mb-3 rounded-lg px-3.5 py-2.5 text-[13px]"
          style={{ backgroundColor: "rgba(217, 107, 107, 0.14)", color: "#D96B6B" }}
          role="alert"
        >
          <div className="flex items-start gap-2">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
            <div>
              <div className="font-medium">Repositories could not be loaded, so none can be selected.</div>
              <div className="mt-0.5 break-words">{reposFailure.message}</div>
            </div>
          </div>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => void retryOverview()}
              disabled={reloading}
              className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs font-medium cursor-pointer disabled:opacity-50"
              style={{ backgroundColor: "var(--orion-surface)", color: "var(--orion-text)", border: "1px solid var(--orion-border)" }}
            >
              <RefreshCw className={`h-3 w-3 ${reloading ? "animate-spin" : ""}`} />
              <span>{reloading ? "Retrying..." : "Retry"}</span>
            </button>
            {reposFailure.unauthorized && (
              <button
                type="button"
                onClick={() => void signOut()}
                className="rounded-lg px-2.5 py-1.5 text-xs font-medium cursor-pointer"
                style={{ backgroundColor: "var(--orion-surface)", color: "var(--orion-text)", border: "1px solid var(--orion-border)" }}
              >
                Sign in again
              </button>
            )}
            {reposFailure.unreachable && (
              <button
                type="button"
                onClick={useDefaultBackend}
                className="rounded-lg px-2.5 py-1.5 text-xs font-medium cursor-pointer"
                style={{ backgroundColor: "var(--orion-surface)", color: "var(--orion-text)", border: "1px solid var(--orion-border)" }}
              >
                Use default backend
              </button>
            )}
          </div>
        </div>
      )}

      <SettingsSection title="Repository Monitoring Rules" description="Shares exact backend state with the Security Dashboard.">
        <SettingsRow
          id="monitoring-config"
          highlighted={highlightId === "monitoring-config"}
          label="Target Repository"
          description={reposFailure ? "Repositories unavailable until the API request succeeds." : "Select repository to configure continuous scanning."}
        >
          <SettingsSelect
            ariaLabel="Repository for monitoring"
            disabled={saving || scanning || Boolean(reposFailure)}
            value={selectedRepoId}
            onChange={(id) => {
              if (!repos.some(repo => repo.id === id)) return;
              setPickedSelection({ base: requestedRepoId, id });
              if (typeof window !== "undefined") {
                try {
                  window.localStorage?.setItem("orion_active_repo_id", id);
                  window.dispatchEvent?.(
                    new CustomEvent("orion:active-repo-changed", { detail: { repoId: id } }),
                  );
                } catch {
                  // Ignore storage errors
                }
              }
              const url = new URL(window.location.href);
              url.searchParams.set("repo", id);
              window.history.replaceState(null, "", url);
              setMsg(null);
            }}
            options={
              reposFailure
                ? [{ value: "", label: "Repositories unavailable" }]
                : repos.length
                ? [
                    ...(!selectedRepo ? [{ value: "", label: activeRepoId ? "Repository unavailable. Select another repository" : "Select a repository" }] : []),
                    ...repos.map((r) => ({ value: r.id, label: r.full_name })),
                  ]
                : [{ value: "", label: "No repositories connected" }]
            }
          />
        </SettingsRow>

        {selectedRepo && loadedRepoId !== selectedRepoId && (
          msg?.ok === false
            ? <button type="button" onClick={() => { setMsg(null); void loadRepoState(selectedRepo); }}>Reload settings</button>
            : <p role="status">Loading repository settings…</p>
        )}
        {selectedRepo && loadedRepoId === selectedRepoId && <>
        <SettingsRow label="Enable Continuous Monitoring" description="Run scans automatically on configured triggers.">
          <SettingsSwitch label="Enable continuous monitoring" checked={enabled} onChange={setEnabled} disabled={!selectedRepoId} />
        </SettingsRow>

        <SettingsRow label="Scan Schedule / Trigger" description="Choose push-triggered or periodic background scans.">
          <SettingsSelect
            ariaLabel="Scan schedule"
            disabled={!selectedRepoId}
            value={frequency}
            onChange={setFrequency}
            options={[
              { value: "push", label: "On GitHub Push / PR" },
              { value: "hourly", label: "Hourly" },
              { value: "daily", label: "Daily" },
              { value: "weekly", label: "Weekly" },
            ]}
          />
        </SettingsRow>

        <SettingsRow label="Monitored Branches" description="Comma-separated branch names (e.g. main, develop).">
          <input
            type="text"
            value={branchesText}
            disabled={!selectedRepoId}
            onChange={(e) => setBranchesText(e.target.value)}
            className="w-56 rounded-lg px-3 py-1.5 text-[13px] font-mono focus:outline-none"
            style={{ backgroundColor: "var(--orion-input)", border: "1px solid var(--orion-border)" }}
          />
        </SettingsRow>

        <SettingsRow label="Enabled Scanners" description="Select static analysis, dependency CVE, secrets, and CI workflow checks.">
          <div className="flex flex-wrap justify-end gap-1.5">
            {["sast", "sca", "secrets", "workflows"].map((sc) => {
              const active = scanners.includes(sc);
              return (
                <button
                  key={sc}
                  type="button"
                  disabled={!selectedRepoId}
                  onClick={() => toggleScanner(sc)}
                  className="rounded-md px-2.5 py-1 text-xs font-mono uppercase cursor-pointer"
                  style={{
                    backgroundColor: active ? "var(--orion-accent)" : "var(--orion-surface)",
                    color: active ? "var(--orion-accent-foreground)" : "var(--orion-text-secondary)",
                    border: "1px solid var(--orion-border)",
                  }}
                >
                  {sc}
                </button>
              );
            })}
          </div>
        </SettingsRow>

        <SettingsRow label="Auto-Investigate & Propose Fixes" description="Queue repair proposals when critical/high findings appear (Draft PR approval still required).">
          <SettingsSwitch label="Auto repair" checked={autoRepair} onChange={setAutoRepair} disabled={!enabled} />
        </SettingsRow>

        <SettingsRow label="Save or Run Scan" description="Persist rules or trigger an immediate scan at HEAD.">
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={!selectedRepoId || scanning}
              onClick={handleScanNow}
              className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium cursor-pointer disabled:opacity-50"
              style={{ backgroundColor: "var(--orion-surface)", border: "1px solid var(--orion-border)" }}
            >
              <Play className="h-3.5 w-3.5" />
              <span>{scanning ? "Scanning..." : "Scan Now"}</span>
            </button>
            <button
              type="button"
              disabled={!selectedRepoId || saving}
              onClick={handleSave}
              className="inline-flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 text-xs font-medium cursor-pointer disabled:opacity-50"
              style={{ backgroundColor: "var(--orion-accent)", color: "var(--orion-accent-foreground)" }}
            >
              <Save className="h-3.5 w-3.5" />
              <span>{saving ? "Saving..." : "Save Rules"}</span>
            </button>
          </div>
        </SettingsRow>
        </>}
      </SettingsSection>

      <SettingsSection title="Recent Scans" description="Latest scan runs persisted for this repository.">
        {!selectedRepo || loadedRepoId !== selectedRepoId ? null : scans === null ? (
          <p>Scan history is unavailable.</p>
        ) : scans.length === 0 ? (
          <div className="py-3 text-[13px]" style={{ color: "var(--orion-text-secondary)" }}>
            No scans recorded yet for this repository.
          </div>
        ) : (
          scans.slice(0, 5).map((s) => (
            <SettingsRow
              key={s.id}
              label={`${s.branch} @ ${s.commit_sha.slice(0, 7)} (${s.scan_type})`}
              description={`Findings: ${s.findings_count} (Critical: ${s.critical_count}, High: ${s.high_count}) • ${new Date(s.created_at).toLocaleString()}`}
            >
              <span className="rounded-md px-2.5 py-1 text-xs capitalize" style={{ backgroundColor: "var(--orion-surface)" }}>
                {s.status}
              </span>
            </SettingsRow>
          ))
        )}
      </SettingsSection>
    </div>
  );
}
