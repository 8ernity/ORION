"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { PageHeader } from "../../components/layout/PageHeader";
import {
  ShieldCheck,
  ShieldAlert,
  Lock,
  Save,
  Search,
  Play,
  AlertTriangle,
  Flame,
  Info,
  X,
  Sliders,
  Settings,
  History,
  GitBranch,
} from "lucide-react";
import { api } from "../../lib/api-client";
import { getStoredActiveRepoId, pickPreferredRepoId, setStoredActiveRepoId } from "../../lib/active-repo";
import type { MonitoringHealth } from "../../types/api-generated";
import {
  FindingResponse,
  RemediationProposalResponse,
  RepoPolicySpec,
  RepoSecurityOverview,
  RepositorySummary,
  ScanResponse,
} from "../../types/contracts";

export default function SecurityPolicyPage() {
  const [activeTab, setActiveTab] = useState<"findings" | "policy">("findings");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [scanning, setScanning] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [repos, setRepos] = useState<RepositorySummary[]>([]);
  const [selectedRepo, setSelectedRepo] = useState<string>("default");
  const activeRepoRef = useRef("default");
  const [monitorHealth, setMonitorHealth] = useState<
    Pick<MonitoringHealth, "operational" | "message" | "repair_runner_message" | "github_writes_enabled"> | null
  >(null);

  // Security Monitoring & Findings State
  const [repoOverview, setRepoOverview] = useState<RepoSecurityOverview | null>(null);
  const [findings, setFindings] = useState<FindingResponse[]>([]);
  const [scans, setScans] = useState<ScanResponse[]>([]);
  const [selectedFinding, setSelectedFinding] = useState<FindingResponse | null>(null);
  const [remediationProposal, setRemediationProposal] = useState<RemediationProposalResponse | null>(null);
  const [remediationError, setRemediationError] = useState<string | null>(null);
  const [remediating, setRemediating] = useState(false);
  const [showMonitoringModal, setShowMonitoringModal] = useState(false);

  // Filters
  const [searchQuery, setSearchQuery] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("all");
  const [severityFilter, setSeverityFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState("open");

  // Continuous Monitoring Settings
  const [monitoringEnabled, setMonitoringEnabled] = useState(false);
  const [autoRepair, setAutoRepair] = useState(false);
  const [scanFrequency, setScanFrequency] = useState("hourly");
  const [monitoredBranches, setMonitoredBranches] = useState("main");
  const [activeScanners, setActiveScanners] = useState<string[]>([
    "sast",
    "sca",
    "secrets",
    "workflows",
  ]);

  // Policy State
  const [policy, setPolicy] = useState<RepoPolicySpec>({
    version: 1,
    enabled: true,
    allowed_workflows: ["CI_REPAIR", "ISSUE_TO_PR", "PR_REVIEW", "DEPENDENCY_UPDATE", "SECURITY_REMEDIATION"],
    allowed_branches: ["main", "master", "orion/*"],
    protected_branches: ["main", "master", "prod"],
    allowed_paths: ["*"],
    prohibited_paths: [".github/workflows/**", ".env*", "secrets/**"],
    max_tool_calls: 80,
    max_repair_cycles: 3,
    max_runtime_minutes: 45,
    max_model_cost_usd: 5.0,
    max_changed_files: 20,
    require_approval_for_draft_pr: false,
    custom_rules: [],
  });

  const loadData = async (targetRepoId?: string) => {
    try {
      setLoading(true);
      const reposList = await api.listRepos().catch(() => []);
      setRepos(reposList);

      const repoToFetch =
        pickPreferredRepoId(reposList, targetRepoId, getStoredActiveRepoId()) || "default";
      setSelectedRepo(repoToFetch);
      activeRepoRef.current = repoToFetch;

      if (repoToFetch !== "default") {
        await Promise.all([
          loadSecurityData(repoToFetch),
          api.getRepoPolicy(repoToFetch).then((p) => { if (p) setPolicy(p); }).catch(() => null),
        ]);
      } else {
        const p = await api.getRepoPolicy("default").catch(() => null);
        if (p) setPolicy(p);
      }
    } catch (err) {
      console.error("Failed to load data", err);
    } finally {
      setLoading(false);
    }
  };

  const loadSecurityData = async (repoId: string) => {
    try {
      const [overview, fList, sList] = await Promise.all([
        api.getRepoSecurityOverview(repoId),
        api.listRepoFindings(repoId, {
          severity: severityFilter,
          category: categoryFilter,
          status: statusFilter,
          search: searchQuery,
        }),
        api.listRepoScans(repoId),
      ]);

      if (activeRepoRef.current !== repoId) return;

      if (overview) {
        setRepoOverview(overview);
      }
      setFindings(fList);
      setScans(sList);
    } catch (err) {
      console.error("Failed to load security data", err);
      if (activeRepoRef.current === repoId) setMessage(`Unable to load scan evidence: ${(err as Error).message}`);
    }
  };

  useEffect(() => {
    const timer = setTimeout(() => { void loadData(); }, 0);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleRepoChange = async (repoId: string) => {
    activeRepoRef.current = repoId;
    setSelectedRepo(repoId);
    setStoredActiveRepoId(repoId !== "default" ? repoId : null);
    setSelectedFinding(null);
    setRemediationProposal(null);
    setRemediationError(null);
    if (repoId !== "default") {
      setLoading(true);
      try {
        await loadSecurityData(repoId);
        const p = await api.getRepoPolicy(repoId).catch(() => null);
        if (p) setPolicy(p);
      } finally {
        setLoading(false);
      }
    }
  };

  useEffect(() => {
    let cancelled = false;
    const refresh = async () => {
      if (selectedRepo !== "default") await loadSecurityData(selectedRepo);
      try {
        const health = await api.getMonitoringStatus();
        if (!cancelled) setMonitorHealth(health);
      } catch {
        if (!cancelled) setMonitorHealth({ operational: false, message: "Background monitoring status could not be verified." });
      }
    };
    const initial = setTimeout(() => { void refresh(); }, 0);
    const timer = setInterval(() => { if (!document.hidden) void refresh(); }, 10000);
    return () => { cancelled = true; clearTimeout(initial); clearInterval(timer); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedRepo]);

  const handleFilterChange = async () => {
    if (selectedRepo !== "default") {
      const fList = await api.listRepoFindings(selectedRepo, {
        severity: severityFilter,
        category: categoryFilter,
        status: statusFilter,
        search: searchQuery,
      }).catch(() => []);
      setFindings(fList);
    }
  };

  useEffect(() => {
    if (selectedRepo !== "default") {
      const timer = setTimeout(() => { void handleFilterChange(); }, 200);
      return () => clearTimeout(timer);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [severityFilter, categoryFilter, statusFilter, searchQuery]);

  const handleTriggerScan = async () => {
    if (selectedRepo === "default" || scanning) return;
    try {
      setScanning(true);
      const scan = await api.triggerRepoScan(selectedRepo);
      await loadSecurityData(selectedRepo);
      setMessage(`Scan ${scan.id} is ${scan.status}. Results will update when the background worker processes it.`);
    } catch (err: unknown) {
      setMessage(`Scan failed: ${(err as Error).message}`);
    } finally {
      setScanning(false);
    }
  };

  const handleSaveMonitoring = async () => {
    if (selectedRepo === "default") return;
    try {
      setSaving(true);
      await api.configureMonitoring(selectedRepo, {
        enabled: monitoringEnabled,
        auto_repair: monitoringEnabled && autoRepair,
        scan_frequency: scanFrequency,
        monitored_branches: monitoredBranches.split(",").map((s) => s.trim()).filter(Boolean),
        active_scanners: activeScanners,
      });
      setShowMonitoringModal(false);
      setMessage(monitoringEnabled ? "Monitoring saved. Baseline scans are queued; background services must remain running." : "Monitoring disabled.");
      await loadSecurityData(selectedRepo);
    } catch (err: unknown) {
      setMessage(`Failed to configure monitoring: ${(err as Error).message}`);
    } finally {
      setSaving(false);
    }
  };

  const handleSavePolicy = async () => {
    try {
      setSaving(true);
      await api.updateRepoPolicy(selectedRepo, policy);
      const repoName = repos.find((r) => r.id === selectedRepo)?.full_name || "default repository";
      setMessage(`Policy guardrails successfully updated for ${repoName}.`);
    } catch (err: unknown) {
      setMessage(`Policy save error: ${(err as Error).message}`);
    } finally {
      setSaving(false);
    }
  };

  const handleSelectFinding = (finding: FindingResponse) => {
    setSelectedFinding(finding);
    if (selectedFinding?.id !== finding.id) {
      setRemediationProposal(null);
      setRemediationError(null);
    }
  };

  const handleRemediate = async (finding: FindingResponse, retryRunId?: string) => {
    if (selectedFinding?.id !== finding.id) {
      setRemediationProposal(null);
    }
    setSelectedFinding(finding);
    setRemediationError(null);
    try {
      setRemediating(true);
      const proposal = await api.remediateFinding(finding.repo_id, finding.id, retryRunId);
      setRemediationProposal(proposal);
    } catch (err: unknown) {
      const text = (err as Error).message;
      setRemediationError(text);
      setMessage(`Remediation generation failed: ${text}`);
    } finally {
      setRemediating(false);
    }
  };

  useEffect(() => {
    if (!selectedFinding || !remediationProposal) return;
    if (remediationProposal.finding_id !== selectedFinding.id) return;
    const inFlight = [
      "QUEUED",
      "PLANNING",
      "EXECUTING",
      "RUNNING",
      "VERIFYING",
      "REVIEWING",
      "DELIVERING",
    ].includes(remediationProposal.status);
    if (!inFlight) return;
    let cancelled = false;
    const timer = setInterval(() => {
      if (document.hidden || cancelled) return;
      api
        .remediateFinding(selectedFinding.repo_id, selectedFinding.id)
        .then((next) => {
          if (!cancelled) setRemediationProposal(next);
        })
        .catch(() => {});
    }, 3000);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [selectedFinding, remediationProposal]);

  const handleStatusChange = async (findingId: string, newStatus: string) => {
    if (selectedRepo === "default") return;
    try {
      await api.updateFindingStatus(selectedRepo, findingId, newStatus);
      await loadSecurityData(selectedRepo);
      if (selectedFinding && selectedFinding.id === findingId) {
        setSelectedFinding({ ...selectedFinding, status: newStatus });
      }
      setMessage(`Finding status updated to '${newStatus}'.`);
    } catch (err: unknown) {
      setMessage(`Failed to update status: ${(err as Error).message}`);
    }
  };

  const severityBadge = (sev: string) => {
    switch (sev.toLowerCase()) {
      case "critical":
        return <span className="px-2 py-0.5 rounded text-[10px] font-bold bg-[#EF4444]/20 text-[#EF4444] border border-[#EF4444]/40">CRITICAL</span>;
      case "high":
        return <span className="px-2 py-0.5 rounded text-[10px] font-bold bg-[#F97316]/20 text-[#F97316] border border-[#F97316]/40">HIGH</span>;
      case "medium":
        return <span className="px-2 py-0.5 rounded text-[10px] font-semibold bg-[#EAB308]/20 text-[#EAB308] border border-[#EAB308]/40">MEDIUM</span>;
      case "low":
        return <span className="px-2 py-0.5 rounded text-[10px] font-medium bg-[#3B82F6]/20 text-[#3B82F6] border border-[#3B82F6]/40">LOW</span>;
      default:
        return <span className="px-2 py-0.5 rounded text-[10px] font-medium bg-[#737373]/20 text-[#A3A3A3]">INFO</span>;
    }
  };

  const categoryBadge = (cat: string) => {
    const colors: Record<string, string> = {
      sast: "text-[#A78BFA] bg-[#A78BFA]/10 border-[#A78BFA]/30",
      sca: "text-[#38BDF8] bg-[#38BDF8]/10 border-[#38BDF8]/30",
      secret: "text-[#F43F5E] bg-[#F43F5E]/10 border-[#F43F5E]/30",
      workflow: "text-[#34D399] bg-[#34D399]/10 border-[#34D399]/30",
      config: "text-[#FBBF24] bg-[#FBBF24]/10 border-[#FBBF24]/30",
    };
    return (
      <span className={`px-2 py-0.5 rounded text-[10px] uppercase font-mono border ${colors[cat.toLowerCase()] || "text-[#949494] bg-[#262626]"}`}>
        {cat}
      </span>
    );
  };

  return (
    <div
      className="flex h-screen flex-1 flex-col overflow-hidden"
      style={{ backgroundColor: "var(--orion-bg)", color: "var(--orion-text)" }}
    >
      {monitorHealth && !monitorHealth.operational && <div role="status" className="px-6 py-2 text-xs text-amber-300 border-b border-amber-900">{monitorHealth.message}</div>}
      <PageHeader
        title="Security Command Center"
        subtitle="Continuous event-driven monitoring, SAST, SCA, secret defense & guardrails"
        actions={
          <>
            <select
              value={selectedRepo}
              onChange={(e) => handleRepoChange(e.target.value)}
              disabled={loading || scanning}
              className="rounded-lg border px-2.5 py-1.5 text-xs outline-none transition"
              style={{
                backgroundColor: "var(--orion-input)",
                borderColor: "var(--orion-border)",
                color: "var(--orion-text)",
              }}
            >
              {repos.length === 0 && <option value="default">Default Repository Policy</option>}
              {repos.map((r) => (
                <option key={r.id} value={r.id} style={{ backgroundColor: "var(--orion-surface)" }}>
                  {r.full_name}
                </option>
              ))}
            </select>

            {activeTab === "findings" && (
              <>
                <button
                  disabled={repoOverview?.repo_id !== selectedRepo}
                  onClick={() => {
                    const config = repoOverview?.monitoring_config;
                    setMonitoringEnabled(Boolean(repoOverview?.monitoring_enabled));
                    setAutoRepair(config?.auto_repair ?? false);
                    setScanFrequency(config?.scan_frequency ?? "hourly");
                    setMonitoredBranches(config?.monitored_branches.join(", ") ?? repos.find(r => r.id === selectedRepo)?.default_branch ?? "main");
                    setActiveScanners(config?.active_scanners ?? ["sast", "sca", "secrets", "workflows"]);
                    setShowMonitoringModal(true);
                  }}
                  className="flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition hover:opacity-90"
                  style={{
                    backgroundColor: "var(--orion-input)",
                    borderColor: "var(--orion-border)",
                    color: "var(--orion-text)",
                  }}
                >
                  <Settings className="h-3.5 w-3.5" />
                  Monitoring: {repoOverview?.monitoring_enabled ? "Enrolled" : "Disabled"}
                </button>

                <button
                  onClick={handleTriggerScan}
                  disabled={scanning || selectedRepo === "default"}
                  className="flex items-center gap-1.5 rounded-lg bg-[#4CAF74] text-[#171717] px-3 py-1.5 text-xs font-semibold hover:bg-[#439C66] transition disabled:opacity-40"
                >
                  <Play className={`h-3 w-3 ${scanning ? "animate-spin" : ""}`} />
                  {scanning ? "Scanning..." : "Scan Now"}
                </button>
              </>
            )}

            {activeTab === "policy" && (
              <button
                onClick={handleSavePolicy}
                disabled={saving}
                className="flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition disabled:opacity-40"
                style={{
                  backgroundColor: "var(--orion-accent)",
                  color: "var(--orion-accent-fg)",
                }}
              >
                <Save className="h-3.5 w-3.5" />
                {saving ? "Saving..." : "Save Policy"}
              </button>
            )}
          </>
        }
      />

      {/* Tabs */}
      <div
        className="flex items-center gap-4 border-b px-6"
        style={{ backgroundColor: "var(--orion-surface)", borderColor: "var(--orion-border)" }}
      >
        <button
          onClick={() => setActiveTab("findings")}
          className={`py-2 text-xs font-medium border-b-2 transition flex items-center gap-2 ${
            activeTab === "findings"
              ? "border-[#4CAF74] text-[#F5F5F5]"
              : "border-transparent text-[#949494] hover:text-[#D4D4D4]"
          }`}
        >
          <ShieldAlert className="h-3.5 w-3.5" />
          Vulnerability Intelligence & Scans
          {repoOverview && repoOverview.findings_count > 0 && (
            <span className="px-1.5 py-0.2 rounded-full text-[10px] bg-[#EF4444]/20 text-[#EF4444] font-bold">
              {repoOverview.findings_count}
            </span>
          )}
        </button>

        <button
          onClick={() => setActiveTab("policy")}
          className={`py-2 text-xs font-medium border-b-2 transition flex items-center gap-2 ${
            activeTab === "policy"
              ? "border-[#4CAF74] text-[#F5F5F5]"
              : "border-transparent text-[#949494] hover:text-[#D4D4D4]"
          }`}
        >
          <Sliders className="h-3.5 w-3.5" />
          Policy Guardrails & Risk Tiers
        </button>
      </div>

      {message && (
        <div className="bg-[#262626] border-b border-[#303030] px-6 py-2 text-xs text-[#F5F5F5] flex items-center justify-between">
          <span>{message}</span>
          <button onClick={() => setMessage(null)} className="text-[#949494] hover:text-[#F5F5F5]">
            &times;
          </button>
        </div>
      )}

      {/* Main Tab Content */}
      <div className="flex-1 overflow-y-auto p-6 space-y-6 max-w-7xl">
        {activeTab === "findings" ? (
          <>
            {/* Top Posture Banner & Severity Cards */}
            <div className="grid grid-cols-2 md:grid-cols-5 gap-3.5">
              <div className="p-3.5 rounded-xl border border-[#303030] bg-[#202020] flex items-center justify-between">
                <div>
                  <div className="text-[10px] text-[#949494] font-mono uppercase">Critical Risk</div>
                  <div className="text-xl font-bold text-[#EF4444]">{repoOverview?.critical_count ?? 0}</div>
                </div>
                <AlertTriangle className="h-5 w-5 text-[#EF4444]" />
              </div>

              <div className="p-3.5 rounded-xl border border-[#303030] bg-[#202020] flex items-center justify-between">
                <div>
                  <div className="text-[10px] text-[#949494] font-mono uppercase">High Risk</div>
                  <div className="text-xl font-bold text-[#F97316]">{repoOverview?.high_count ?? 0}</div>
                </div>
                <Flame className="h-5 w-5 text-[#F97316]" />
              </div>

              <div className="p-3.5 rounded-xl border border-[#303030] bg-[#202020] flex items-center justify-between">
                <div>
                  <div className="text-[10px] text-[#949494] font-mono uppercase">Medium Risk</div>
                  <div className="text-xl font-bold text-[#EAB308]">{repoOverview?.medium_count ?? 0}</div>
                </div>
                <Info className="h-5 w-5 text-[#EAB308]" />
              </div>

              <div className="p-3.5 rounded-xl border border-[#303030] bg-[#202020] flex items-center justify-between">
                <div>
                  <div className="text-[10px] text-[#949494] font-mono uppercase">Low / Info</div>
                  <div className="text-xl font-bold text-[#3B82F6]">{repoOverview?.low_count ?? 0}</div>
                </div>
                <ShieldCheck className="h-5 w-5 text-[#3B82F6]" />
              </div>

              <div className="p-3.5 rounded-xl border border-[#303030] bg-[#202020] flex flex-col justify-center">
                <div className="text-[10px] text-[#949494] font-mono uppercase">Last Scanned SHA</div>
                <div className="text-xs font-mono font-semibold text-[#4CAF74] truncate">
                  {repoOverview?.last_scanned_sha ? `commit ${repoOverview.last_scanned_sha}` : "No scan yet"}
                </div>
                <div className="text-[9px] text-[#737373] mt-0.5">
                  {repoOverview?.last_scanned_at ? new Date(repoOverview.last_scanned_at).toLocaleString() : "Never"}
                </div>
              </div>
            </div>

            {/* Filter and Search Bar */}
            <div className="flex flex-wrap items-center justify-between gap-3 bg-[#202020] border border-[#303030] p-3 rounded-xl">
              <div className="flex items-center gap-2 flex-1 min-w-[240px]">
                <Search className="h-3.5 w-3.5 text-[#737373]" />
                <input
                  type="text"
                  placeholder="Search vulnerabilities by title, file path, CVE, CWE..."
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  className="bg-transparent border-none text-xs text-[#F5F5F5] outline-none w-full placeholder-[#737373]"
                />
              </div>

              <div className="flex items-center gap-2">
                <select
                  value={categoryFilter}
                  onChange={(e) => setCategoryFilter(e.target.value)}
                  className="rounded-lg border border-[#303030] bg-[#262626] px-2 py-1 text-xs text-[#D4D4D4] outline-none"
                >
                  <option value="all">All Categories</option>
                  <option value="sast">SAST (Code)</option>
                  <option value="sca">SCA (Dependencies)</option>
                  <option value="secret">Secrets & Keys</option>
                  <option value="workflow">CI/CD Workflows</option>
                </select>

                <select
                  value={severityFilter}
                  onChange={(e) => setSeverityFilter(e.target.value)}
                  className="rounded-lg border border-[#303030] bg-[#262626] px-2 py-1 text-xs text-[#D4D4D4] outline-none"
                >
                  <option value="all">All Severities</option>
                  <option value="critical">Critical</option>
                  <option value="high">High</option>
                  <option value="medium">Medium</option>
                  <option value="low">Low</option>
                </select>

                <select
                  value={statusFilter}
                  onChange={(e) => setStatusFilter(e.target.value)}
                  className="rounded-lg border border-[#303030] bg-[#262626] px-2 py-1 text-xs text-[#D4D4D4] outline-none"
                >
                  <option value="open">Open Findings</option>
                  <option value="investigating">Investigating</option>
                  <option value="resolved">Resolved</option>
                  <option value="dismissed">Dismissed</option>
                  <option value="all">All Statuses</option>
                </select>
              </div>
            </div>

            {/* Findings Table */}
            <div className="rounded-xl border border-[#303030] bg-[#202020] overflow-hidden">
              <div className="px-4 py-3 border-b border-[#303030] flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <ShieldAlert className="h-4 w-4 text-[#4CAF74]" />
                  <span className="text-xs font-semibold text-[#F5F5F5]">Vulnerability Findings</span>
                  <span className="text-[10px] text-[#737373]">({findings.length} findings)</span>
                </div>
              </div>

              {findings.length === 0 ? (
                <div className="p-12 text-center text-[#737373] text-xs">
                  {selectedRepo === "default"
                    ? "Select an enrolled repository above to inspect vulnerability intelligence."
                    : "No security vulnerabilities found matching the active filters. Repository is clean!"}
                </div>
              ) : (
                <div className="divide-y divide-[#2B2B2B]">
                  {findings.map((f) => (
                    <div
                      key={f.id}
                      onClick={() => handleSelectFinding(f)}
                      className={`p-3.5 flex items-center justify-between hover:bg-[#252525] cursor-pointer transition ${
                        selectedFinding?.id === f.id ? "bg-[#252525] border-l-2 border-[#4CAF74]" : ""
                      }`}
                    >
                      <div className="flex items-start gap-3 min-w-0">
                        <div className="mt-0.5">{severityBadge(f.severity)}</div>
                        <div className="min-w-0">
                          <div className="flex items-center gap-2">
                            <span className="text-xs font-semibold text-[#F5F5F5] truncate">{f.title}</span>
                            {categoryBadge(f.category)}
                            {f.cve && <span className="text-[10px] font-mono text-[#38BDF8]">{f.cve}</span>}
                            {f.cwe && <span className="text-[10px] font-mono text-[#A78BFA]">{f.cwe}</span>}
                          </div>
                          <div className="text-[11px] text-[#949494] font-mono mt-0.5 truncate">
                            {f.file_path}
                            {f.line_start ? `:${f.line_start}` : ""} &bull; Scanner: {f.scanner}
                          </div>
                        </div>
                      </div>

                      <div className="flex items-center gap-3 shrink-0">
                        <span className={`px-2 py-0.5 rounded text-[10px] capitalize font-mono ${
                          f.status === "open" ? "text-[#EF4444] bg-[#EF4444]/10" : "text-[#4CAF74] bg-[#4CAF74]/10"
                        }`}>
                          {f.status}
                        </span>
                        <button
                          onClick={(e) => {
                            e.stopPropagation();
                            handleRemediate(f);
                          }}
                          className="px-2.5 py-1 rounded bg-[#2D2D2D] hover:bg-[#383838] text-[11px] font-medium text-[#F5F5F5] border border-[#3B3B3B] transition"
                        >
                          Remediate
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Scan History Section */}
            <div className="rounded-xl border border-[#303030] bg-[#202020] p-4 space-y-3">
              <div className="flex items-center gap-2 text-xs font-semibold text-[#F5F5F5]">
                <History className="h-4 w-4 text-[#4CAF74]" />
                Recent Security Scan Executions
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs font-mono">
                  <thead>
                    <tr className="border-b border-[#303030] text-[#737373]">
                      <th className="pb-2 font-normal">Commit SHA</th>
                      <th className="pb-2 font-normal">Branch</th>
                      <th className="pb-2 font-normal">Scan Type</th>
                      <th className="pb-2 font-normal">Status</th>
                      <th className="pb-2 font-normal">Findings</th>
                      <th className="pb-2 font-normal">Duration</th>
                      <th className="pb-2 font-normal">Executed At</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#2B2B2B]">
                    {scans.slice(0, 5).map((s) => (
                      <tr key={s.id} className="text-[#C7C7C7]">
                        <td className="py-2 text-[#4CAF74]">{s.commit_sha.slice(0, 7) || "Pending"}</td>
                        <td className="py-2">{s.branch}</td>
                        <td className="py-2 uppercase text-[10px]">{s.scan_type}</td>
                        <td className="py-2">
                          <span className={`px-1.5 py-0.5 rounded text-[10px] ${
                            s.status === "completed" ? "text-[#4CAF74] bg-[#4CAF74]/10" : "text-[#EF4444] bg-[#EF4444]/10"
                          }`}>
                            {s.status}
                          </span>
                          {s.error_message && <div className="mt-1 max-w-sm text-xs text-amber-300">{s.error_message}</div>}
                        </td>
                        <td className="py-2">{["completed", "partial"].includes(s.status) ? `${s.findings_count} (${s.critical_count} critical)` : "—"}</td>
                        <td className="py-2">{s.duration_seconds}s</td>
                        <td className="py-2 text-[#737373]">{new Date(s.created_at).toLocaleString()}</td>
                      </tr>
                    ))}
                    {scans.length === 0 && (
                      <tr>
                        <td colSpan={7} className="py-4 text-center text-[#737373]">No previous scans recorded.</td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          </>
        ) : (
          /* Tab 2: Policy Guardrails & Risk Tiers */
          <div className="space-y-6">
            <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
              <div className="p-3.5 rounded-xl border border-[#303030] bg-[#202020] flex items-center gap-3">
                <ShieldCheck className="h-5 w-5 text-[#4CAF74] shrink-0" />
                <div>
                  <div className="text-xs font-semibold text-[#F5F5F5]">Secret Redaction</div>
                  <div className="text-[10px] text-[#949494] font-mono">Active (Zero Raw Token Leak)</div>
                </div>
              </div>

              <div className="p-3.5 rounded-xl border border-[#303030] bg-[#202020] flex items-center gap-3">
                <Lock className="h-5 w-5 text-[#4CAF74] shrink-0" />
                <div>
                  <div className="text-xs font-semibold text-[#F5F5F5]">Human Approval Gate</div>
                  <div className="text-[10px] text-[#949494] font-mono">Strict (PR & Branch Write)</div>
                </div>
              </div>

              <div className="p-3.5 rounded-xl border border-[#303030] bg-[#202020] flex items-center gap-3">
                <GitBranch className="h-5 w-5 text-[#4CAF74] shrink-0" />
                <div>
                  <div className="text-xs font-semibold text-[#F5F5F5]">Protected Branches</div>
                  <div className="text-[10px] text-[#949494] font-mono">{policy.protected_branches.join(", ")}</div>
                </div>
              </div>

              <div className="p-3.5 rounded-xl border border-[#303030] bg-[#202020] flex items-center gap-3">
                <Sliders className="h-5 w-5 text-[#4CAF74] shrink-0" />
                <div>
                  <div className="text-xs font-semibold text-[#F5F5F5]">Deterministic Limits</div>
                  <div className="text-[10px] text-[#949494] font-mono">{policy.max_tool_calls} Tool Calls &bull; ${policy.max_model_cost_usd}</div>
                </div>
              </div>
            </div>

            <div className="rounded-xl border border-[#303030] bg-[#202020] p-5 space-y-4">
              <h2 className="text-sm font-semibold text-[#F5F5F5]">Autonomous Workflow Approvals</h2>
              <label className="flex items-start gap-2 text-xs text-[#D4D4D4] cursor-pointer">
                <input
                  type="checkbox"
                  checked={policy.enabled}
                  onChange={(e) => setPolicy({ ...policy, enabled: e.target.checked })}
                  className="mt-0.5 rounded border-[#404040] bg-[#262626] text-[#4CAF74]"
                />
                <span>
                  Allow ORION to run the workflows below on this repository
                  <span className="block text-[11px] text-[#949494]">
                    Required before any repair. While this is off, ORION refuses to start repairs even if
                    the repository&apos;s automation toggles are on. Save the policy after changing it.
                  </span>
                </span>
              </label>
              <div className="grid grid-cols-2 md:grid-cols-4 gap-3 text-xs">
                {["CI_REPAIR", "ISSUE_TO_PR", "PR_REVIEW", "DEPENDENCY_UPDATE", "SECURITY_REMEDIATION"].map((wf) => (
                  <label key={wf} className="flex items-center gap-2 text-[#D4D4D4] cursor-pointer">
                    <input
                      type="checkbox"
                      checked={policy.allowed_workflows.includes(wf)}
                      onChange={(e) => {
                        const updated = e.target.checked
                          ? [...policy.allowed_workflows, wf]
                          : policy.allowed_workflows.filter((w) => w !== wf);
                        setPolicy({ ...policy, allowed_workflows: updated });
                      }}
                      className="rounded border-[#404040] bg-[#262626] text-[#4CAF74]"
                    />
                    <span className="font-mono text-[11px]">{wf}</span>
                  </label>
                ))}
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div className="rounded-xl border border-[#303030] bg-[#202020] p-5 space-y-3">
                <h3 className="text-xs font-semibold text-[#F5F5F5]">Safety Boundaries</h3>
                <div className="space-y-2 text-xs">
                  <div>
                    <label className="text-[11px] text-[#949494]">Max Tool Executions Per Task</label>
                    <input
                      type="number"
                      value={policy.max_tool_calls}
                      onChange={(e) => setPolicy({ ...policy, max_tool_calls: parseInt(e.target.value) || 0 })}
                      className="w-full mt-1 rounded bg-[#262626] border border-[#383838] px-2.5 py-1 text-xs text-[#F5F5F5]"
                    />
                  </div>
                  <div>
                    <label className="text-[11px] text-[#949494]">Max Model Budget (USD)</label>
                    <input
                      type="number"
                      step="0.5"
                      value={policy.max_model_cost_usd}
                      onChange={(e) => setPolicy({ ...policy, max_model_cost_usd: parseFloat(e.target.value) || 0 })}
                      className="w-full mt-1 rounded bg-[#262626] border border-[#383838] px-2.5 py-1 text-xs text-[#F5F5F5]"
                    />
                  </div>
                </div>
              </div>

              <div className="rounded-xl border border-[#303030] bg-[#202020] p-5 space-y-3">
                <h3 className="text-xs font-semibold text-[#F5F5F5]">Prohibited Path Patterns</h3>
                <div className="text-xs space-y-2">
                  <div className="text-[11px] text-[#949494]">Files ORION AI will never read or modify:</div>
                  <div className="font-mono text-[11px] bg-[#181818] p-2.5 rounded border border-[#2B2B2B] text-[#EF4444] space-y-1">
                    {policy.prohibited_paths.map((p) => (
                      <div key={p}>&bull; {p}</div>
                    ))}
                  </div>
                </div>
              </div>
            </div>
          </div>
        )}
      </div>

      {/* Finding Detail & Remediation Drawer */}
      {selectedFinding && (
        <div className="fixed inset-y-0 right-0 w-full max-w-xl bg-[#1C1C1C] border-l border-[#303030] shadow-2xl z-50 flex flex-col">
          <div className="p-4 border-b border-[#303030] flex items-center justify-between bg-[#222222]">
            <div className="flex items-center gap-2">
              {severityBadge(selectedFinding.severity)}
              <span className="text-xs font-bold text-[#F5F5F5] truncate max-w-[340px]">
                {selectedFinding.title}
              </span>
            </div>
            <button
              onClick={() => {
                setSelectedFinding(null);
                setRemediationProposal(null);
              }}
              className="text-[#737373] hover:text-[#F5F5F5]"
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          <div className="flex-1 overflow-y-auto p-5 space-y-5 text-xs">
            {/* Meta tags */}
            <div className="flex flex-wrap items-center gap-2 font-mono text-[10px]">
              {categoryBadge(selectedFinding.category)}
              {selectedFinding.cve && <span className="px-2 py-0.5 rounded bg-[#38BDF8]/10 text-[#38BDF8] border border-[#38BDF8]/30">{selectedFinding.cve}</span>}
              {selectedFinding.cwe && <span className="px-2 py-0.5 rounded bg-[#A78BFA]/10 text-[#A78BFA] border border-[#A78BFA]/30">{selectedFinding.cwe}</span>}
              <span className="text-[#737373]">Scanner: {selectedFinding.scanner}</span>
            </div>

            {/* Location */}
            <div>
              <div className="text-[11px] font-semibold text-[#A3A3A3] uppercase font-mono">Affected File & Line</div>
              <div className="font-mono text-xs text-[#F5F5F5] mt-1 bg-[#242424] p-2 rounded border border-[#333333]">
                {selectedFinding.file_path}
                {selectedFinding.line_start ? `:${selectedFinding.line_start}` : ""}
              </div>
            </div>

            {/* Description */}
            <div>
              <div className="text-[11px] font-semibold text-[#A3A3A3] uppercase font-mono">Vulnerability Description</div>
              <p className="text-xs text-[#D4D4D4] mt-1 leading-relaxed">{selectedFinding.description}</p>
            </div>

            {/* Sanitized Evidence */}
            {selectedFinding.sanitized_evidence && (
              <div>
                <div className="text-[11px] font-semibold text-[#A3A3A3] uppercase font-mono">Sanitized Evidence</div>
                <div className="font-mono text-[11px] text-[#EF4444] mt-1 bg-[#181818] p-2.5 rounded border border-[#2B2B2B] overflow-x-auto whitespace-pre-wrap">
                  {selectedFinding.sanitized_evidence}
                </div>
              </div>
            )}

            {/* AI Explanation */}
            {selectedFinding.ai_explanation && (
              <div className="bg-[#242424] border border-[#383838] p-3.5 rounded-xl space-y-1.5">
                <div className="text-[11px] font-semibold text-[#4CAF74] uppercase font-mono">AI Root Cause Analysis</div>
                <p className="text-xs text-[#E5E5E5] leading-relaxed">{selectedFinding.ai_explanation}</p>
              </div>
            )}

            {/* Remediation Guidance */}
            <div>
              <div className="text-[11px] font-semibold text-[#A3A3A3] uppercase font-mono">Remediation Guidance</div>
              <p className="text-xs text-[#D4D4D4] mt-1 whitespace-pre-line leading-relaxed">{selectedFinding.remediation_guidance}</p>
            </div>

            {/* Candidate Patch Preview */}
            {remediationError && (
              <div className="rounded-xl border border-[#EF4444]/40 bg-[#EF4444]/10 p-3 text-xs text-[#FCA5A5]">
                {remediationError}
              </div>
            )}
            {remediationProposal && remediationProposal.finding_id === selectedFinding.id ? (
              <div className="space-y-3 bg-[#202020] border border-[#383838] p-3.5 rounded-xl">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-[#4CAF74]">Security repair</span>
                  <span className="text-[10px] font-mono">{remediationProposal.status}</span>
                </div>
                {remediationProposal.error && <p className="text-xs text-[#FCA5A5]">{remediationProposal.error}</p>}
                {remediationProposal.candidate_patch && <pre className="whitespace-pre-wrap overflow-auto">{remediationProposal.candidate_patch}</pre>}
                {remediationProposal.approval_id && (
                  <div className="space-y-2">
                    <p className="text-xs text-[#4CAF74]">The verified patch is ready in Approvals for draft PR publication.</p>
                    <Link
                      href="/mission-control?tab=approvals"
                      className="inline-flex items-center gap-1.5 rounded-lg bg-[#4CAF74] px-3 py-1.5 text-xs font-semibold text-[#171717] hover:bg-[#439C66] transition"
                    >
                      Review & Approve Draft PR
                    </Link>
                  </div>
                )}
                <div className="flex flex-wrap items-center gap-2 pt-1">
                  <button
                    disabled={remediating}
                    onClick={() => handleRemediate(selectedFinding)}
                    className="rounded-lg border border-[#383838] bg-[#262626] px-2.5 py-1 text-[11px] text-[#D4D4D4] hover:bg-[#333333] transition disabled:opacity-40"
                  >
                    {remediating ? "Refreshing..." : "Refresh repair status"}
                  </button>
                  {!remediationProposal.verification_passed && ["FAILED", "BLOCKED"].includes(remediationProposal.status) && (
                    <button
                      disabled={remediating}
                      onClick={() => handleRemediate(selectedFinding, remediationProposal.run_id)}
                      className="rounded-lg bg-[#4CAF74] px-2.5 py-1 text-[11px] font-semibold text-[#171717] hover:bg-[#439C66] transition disabled:opacity-40"
                    >
                      Retry repair
                    </button>
                  )}
                </div>
              </div>
            ) : (
              <button
                onClick={() => handleRemediate(selectedFinding)}
                disabled={remediating}
                className="w-full py-2 rounded-lg bg-[#4CAF74] text-[#171717] font-semibold text-xs hover:bg-[#439C66] transition disabled:opacity-40"
              >
                {remediating ? "Requesting repair..." : "Prepare verified repair"}
              </button>
            )}

            {/* Status triage actions */}
            <div className="pt-2 border-t border-[#303030] flex items-center justify-between">
              <span className="text-[11px] text-[#737373]">Triage Status:</span>
              <div className="flex items-center gap-1.5">
                <button
                  onClick={() => handleStatusChange(selectedFinding.id, "investigating")}
                  className="px-2 py-1 rounded bg-[#262626] hover:bg-[#333333] text-[10px] text-[#D4D4D4]"
                >
                  Investigating
                </button>
                <button
                  onClick={() => handleStatusChange(selectedFinding.id, "dismissed")}
                  className="px-2 py-1 rounded bg-[#262626] hover:bg-[#333333] text-[10px] text-[#D4D4D4]"
                >
                  Dismiss
                </button>
                <button
                  onClick={() => handleStatusChange(selectedFinding.id, "false_positive")}
                  className="px-2 py-1 rounded bg-[#262626] hover:bg-[#333333] text-[10px] text-[#D4D4D4]"
                >
                  False Positive
                </button>
                <button
                  onClick={() => handleStatusChange(selectedFinding.id, "resolved")}
                  className="px-2 py-1 rounded bg-[#4CAF74]/20 hover:bg-[#4CAF74]/30 text-[10px] text-[#4CAF74]"
                >
                  Mark Resolved
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Continuous Monitoring Settings Modal */}
      {showMonitoringModal && (
        <div className="fixed inset-0 bg-black/60 backdrop-blur-sm z-50 flex items-center justify-center p-4">
          <div className="bg-[#202020] border border-[#303030] rounded-xl max-w-md w-full p-5 space-y-4 shadow-2xl">
            <div className="flex items-center justify-between border-b border-[#303030] pb-3">
              <div className="flex items-center gap-2">
                <Settings className="h-4 w-4 text-[#4CAF74]" />
                <h3 className="text-xs font-semibold text-[#F5F5F5]">Continuous Monitoring Configuration</h3>
              </div>
              <button onClick={() => setShowMonitoringModal(false)} className="text-[#737373] hover:text-[#F5F5F5]">
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="space-y-3.5 text-xs">
              <label className="flex items-center gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={monitoringEnabled}
                  onChange={(e) => setMonitoringEnabled(e.target.checked)}
                  className="rounded border-[#404040] bg-[#262626] text-[#4CAF74]"
                />
                <span className="font-semibold text-[#F5F5F5]">Enable Event-Driven Continuous Monitoring</span>
              </label>

              <label className="flex items-center gap-2">
                <input type="checkbox" checked={autoRepair} disabled={!monitoringEnabled}
                  onChange={(e) => setAutoRepair(e.target.checked)} />
                Prepare verified repairs for high and critical findings
              </label>
              {autoRepair && monitoringEnabled && (
                <div role="status">
                  <p>{monitorHealth?.repair_runner_message ?? "Waiting for a recent repair worker report."}</p>
                  {monitorHealth?.github_writes_enabled === false && <p>GitHub writes are disabled on the reporting worker. Approved draft PRs require writes to be enabled.</p>}
                </div>
              )}

              <div>
                <label className="text-[11px] text-[#949494]">Scan Trigger / Frequency</label>
                <select
                  value={scanFrequency}
                  onChange={(e) => setScanFrequency(e.target.value)}
                  className="w-full mt-1 rounded bg-[#262626] border border-[#383838] px-2.5 py-1 text-xs text-[#F5F5F5] outline-none"
                >
                  <option value="push">Scan on Git push</option>
                  <option value="hourly">Hourly scheduled scan</option>
                  <option value="daily">Daily Scheduled Full Scan</option>
                  <option value="weekly">Weekly Full Audit</option>
                </select>
              </div>

              <div>
                <label className="text-[11px] text-[#949494]">Monitored Branches (comma separated)</label>
                <input
                  type="text"
                  value={monitoredBranches}
                  onChange={(e) => setMonitoredBranches(e.target.value)}
                  placeholder="main, release/1.0"
                  className="w-full mt-1 rounded bg-[#262626] border border-[#383838] px-2.5 py-1 text-xs text-[#F5F5F5] outline-none font-mono"
                />
              </div>

              <div>
                <label className="text-[11px] text-[#949494]">Active Security Scanners</label>
                <div className="grid grid-cols-2 gap-2 mt-1">
                  {[
                    { id: "sast", label: "SAST (Code Analysis)" },
                    { id: "sca", label: "SCA (Dependencies)" },
                    { id: "secrets", label: "Secret Detection" },
                    { id: "workflows", label: "CI/CD Workflows" },
                  ].map((s) => (
                    <label key={s.id} className="flex items-center gap-1.5 cursor-pointer text-[#C7C7C7]">
                      <input
                        type="checkbox"
                        checked={activeScanners.includes(s.id)}
                        onChange={(e) => {
                          const updated = e.target.checked
                            ? [...activeScanners, s.id]
                            : activeScanners.filter((id) => id !== s.id);
                          setActiveScanners(updated);
                        }}
                        className="rounded border-[#404040] bg-[#262626] text-[#4CAF74]"
                      />
                      <span className="text-[11px]">{s.label}</span>
                    </label>
                  ))}
                </div>
              </div>
            </div>

            <div className="pt-3 border-t border-[#303030] flex items-center justify-end gap-2">
              <button
                onClick={() => setShowMonitoringModal(false)}
                className="px-3 py-1 rounded bg-[#262626] text-xs text-[#C7C7C7] hover:bg-[#303030]"
              >
                Cancel
              </button>
              <button
                onClick={handleSaveMonitoring}
                disabled={saving}
                className="px-3 py-1 rounded bg-[#4CAF74] text-xs font-semibold text-[#171717] hover:bg-[#439C66]"
              >
                {saving ? "Saving..." : "Save Settings"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
