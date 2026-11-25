"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { ExternalLink, Loader2, Play, Save } from "lucide-react";
import { api } from "../../../lib/api-client";
import { RepositorySummary, ScanResponse } from "../../../types/contracts";
import { SettingsRow, SettingsSection, SettingsSelect, SettingsSwitch } from "../SettingsPrimitives";

export function MonitoringSettings({ highlightId }: { highlightId?: string | null }) {
  const [repos, setRepos] = useState<RepositorySummary[]>([]);
  const [selectedRepoId, setSelectedRepoId] = useState<string>("");
  const [monitorStatus, setMonitorStatus] = useState<{ operational: boolean; message: string } | null>(null);
  const [scans, setScans] = useState<ScanResponse[]>([]);
  const [enabled, setEnabled] = useState(false);
  const [autoRepair, setAutoRepair] = useState(false);
  const [frequency, setFrequency] = useState("push");
  const [branchesText, setBranchesText] = useState("main");
  const [scanners, setScanners] = useState<string[]>(["sast", "sca", "secrets", "workflows"]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [scanning, setScanning] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const loadRepoState = useCallback(async (repoId: string) => {
    if (!repoId) return;
    try {
      const [overview, scanList] = await Promise.all([
        api.getRepoSecurityOverview(repoId).catch(() => null),
        api.listRepoScans(repoId).catch(() => []),
      ]);
      if (overview) {
        setEnabled(Boolean(overview.monitoring_enabled));
        const cfg = overview.monitoring_config as
          | { scan_frequency?: string; monitored_branches?: string[]; active_scanners?: string[]; auto_repair?: boolean }
          | undefined;
        if (cfg) {
          if (cfg.scan_frequency) setFrequency(cfg.scan_frequency);
          if (cfg.monitored_branches?.length) setBranchesText(cfg.monitored_branches.join(", "));
          if (cfg.active_scanners?.length) setScanners(cfg.active_scanners);
          setAutoRepair(Boolean(cfg.auto_repair));
        }
      }
      setScans(scanList);
    } catch {
      // Keep clean state
    }
  }, []);

  useEffect(() => {
    let mounted = true;
    Promise.all([
      api.listRepos().catch(() => []),
      api.getMonitoringStatus().catch(() => null),
    ])
      .then(([repoList, status]) => {
        if (!mounted) return;
        setRepos(repoList);
        setMonitorStatus(status);
        if (repoList.length) {
          setSelectedRepoId(repoList[0].id);
          void loadRepoState(repoList[0].id);
        }
      })
      .finally(() => {
        if (mounted) setLoading(false);
      });
    return () => {
      mounted = false;
    };
  }, [loadRepoState]);

  const handleSave = async () => {
    if (!selectedRepoId) return;
    setSaving(true);
    setMsg(null);
    try {
      const branches = branchesText
        .split(",")
        .map((b) => b.trim())
        .filter(Boolean);
      await api.configureMonitoring(selectedRepoId, {
        enabled,
        auto_repair: autoRepair,
        scan_frequency: frequency,
        monitored_branches: branches.length ? branches : ["main"],
        active_scanners: scanners.length ? scanners : ["sast"],
      });
      setMsg({ ok: true, text: "Continuous monitoring rules persisted to repository state." });
      await loadRepoState(selectedRepoId);
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : "Failed to save monitoring config." });
    } finally {
      setSaving(false);
    }
  };

  const handleScanNow = async () => {
    if (!selectedRepoId) return;
    setScanning(true);
    setMsg(null);
    try {
      const scan = await api.triggerRepoScan(selectedRepoId);
      setMsg({ ok: true, text: `Security scan queued/completed (status: ${scan.status}).` });
      await loadRepoState(selectedRepoId);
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
          description={monitorStatus?.message || "Unable to verify background worker status."}
        >
          <div className="flex items-center gap-2">
            <span
              className="rounded-md px-2.5 py-1 text-xs font-medium"
              style={{
                backgroundColor: monitorStatus?.operational ? "rgba(76,175,116,0.14)" : "rgba(212,165,87,0.14)",
                color: monitorStatus?.operational ? "#4CAF74" : "#D4A557",
              }}
            >
              {monitorStatus?.operational ? "Operational" : "Degraded / Worker Offline"}
            </span>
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

      <SettingsSection title="Repository Monitoring Rules" description="Shares exact backend state with the Security Dashboard.">
        <SettingsRow
          id="monitoring-config"
          highlighted={highlightId === "monitoring-config"}
          label="Target Repository"
          description="Select repository to configure continuous scanning."
        >
          <SettingsSelect
            ariaLabel="Repository for monitoring"
            value={selectedRepoId}
            onChange={(id) => {
              setSelectedRepoId(id);
              void loadRepoState(id);
            }}
            options={
              repos.length
                ? repos.map((r) => ({ value: r.id, label: r.full_name }))
                : [{ value: "", label: "No repositories connected" }]
            }
          />
        </SettingsRow>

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
          <SettingsSwitch label="Auto repair" checked={autoRepair} onChange={setAutoRepair} disabled={!selectedRepoId} />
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
      </SettingsSection>

      <SettingsSection title="Recent Scans" description="Latest scan runs persisted for this repository.">
        {scans.length === 0 ? (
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
