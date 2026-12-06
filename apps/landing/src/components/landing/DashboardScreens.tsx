"use client";

import React, { useState } from "react";
import {
  Activity,
  AlertTriangle,
  Check,
  CheckCircle2,
  CheckSquare,
  ChevronDown,
  Clock,
  ExternalLink,
  Flame,
  Info,
  KeyRound,
  LogOut,
  Play,
  RefreshCw,
  RotateCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  SlidersHorizontal,
  Terminal,
  Trash2,
  User,
} from "lucide-react";

export interface ColorTheme {
  id: string;
  name: string;
  hex: string;
  hoverHex: string;
  bgTint: string;
  borderTint: string;
  onAccentHex: string;
}

interface ScreenProps {
  themeColor: ColorTheme;
  compact?: boolean;
}

/* ============================================================================
 * 1. SECURITY COMMAND CENTER (Recreated from D:\Downloads\Secure.png)
 * ========================================================================== */
export function SecurityCommandCenterView({ themeColor, compact = false }: ScreenProps) {
  const [activeTab, setActiveTab] = useState<"scans" | "guardrails">("scans");
  const [scanning, setScanning] = useState(false);
  const [remediatedIds, setRemediatedIds] = useState<string[]>([]);

  const handleScanNow = () => {
    setScanning(true);
    window.setTimeout(() => setScanning(false), 1200);
  };

  const toggleRemediate = (id: string) => {
    setRemediatedIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]
    );
  };

  const findings = [
    {
      id: "cross-spawn",
      severity: "CRITICAL",
      title: "npm audit: cross-spawn (critical)",
      category: "SCA",
      cwe: "CWE-1395",
      path: "apps/web/package-lock.json",
      scanner: "npm-audit",
    },
    {
      id: "vitest-mocker",
      severity: "MEDIUM",
      title: "npm audit: @vitest/mocker (medium)",
      category: "SCA",
      cwe: "CWE-1395",
      path: "apps/desktop/package-lock.json",
      scanner: "npm-audit",
    },
    {
      id: "ssrf-heuristic",
      severity: "MEDIUM",
      title: "Potential Server-Side Request Forgery (SSRF) or Unbounded Request",
      category: "SAST",
      cwe: "CWE-918",
      path: "tests/integration/test_security_monitoring.py:223",
      scanner: "native-heuristic",
    },
  ];

  const visibleFindings = compact ? findings.slice(0, 2) : findings;

  return (
    <div className="flex flex-col h-full text-left select-none">
      {/* Top Header */}
      <div
        className={`border-b border-[#22242A] flex flex-wrap items-center justify-between gap-2.5 ${
          compact ? "px-3.5 py-2.5" : "px-4 sm:px-5 py-3"
        }`}
      >
        <div className="min-w-0">
          <h4 className={`${compact ? "text-[13px]" : "text-sm"} font-semibold text-white tracking-tight truncate`}>
            Security Command Center
          </h4>
          <p className="text-[10.5px] text-[#8E929B] truncate">
            Continuous event-driven monitoring, SAST, SCA, secret defense &amp; guardrails
          </p>
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          <div className="hidden sm:flex items-center gap-2 rounded-lg bg-[#16181D] border border-[#272A32] px-2.5 py-1 text-[10.5px] text-[#D1D5DB]">
            <span>8ernity/ORION</span>
            <ChevronDown className="w-3 h-3 text-[#8E929B]" />
          </div>
          {!compact && (
            <div className="hidden md:flex items-center gap-1.5 rounded-lg bg-[#16181D] border border-[#272A32] px-2.5 py-1 text-[10.5px] text-[#D1D5DB]">
              <ShieldCheck className="w-3 h-3" style={{ color: themeColor.hex }} />
              <span>Monitoring: Enrolled</span>
            </div>
          )}
          <button
            type="button"
            onClick={handleScanNow}
            style={{ backgroundColor: themeColor.hex, color: themeColor.onAccentHex }}
            className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-[10.5px] font-semibold transition hover:opacity-90 active:scale-[0.98] cursor-pointer"
          >
            <Play className={`w-3 h-3 ${scanning ? "animate-pulse" : ""}`} />
            <span>{scanning ? "Scanning..." : "Scan Now"}</span>
          </button>
        </div>
      </div>

      {/* Sub-navigation tabs */}
      <div className={`border-b border-[#22242A] flex items-center gap-4 ${compact ? "px-3.5" : "px-4 sm:px-5"}`}>
        <button
          type="button"
          onClick={() => setActiveTab("scans")}
          style={activeTab === "scans" ? { borderBottomColor: themeColor.hex } : undefined}
          className={`flex items-center gap-1.5 py-2 text-[11px] font-medium border-b-2 transition cursor-pointer ${
            activeTab === "scans"
              ? "text-white"
              : "border-transparent text-[#8E929B] hover:text-white"
          }`}
        >
          <ShieldAlert className="w-3.5 h-3.5" style={activeTab === "scans" ? { color: themeColor.hex } : undefined} />
          <span>Vulnerability Intelligence &amp; Scans</span>
          <span className="rounded-full bg-[#3A1619] border border-[#6E262B] px-1.5 py-0.2 text-[9.5px] font-semibold text-[#F87171]">
            {3 - remediatedIds.length}
          </span>
        </button>

        <button
          type="button"
          onClick={() => setActiveTab("guardrails")}
          style={activeTab === "guardrails" ? { borderBottomColor: themeColor.hex } : undefined}
          className={`flex items-center gap-1.5 py-2 text-[11px] font-medium border-b-2 transition cursor-pointer ${
            activeTab === "guardrails"
              ? "text-white"
              : "border-transparent text-[#8E929B] hover:text-white"
          }`}
        >
          <SlidersHorizontal className="w-3.5 h-3.5" />
          <span className="hidden sm:inline">Policy Guardrails &amp; Risk Tiers</span>
          <span className="sm:hidden">Policy Guardrails</span>
        </button>
      </div>

      {/* Main Content */}
      <div className={`${compact ? "p-3.5 space-y-2.5" : "p-4 sm:p-5 space-y-3.5"} flex-1 overflow-hidden`}>
        {activeTab === "scans" ? (
          <>
            {/* 5 KPI Risk Cards */}
            <div className={`grid gap-2 ${compact ? "grid-cols-3 sm:grid-cols-5" : "grid-cols-2 sm:grid-cols-5"}`}>
              <div className="rounded-xl border border-[#24262D] bg-[#14161A] p-2.5 flex items-center justify-between">
                <div>
                  <div className="text-[9px] tracking-wider font-medium text-[#8E929B]">CRITICAL RISK</div>
                  <div className="text-base font-bold text-[#F87171] mt-0.5 tabular-nums">
                    {remediatedIds.includes("cross-spawn") ? 0 : 1}
                  </div>
                </div>
                <AlertTriangle className="w-3.5 h-3.5 text-[#F87171]" />
              </div>

              <div className="rounded-xl border border-[#24262D] bg-[#14161A] p-2.5 flex items-center justify-between">
                <div>
                  <div className="text-[9px] tracking-wider font-medium text-[#8E929B]">HIGH RISK</div>
                  <div className="text-base font-bold text-[#FB923C] mt-0.5 tabular-nums">0</div>
                </div>
                <Flame className="w-3.5 h-3.5 text-[#FB923C]" />
              </div>

              <div className="rounded-xl border border-[#24262D] bg-[#14161A] p-2.5 flex items-center justify-between">
                <div>
                  <div className="text-[9px] tracking-wider font-medium text-[#8E929B]">MEDIUM RISK</div>
                  <div className="text-base font-bold text-[#FBBF24] mt-0.5 tabular-nums">
                    {2 - remediatedIds.filter((id) => id !== "cross-spawn").length}
                  </div>
                </div>
                <Info className="w-3.5 h-3.5 text-[#FBBF24]" />
              </div>

              {!compact && (
                <div className="rounded-xl border border-[#24262D] bg-[#14161A] p-2.5 flex items-center justify-between">
                  <div>
                    <div className="text-[9px] tracking-wider font-medium text-[#8E929B]">LOW / INFO</div>
                    <div className="text-base font-bold text-[#3B82F6] mt-0.5 tabular-nums">0</div>
                  </div>
                  <ShieldCheck className="w-3.5 h-3.5 text-[#3B82F6]" />
                </div>
              )}

              <div
                className={`rounded-xl border border-[#24262D] bg-[#14161A] p-2.5 ${
                  compact ? "col-span-3 sm:col-span-2" : "col-span-2 sm:col-span-1"
                }`}
              >
                <div className="text-[9px] tracking-wider font-medium text-[#8E929B]">LAST SCANNED SHA</div>
                <div className="text-[11px] font-mono font-semibold mt-0.5 truncate" style={{ color: themeColor.hex }}>
                  commit cde6177
                </div>
                <div className="text-[9px] text-[#6B707B] truncate">12/6/2026, 12:17:01 PM</div>
              </div>
            </div>

            {/* Search & Filters (full Hero mode) */}
            {!compact && (
              <div className="flex flex-wrap items-center gap-2 rounded-xl border border-[#22242A] bg-[#131519] px-3 py-2">
                <div className="flex items-center gap-2 flex-1 min-w-[180px] text-[11px] text-[#7B808C]">
                  <Search className="w-3.5 h-3.5 shrink-0" />
                  <span className="truncate">Search vulnerabilities by title, file path, CVE, CWE...</span>
                </div>
                <div className="hidden sm:flex items-center gap-1.5 text-[10.5px] text-[#D1D5DB]">
                  <span className="inline-flex items-center gap-1 rounded-md bg-[#1B1D23] border border-[#2A2D35] px-2 py-0.5">
                    All Categories <ChevronDown className="w-3 h-3 text-[#8E929B]" />
                  </span>
                  <span className="inline-flex items-center gap-1 rounded-md bg-[#1B1D23] border border-[#2A2D35] px-2 py-0.5">
                    All Severities <ChevronDown className="w-3 h-3 text-[#8E929B]" />
                  </span>
                  <span className="inline-flex items-center gap-1 rounded-md bg-[#1B1D23] border border-[#2A2D35] px-2 py-0.5">
                    Open Findings <ChevronDown className="w-3 h-3 text-[#8E929B]" />
                  </span>
                </div>
              </div>
            )}

            {/* Vulnerability Findings List */}
            <div className="rounded-xl border border-[#23252C] bg-[#121418] overflow-hidden">
              <div className="px-3.5 py-2 border-b border-[#22242A] flex items-center justify-between text-[11px]">
                <div className="flex items-center gap-1.5 font-medium text-[#E5E7EB]">
                  <ShieldCheck className="w-3.5 h-3.5" style={{ color: themeColor.hex }} />
                  <span>Vulnerability Findings</span>
                  <span className="text-[#7B808C] font-normal">({findings.length} findings)</span>
                </div>
                {compact && (
                  <span className="text-[10px] font-mono text-[#7B808C]">SAST + SCA</span>
                )}
              </div>

              <div className="divide-y divide-[#1D1F25]">
                {visibleFindings.map((item) => {
                  const remediated = remediatedIds.includes(item.id);
                  const isCritical = item.severity === "CRITICAL";
                  return (
                    <div
                      key={item.id}
                      className="px-3.5 py-2.5 flex items-center justify-between gap-2.5 hover:bg-[#17191E] transition"
                    >
                      <div className="min-w-0 space-y-0.5">
                        <div className="flex items-center gap-1.5 flex-wrap">
                          <span
                            className={`rounded px-1.5 py-0.5 text-[9px] font-bold tracking-wide ${
                              isCritical
                                ? "bg-[#4A181B] text-[#FCA5A5]"
                                : "bg-[#3B2E12] text-[#FCD34D]"
                            }`}
                          >
                            {item.severity}
                          </span>
                          <span className="text-[11px] font-semibold text-[#EDEDED] truncate">
                            {item.title}
                          </span>
                          <span className="rounded bg-[#1E2538] px-1.5 py-0.5 text-[9px] font-mono text-[#93C5FD]">
                            {item.category}
                          </span>
                          {!compact && (
                            <span className="text-[9.5px] font-mono text-[#7E92B8]">{item.cwe}</span>
                          )}
                        </div>
                        <div className="text-[10px] font-mono text-[#8E929B] truncate">
                          {item.path} • Scanner: {item.scanner}
                        </div>
                      </div>

                      <div className="flex items-center gap-1.5 shrink-0">
                        <span
                          style={
                            remediated
                              ? {
                                  backgroundColor: themeColor.bgTint,
                                  borderColor: themeColor.borderTint,
                                  color: themeColor.hex,
                                }
                              : undefined
                          }
                          className={`hidden sm:inline-block rounded px-1.5 py-0.5 text-[9.5px] border ${
                            remediated
                              ? "font-medium"
                              : "bg-[#301618] border-[#522226] text-[#F87171]"
                          }`}
                        >
                          {remediated ? "PR Queued" : "Open"}
                        </span>
                        <button
                          type="button"
                          onClick={() => toggleRemediate(item.id)}
                          style={
                            remediated
                              ? {
                                  backgroundColor: themeColor.bgTint,
                                  borderColor: themeColor.borderTint,
                                  color: themeColor.hex,
                                }
                              : undefined
                          }
                          className={`rounded-md border px-2.5 py-1 text-[10px] font-medium transition cursor-pointer ${
                            remediated
                              ? ""
                              : "bg-[#1C1E24] hover:bg-[#252830] border-[#2E313A] text-[#E5E7EB]"
                          }`}
                        >
                          {remediated ? "Queued ✓" : "Remediate"}
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>

            {/* Recent Security Scan Executions (full Hero mode) */}
            {!compact && (
              <div className="rounded-xl border border-[#23252C] bg-[#121418] px-3.5 py-2.5 space-y-2">
                <div className="flex items-center gap-1.5 text-[11px] font-medium text-[#E5E7EB]">
                  <Clock className="w-3.5 h-3.5" style={{ color: themeColor.hex }} />
                  <span>Recent Security Scan Executions</span>
                </div>
                <div className="grid grid-cols-12 gap-2 text-[10px] font-mono items-center border-t border-[#1E2026] pt-2">
                  <div className="col-span-2 truncate" style={{ color: themeColor.hex }}>
                    Pending
                  </div>
                  <div className="col-span-2 text-[#D1D5DB]">main</div>
                  <div className="col-span-2 text-[#8E929B]">SCHEDULED</div>
                  <div className="col-span-2">
                    <span className="rounded bg-[#341A1D] px-1.5 py-0.5 text-[9.5px] text-[#FCA5A5]">
                      running
                    </span>
                  </div>
                  <div className="col-span-2 text-[#8E929B]">— · 0s</div>
                  <div className="col-span-2 text-[#6B707B] truncate text-right">12/6/2026</div>
                </div>
                <div className="grid grid-cols-12 gap-2 text-[10px] font-mono items-center border-t border-[#1B1D22] pt-2">
                  <div className="col-span-2 truncate" style={{ color: themeColor.hex }}>
                    cde6177
                  </div>
                  <div className="col-span-2 text-[#D1D5DB]">main</div>
                  <div className="col-span-2 text-[#8E929B]">SCHEDULED</div>
                  <div className="col-span-2">
                    <span className="rounded bg-[#352712] px-1.5 py-0.5 text-[9.5px] text-[#FBBF24]">
                      partial
                    </span>
                  </div>
                  <div className="col-span-2 text-[#D1D5DB]">3 (0 crit)</div>
                  <div className="col-span-2 text-[#8E929B] text-right">65.32s</div>
                </div>
              </div>
            )}
          </>
        ) : (
          <div className="rounded-xl border border-[#23252C] bg-[#121418] p-4 space-y-2.5">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-white">Automated Remediation Guardrails</span>
              <span
                style={{
                  backgroundColor: themeColor.bgTint,
                  borderColor: themeColor.borderTint,
                  color: themeColor.hex,
                }}
                className="rounded-full border px-2 py-0.5 text-[10px] font-medium"
              >
                Draft PR Only
              </span>
            </div>
            {[
              { label: "Protected paths", value: ".github/workflows/** locked by policy" },
              { label: "Critical CVE policy", value: "Auto-open Draft PR with lockfile audit" },
              { label: "Secret detection", value: "Block push & revoke credential exposure" },
            ].map((rule) => (
              <div
                key={rule.label}
                className="flex items-center justify-between rounded-lg bg-[#16181D] border border-[#23262E] px-3 py-2 text-[11px]"
              >
                <span className="text-[#8E929B]">{rule.label}</span>
                <span className="font-mono text-[#E5E7EB]">{rule.value}</span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

/* ============================================================================
 * 2. AUTONOMOUS CI MONITOR (Recreated from D:\Downloads\CI.png)
 * ========================================================================== */
export function AutonomousCiMonitorView({ themeColor, compact = false }: ScreenProps) {
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [queuedRuns, setQueuedRuns] = useState<string[]>([]);

  const toggleRepair = (runId: string) => {
    setQueuedRuns((prev) =>
      prev.includes(runId) ? prev.filter((id) => id !== runId) : [...prev, runId]
    );
  };

  const runs = [
    {
      id: "47636263397",
      status: "failure" as const,
      sha: "cde6177",
      time: "12/6/2026, 3:32:13 PM",
    },
    {
      id: "47553710593",
      status: "failure" as const,
      sha: "c905beb",
      time: "12/5/2026, 11:56:22 PM",
    },
    {
      id: "47541963194",
      status: "failure" as const,
      sha: "d5ef631",
      time: "12/5/2026, 9:55:42 PM",
    },
    {
      id: "47294660901",
      status: "success" as const,
      sha: "9becd6b",
      time: "12/4/2026, 1:36:28 PM",
    },
  ];

  const visibleRuns = compact ? runs.slice(0, 3) : runs;

  return (
    <div className="flex flex-col h-full text-left select-none">
      {/* Top Header */}
      <div
        className={`border-b border-[#22242A] flex flex-wrap items-center justify-between gap-2.5 ${
          compact ? "px-3.5 py-2.5" : "px-4 sm:px-5 py-3"
        }`}
      >
        <div className="min-w-0">
          <h4 className={`${compact ? "text-[13px]" : "text-sm"} font-semibold text-white tracking-tight truncate`}>
            Autonomous CI Monitor
          </h4>
          <p className="text-[10.5px] text-[#8E929B] truncate">
            Exact-commit failure intake → isolated repair → verified Draft PR
          </p>
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          <button
            type="button"
            onClick={() => setAutoRefresh(!autoRefresh)}
            className="inline-flex items-center gap-1.5 rounded-lg bg-[#16181D] border border-[#272A32] px-2.5 py-1 text-[10.5px] text-[#D1D5DB] hover:text-white transition cursor-pointer"
          >
            <CheckSquare
              className="w-3 h-3"
              style={{ color: autoRefresh ? themeColor.hex : "#6B707B" }}
            />
            <span>Auto-refresh 15s</span>
          </button>
          {!compact && (
            <button
              type="button"
              className="inline-flex items-center gap-1 rounded-lg bg-[#16181D] border border-[#272A32] px-2.5 py-1 text-[10.5px] text-[#D1D5DB] hover:text-white transition cursor-pointer"
            >
              <RotateCw className="w-3 h-3" />
              <span>Refresh</span>
            </button>
          )}
        </div>
      </div>

      <div className={`${compact ? "p-3.5 space-y-2.5" : "p-4 sm:p-5 space-y-3.5"} flex-1 overflow-hidden`}>
        {/* Repository & Guardrail Policy Bar */}
        <div className="rounded-xl border border-[#24262D] bg-[#14161A] p-2.5 sm:px-3.5 sm:py-2.5 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2.5">
            <Activity className="w-4 h-4 shrink-0" style={{ color: themeColor.hex }} />
            <div>
              <div className="text-[9.5px] text-[#8E929B]">Repository</div>
              <div className="flex items-center gap-2 text-[11px] font-medium text-white">
                <span>8ernity/ORION</span>
                <ChevronDown className="w-3 h-3 text-[#8E929B]" />
              </div>
            </div>
          </div>

          <div className="flex items-center gap-1.5 flex-wrap text-[9.5px] font-medium">
            <span
              style={{
                backgroundColor: themeColor.bgTint,
                borderColor: themeColor.borderTint,
                color: themeColor.hex,
              }}
              className="rounded border px-2 py-0.5"
            >
              Monitoring: ON
            </span>
            <span
              style={{
                backgroundColor: themeColor.bgTint,
                borderColor: themeColor.borderTint,
                color: themeColor.hex,
              }}
              className="rounded border px-2 py-0.5"
            >
              Repair: ON
            </span>
            <span className="rounded border border-[#234375] bg-[#13223D] px-2 py-0.5 text-[#60A5FA]">
              Draft PR: ON
            </span>
            {!compact && (
              <span className="rounded border border-[#2D3038] bg-[#1B1D23] px-2 py-0.5 text-[#D1D5DB]">
                Edit policy
              </span>
            )}
          </div>
        </div>

        {/* 3 KPI Stat Cards */}
        <div className="grid grid-cols-3 gap-2">
          <div className="rounded-xl border border-[#24262D] bg-[#14161A] p-2.5">
            <div className="text-[9px] tracking-wider font-medium text-[#8E929B] truncate">WORKFLOW RUNS</div>
            <div className="text-base font-bold text-white mt-0.5 tabular-nums">20</div>
          </div>
          <div className="rounded-xl border border-[#24262D] bg-[#14161A] p-2.5">
            <div className="text-[9px] tracking-wider font-medium text-[#8E929B] truncate">FAILED / TIMED OUT</div>
            <div className="text-base font-bold text-[#F87171] mt-0.5 tabular-nums">11</div>
          </div>
          <div className="rounded-xl border border-[#24262D] bg-[#14161A] p-2.5">
            <div className="text-[9px] tracking-wider font-medium text-[#8E929B] truncate">ACTIVE REPAIR TASKS</div>
            <div className="text-base font-bold text-[#3B82F6] mt-0.5 tabular-nums">
              {queuedRuns.length}
            </div>
          </div>
        </div>

        {/* Recent GitHub Actions Runs */}
        <div className="space-y-2">
          <div className="flex items-center gap-1.5 text-[10px] font-semibold tracking-wider text-[#D1D5DB]">
            <Terminal className="w-3.5 h-3.5" style={{ color: themeColor.hex }} />
            <span>RECENT GITHUB ACTIONS RUNS</span>
          </div>

          <div className="space-y-1.5">
            {visibleRuns.map((run) => {
              const isFailure = run.status === "failure";
              const isRepairQueued = queuedRuns.includes(run.id);
              return (
                <div
                  key={run.id}
                  className="rounded-xl border border-[#23252C] bg-[#131519] px-3 py-2 flex items-center justify-between gap-2 hover:border-[#323640] transition"
                >
                  <div className="min-w-0 space-y-0.5">
                    <div className="flex items-center gap-1.5">
                      <span className="text-[11px] font-semibold text-white">CI</span>
                      <span
                        style={
                          !isFailure
                            ? {
                                backgroundColor: themeColor.bgTint,
                                color: themeColor.hex,
                              }
                            : undefined
                        }
                        className={`rounded px-1.5 py-0.5 text-[9px] font-medium ${
                          isFailure ? "bg-[#45181B] text-[#FCA5A5]" : ""
                        }`}
                      >
                        {run.status}
                      </span>
                      <span className="rounded bg-[#182742] px-1.5 py-0.5 text-[9px] text-[#60A5FA]">
                        GitHub
                      </span>
                    </div>
                    <div className="text-[9.5px] font-mono text-[#8E929B] truncate">
                      SHA {run.sha} · {run.time} · Run #{run.id}
                    </div>
                  </div>

                  <div className="flex items-center gap-1.5 shrink-0">
                    {!compact && (
                      <span className="hidden sm:inline-flex items-center gap-1 rounded-md border border-[#2C2F37] bg-[#1B1D23] px-2 py-1 text-[10px] text-[#D1D5DB]">
                        <ExternalLink className="w-3 h-3 text-[#8E929B]" />
                        <span>Logs</span>
                      </span>
                    )}

                    {isFailure ? (
                      <button
                        type="button"
                        onClick={() => toggleRepair(run.id)}
                        style={
                          isRepairQueued
                            ? {
                                backgroundColor: themeColor.bgTint,
                                borderColor: themeColor.borderTint,
                                color: themeColor.hex,
                              }
                            : {
                                backgroundColor: themeColor.hex,
                                borderColor: themeColor.hex,
                                color: themeColor.onAccentHex,
                              }
                        }
                        className="inline-flex items-center gap-1 rounded-md border px-2.5 py-1 text-[10px] font-semibold transition hover:opacity-90 active:scale-[0.98] cursor-pointer"
                      >
                        <Play className="w-2.5 h-2.5" />
                        <span>{isRepairQueued ? "Repairing..." : "Repair"}</span>
                      </button>
                    ) : (
                      <span className="inline-flex items-center gap-1 rounded-md border border-[#24262D] bg-[#181A1F] px-2.5 py-1 text-[10px] text-[#6B707B]">
                        <ShieldCheck className="w-3 h-3" />
                        <span>No failure</span>
                      </span>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
}

/* ============================================================================
 * 3. INTEGRATIONS & CREDENTIALS (Recreated from D:\Downloads\Integ.png)
 * ========================================================================== */
export function IntegrationsCredentialsView({ themeColor, compact = false }: ScreenProps) {
  const [testedProvider, setTestedProvider] = useState<string | null>(null);

  const providers = [
    {
      name: "Google Gemini",
      protocol: "Native",
      configured: true,
      hint: "Generate an AI Studio API key at aistudio.google.com/apikey.",
      catalogCount: 23,
      models: ["gemini-3.1-flash-lite", "gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-3.7-flash"],
    },
    {
      name: "Mistral AI",
      protocol: "OpenAI-Compat",
      configured: false,
      hint: "Create an API key at console.mistral.ai/api-keys.",
      catalogCount: 3,
      models: ["mistral-large-latest", "codestral-latest", "mistral-small-latest"],
    },
    {
      name: "OpenRouter",
      protocol: "OpenAI-Compat",
      configured: true,
      hint: "Generate an OpenRouter key at openrouter.ai/keys.",
      catalogCount: 429,
      models: ["stealth/tinsel-alpha", "qwen/qwen4-35b-a3b", "minimax/minimax-m4", "~recursive/flint-latest:free"],
    },
    {
      name: "DeepSeek",
      protocol: "OpenAI-Compat",
      configured: false,
      hint: "Create a DeepSeek API key at platform.deepseek.com.",
      catalogCount: 2,
      models: ["deepseek-chat", "deepseek-reasoner"],
    },
    {
      name: "Cohere",
      protocol: "Native",
      configured: false,
      hint: "Create a Cohere API key at dashboard.cohere.com/api-keys.",
      catalogCount: 3,
      models: ["command-a-03-2025", "command-r-plus-08-2024", "command-r7b-12-2024"],
    },
    {
      name: "Together AI",
      protocol: "OpenAI-Compat",
      configured: false,
      hint: "Create an API key at api.together.xyz/settings/api-keys.",
      catalogCount: 3,
      models: ["meta-llama/Llama-3.3-70B-Instruct", "Qwen/Qwen2.5-Coder-32B-Instruct", "deepseek-ai/DeepSeek-V3"],
    },
  ];

  const visibleProviders = compact ? providers.slice(0, 4) : providers;

  return (
    <div className="flex flex-col h-full text-left select-none">
      {/* Top Header */}
      <div
        className={`border-b border-[#22242A] flex flex-wrap items-center justify-between gap-2.5 ${
          compact ? "px-3.5 py-2.5" : "px-4 sm:px-5 py-3"
        }`}
      >
        <div className="min-w-0">
          <h4 className={`${compact ? "text-[13px]" : "text-sm"} font-semibold text-white tracking-tight truncate`}>
            Integrations &amp; Credentials
          </h4>
          <p className="text-[10.5px] text-[#8E929B] truncate">
            AI provider connectivity &amp; GitHub App authentication
          </p>
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          <div className="hidden sm:flex items-center gap-1.5 rounded-lg bg-[#16181D] border border-[#272A32] px-2.5 py-1 text-[10.5px] text-[#D1D5DB]">
            <User className="w-3 h-3" style={{ color: themeColor.hex }} />
            <span>Arpan Biswas</span>
          </div>
          {!compact && (
            <button
              type="button"
              aria-label="Log out"
              className="hidden sm:flex items-center justify-center rounded-lg bg-[#16181D] border border-[#272A32] p-1.5 text-[#8E929B] hover:text-white transition"
            >
              <LogOut className="w-3 h-3" />
            </button>
          )}
          <button
            type="button"
            className="inline-flex items-center gap-1 rounded-lg bg-[#16181D] border border-[#272A32] px-2.5 py-1 text-[10.5px] text-[#D1D5DB] hover:text-white transition cursor-pointer"
          >
            <RefreshCw className="w-3 h-3" style={{ color: themeColor.hex }} />
            <span>Refresh Status</span>
          </button>
        </div>
      </div>

      {/* 2-Column Provider Grid */}
      <div
        className={`grid grid-cols-1 sm:grid-cols-2 gap-2.5 flex-1 overflow-hidden ${
          compact ? "p-3.5" : "p-4 sm:p-5"
        }`}
      >
        {visibleProviders.map((provider) => {
          const isTested = testedProvider === provider.name;
          const visibleModels = compact ? provider.models.slice(0, 2) : provider.models;
          return (
            <div
              key={provider.name}
              style={provider.configured ? { borderColor: themeColor.borderTint } : undefined}
              className="rounded-xl border border-[#23252C] bg-[#131519] p-3 flex flex-col justify-between gap-2 transition-colors"
            >
              <div className="space-y-1.5">
                {/* Title + Protocol + Status */}
                <div className="flex items-center justify-between gap-1.5">
                  <div className="flex items-center gap-1.5 min-w-0">
                    <span className="text-[11.5px] font-semibold text-white truncate">
                      {provider.name}
                    </span>
                    <span className="rounded bg-[#1F2229] border border-[#2D313A] px-1.5 py-0.5 text-[8.5px] text-[#9CA0A8] shrink-0">
                      {provider.protocol}
                    </span>
                  </div>

                  {provider.configured ? (
                    <span
                      style={{
                        backgroundColor: themeColor.bgTint,
                        borderColor: themeColor.borderTint,
                        color: themeColor.hex,
                      }}
                      className="inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[9px] font-medium shrink-0"
                    >
                      <CheckCircle2 className="w-2.5 h-2.5" />
                      <span>Configured</span>
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 rounded-full border border-[#473818] bg-[#241D0F] px-2 py-0.5 text-[9px] font-medium text-[#E5B85C] shrink-0">
                      <AlertTriangle className="w-2.5 h-2.5" />
                      <span>Not Configured</span>
                    </span>
                  )}
                </div>

                {!compact && (
                  <p className="text-[10px] text-[#8E929B] truncate">{provider.hint}</p>
                )}

                {/* Model Catalog Header */}
                <div className="flex items-center justify-between text-[9px] pt-0.5">
                  <span className="font-semibold tracking-wider text-[#8E929B]">
                    MODEL CATALOG ({provider.catalogCount})
                  </span>
                  <span className="inline-flex items-center gap-1 text-[#9CA0A8]">
                    <RefreshCw className="w-2.5 h-2.5" />
                    <span>Discover</span>
                  </span>
                </div>

                {/* Model Chips */}
                <div className="flex flex-wrap gap-1">
                  {visibleModels.map((model) => (
                    <span
                      key={model}
                      className="rounded border border-[#2A2D35] bg-[#191B20] px-1.5 py-0.5 font-mono text-[9px] text-[#D1D5DB] truncate max-w-[140px]"
                    >
                      {model}
                    </span>
                  ))}
                </div>
              </div>

              {/* Key Input + Save + Test */}
              <div className="flex items-center gap-1.5 pt-1">
                <div className="flex-1 min-w-0 flex items-center gap-1.5 rounded-md bg-[#191B20] border border-[#262930] px-2 py-1 text-[9.5px] text-[#7B808C]">
                  <KeyRound className="w-2.5 h-2.5 shrink-0" />
                  <span className="truncate">
                    {provider.configured ? "•••••••••• (replace key)" : "Paste API key..."}
                  </span>
                </div>
                <span className="rounded-md bg-[#1C1E24] border border-[#2A2D36] px-2 py-1 text-[9.5px] text-[#9CA0A8]">
                  Save
                </span>
                <button
                  type="button"
                  onClick={() => setTestedProvider(isTested ? null : provider.name)}
                  style={
                    isTested
                      ? {
                          backgroundColor: themeColor.hex,
                          color: themeColor.onAccentHex,
                        }
                      : undefined
                  }
                  className={`inline-flex items-center gap-0.5 rounded-md px-2 py-1 text-[9.5px] font-semibold transition cursor-pointer ${
                    isTested
                      ? ""
                      : "bg-[#252830] hover:bg-[#2F333D] text-white"
                  }`}
                >
                  {isTested ? <Check className="w-2.5 h-2.5" /> : null}
                  <span>{isTested ? "OK" : "Test"}</span>
                </button>
                {provider.configured && !compact && (
                  <span className="rounded-md bg-[#2A1618] border border-[#492226] p-1 text-[#F87171]">
                    <Trash2 className="w-2.5 h-2.5" />
                  </span>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
