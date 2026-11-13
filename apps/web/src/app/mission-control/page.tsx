"use client";

import React, { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Layers,
  Play,
  RotateCcw,
  Shield,
  ShieldAlert,
  Terminal,
  XCircle,
} from "lucide-react";
import { api } from "../../lib/api-client";
import {
  ApprovalRequest,
  HealthResponse,
  RepoPolicySpec,
  TaskDetail,
  TaskSummary,
} from "../../types/contracts";

function resolveTab(raw: string | null): "tasks" | "approvals" | "policies" | "evidence" {
  if (!raw) return "tasks";
  const r = raw.toLowerCase();
  if (r === "prs" || r === "pr" || r === "approvals") return "approvals";
  if (r === "policy" || r === "policies" || r === "security") return "policies";
  if (r === "evidence" || r === "logs") return "evidence";
  return "tasks";
}

function MissionControlContent() {
  const searchParams = useSearchParams();
  const [activeTab, setActiveTab] = useState<"tasks" | "approvals" | "policies" | "evidence">(
    resolveTab(searchParams.get("tab"))
  );
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [tasks, setTasks] = useState<TaskSummary[]>([]);
  const [approvals, setApprovals] = useState<ApprovalRequest[]>([]);
  const [repos, setRepos] = useState<any[]>([]);
  const [ciRuns, setCiRuns] = useState<any[]>([]);
  const [selectedRepoId, setSelectedRepoId] = useState<string | null>(null);
  const [selectedTask, setSelectedTask] = useState<TaskDetail | null>(null);
  const [liveEvents, setLiveEvents] = useState<string[]>([]);
  const [loading, setLoading] = useState<boolean>(false);
  const [message, setMessage] = useState<string | null>(null);

  // Policy editor state
  const [samplePolicy, setSamplePolicy] = useState<RepoPolicySpec>({
    version: 1,
    enabled: true,
    allowed_workflows: ["CI_REPAIR", "ISSUE_TO_PR", "PR_REVIEW", "DEPENDENCY_UPDATE"],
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

  useEffect(() => {
    loadHealthAndData();
  }, []);

  useEffect(() => {
    const tabParam = searchParams.get("tab");
    if (tabParam) {
      setActiveTab(resolveTab(tabParam));
    }
  }, [searchParams]);

  const loadHealthAndData = async () => {
    try {
      setLoading(true);
      const [h, t, a, rList] = await Promise.all([
        api.getHealth().catch(() => null),
        api.listTasks().catch(() => []),
        api.listApprovals().catch(() => []),
        api.listRepos().catch(() => []),
      ]);
      setHealth(h);
      setTasks(t);
      setApprovals(a);
      setRepos(rList);

      const activeRepoId = selectedRepoId || (rList.length > 0 ? rList[0].id : null);
      if (activeRepoId) {
        setSelectedRepoId(activeRepoId);
        const runs = await api.listRepoCIRuns(activeRepoId).catch(() => []);
        setCiRuns(runs);
      }
    } catch (err: unknown) {
      console.error("Mission Control initial load failed", err);
    } finally {
      setLoading(false);
    }
  };

  const handleTriggerRepair = async (runId: string, headSha: string) => {
    if (!selectedRepoId) return;
    try {
      setLoading(true);
      const newTask = await api.triggerCIRunRepair(selectedRepoId, runId, headSha);
      setMessage(`Enqueued autonomous CI repair task #${newTask.task_id.slice(0, 8)}`);
      await loadHealthAndData();
    } catch (err: any) {
      setMessage(`Failed to start CI repair: ${err?.message || "Error"}`);
    } finally {
      setLoading(false);
    }
  };

  const handleSelectTask = async (taskId: string) => {
    try {
      setLoading(true);
      const detail = await api.getTask(taskId);
      setSelectedTask(detail);
      setLiveEvents([]);

      // Setup SSE live stream
      const sseUrl = api.getTaskEventsUrl(taskId);
      const eventSource = new EventSource(sseUrl);

      eventSource.onmessage = (event) => {
        try {
          const payload = JSON.parse(event.data);
          setLiveEvents((prev) => [...prev, `${payload.event_type || "event"}: ${JSON.stringify(payload)}`]);
        } catch {
          setLiveEvents((prev) => [...prev, event.data]);
        }
      };

      eventSource.onerror = () => {
        eventSource.close();
      };
    } catch (err: unknown) {
      setMessage(`Failed to load task details: ${String(err)}`);
    } finally {
      setLoading(false);
    }
  };

  const handleCancelTask = async (taskId: string) => {
    try {
      setLoading(true);
      await api.cancelTask(taskId);
      setMessage(`Task ${taskId} cancellation requested`);
      await loadHealthAndData();
      if (selectedTask?.task_id === taskId) {
        await handleSelectTask(taskId);
      }
    } catch (err: unknown) {
      setMessage(`Error cancelling task: ${String(err)}`);
    } finally {
      setLoading(false);
    }
  };

  const handleApprovalDecision = async (approvalId: string, decision: "approved" | "rejected") => {
    try {
      setLoading(true);
      await api.decideApproval(approvalId, decision);
      setMessage(`Approval ${approvalId} ${decision}`);
      await loadHealthAndData();
    } catch (err: unknown) {
      setMessage(`Error submitting approval: ${String(err)}`);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="flex-1 flex flex-col h-full overflow-hidden bg-[#171717] select-none">
      {/* Top Header */}
      <header className="flex h-12 items-center justify-between border-b border-[#303030] px-6 bg-[#202020]">
        <div className="flex items-center gap-3">
          <img src="/logo.png" alt="ORION Logo" className="h-5 w-5 object-contain" />
          <h1 className="text-xs font-semibold text-[#F5F5F5]">Mission Control</h1>
          <span className="rounded bg-[#262626] px-2 py-0.5 text-[10px] font-mono text-[#949494] border border-[#303030]">
            Autonomous Engine
          </span>
        </div>

        {/* Global Health Pill */}
        <div className="flex items-center gap-2">
          {health?.status === "ok" ? (
            <span className="flex items-center gap-1.5 rounded-full bg-[#4CAF74]/10 border border-[#4CAF74]/30 px-2.5 py-0.5 text-xs text-[#4CAF74]">
              <span className="h-1.5 w-1.5 rounded-full bg-[#4CAF74]" />
              API Ready
            </span>
          ) : (
            <span className="flex items-center gap-1.5 rounded-full bg-[#D4A557]/10 border border-[#D4A557]/30 px-2.5 py-0.5 text-xs text-[#D4A557]">
              <span className="h-1.5 w-1.5 rounded-full bg-[#D4A557]" />
              API Offline
            </span>
          )}
          <button
            onClick={loadHealthAndData}
            disabled={loading}
            className="rounded p-1 text-[#949494] hover:bg-[#2D2D2D] hover:text-[#F5F5F5] transition"
            title="Refresh Data"
          >
            <RotateCcw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          </button>
        </div>
      </header>

      {/* Tabs Bar */}
      <div className="flex border-b border-[#303030] px-6 bg-[#1D1D1D] gap-1">
        {[
          { id: "tasks", label: `Tasks Board (${tasks.length})` },
          { id: "approvals", label: `Approval Queue (${approvals.length})` },
          { id: "policies", label: "Policy Editor & Guardrails" },
          { id: "evidence", label: "Evidence & Logs" },
        ].map((tab) => (
          <button
            key={tab.id}
            onClick={() => setActiveTab(tab.id as any)}
            className={`border-b-2 px-4 py-2.5 text-xs font-medium transition ${
              activeTab === tab.id
                ? "border-[#F5F5F5] text-[#F5F5F5] bg-[#262626]"
                : "border-transparent text-[#949494] hover:text-[#F5F5F5] hover:bg-[#202020]"
            }`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {message && (
        <div className="bg-[#262626] border-b border-[#303030] px-6 py-1.5 text-xs text-[#F5F5F5] flex items-center justify-between">
          <span>{message}</span>
          <button onClick={() => setMessage(null)} className="text-[#949494] hover:text-[#F5F5F5]">
            &times;
          </button>
        </div>
      )}

      {/* Tab Panels */}
      <div className="flex-1 overflow-y-auto p-6">
        {/* TASKS TAB */}
        {activeTab === "tasks" && (
          <div className="space-y-4">
            {/* CI Runs / Pipeline Intake Bar */}
            {ciRuns.length > 0 && (
              <div className="p-4 rounded-xl border border-[#303030] bg-[#202020]">
                <div className="flex items-center justify-between mb-3">
                  <div className="flex items-center gap-2">
                    <Terminal className="h-4 w-4 text-[#4CAF74]" />
                    <h3 className="text-xs font-semibold text-[#F5F5F5] uppercase tracking-wider">
                      CI Pipeline Runs & Autonomous Repair
                    </h3>
                  </div>
                  {repos.length > 1 && (
                    <select
                      value={selectedRepoId || ""}
                      onChange={(e) => {
                        setSelectedRepoId(e.target.value);
                        api.listRepoCIRuns(e.target.value).then(setCiRuns).catch(() => {});
                      }}
                      className="bg-[#262626] border border-[#383838] text-xs text-[#F5F5F5] px-2 py-1 rounded"
                    >
                      {repos.map((r: any) => (
                        <option key={r.id} value={r.id}>
                          {r.full_name}
                        </option>
                      ))}
                    </select>
                  )}
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2.5">
                  {ciRuns.slice(0, 6).map((run: any) => (
                    <div
                      key={run.id}
                      className="p-3 rounded-lg border border-[#2A2A2A] bg-[#191919] flex items-center justify-between gap-2"
                    >
                      <div className="min-w-0">
                        <div className="text-xs font-medium text-[#F5F5F5] truncate">{run.name}</div>
                        <div className="text-[10px] font-mono text-[#808080] flex items-center gap-1.5 mt-0.5">
                          <span
                            className={`px-1.5 py-0.2 rounded ${
                              run.conclusion === "success"
                                ? "bg-emerald-500/20 text-emerald-400"
                                : "bg-red-500/20 text-red-400"
                            }`}
                          >
                            {run.conclusion || run.status}
                          </span>
                          <span>SHA: {run.head_sha.slice(0, 7)}</span>
                        </div>
                      </div>

                      {run.can_repair && (
                        <button
                          onClick={() => handleTriggerRepair(run.id, run.head_sha)}
                          className="px-2.5 py-1 rounded text-xs font-medium bg-[#238636] hover:bg-[#2EA043] text-white flex items-center gap-1 transition shrink-0"
                        >
                          <Play className="h-3 w-3" /> Repair
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            )}

            <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <div className="lg:col-span-1 border border-[#303030] rounded-xl bg-[#202020] p-4 flex flex-col h-[75vh]">
              <h2 className="text-xs font-semibold text-[#949494] uppercase tracking-wider mb-3">
                Autonomous Tasks
              </h2>
              <div className="flex-1 overflow-y-auto space-y-2 pr-1">
                {tasks.length === 0 ? (
                  <div className="text-center py-10 text-xs text-[#666666]">
                    No background tasks enqueued.
                  </div>
                ) : (
                  tasks.map((t) => (
                    <div
                      key={t.task_id}
                      onClick={() => handleSelectTask(t.task_id)}
                      className={`p-3 rounded-lg border transition cursor-pointer ${
                        selectedTask?.task_id === t.task_id
                          ? "border-[#F5F5F5] bg-[#2D2D2D]"
                          : "border-[#303030] bg-[#262626] hover:border-[#404040]"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-1 mb-1">
                        <span className="text-[10px] font-mono uppercase px-1.5 py-0.5 rounded bg-zinc-800 text-zinc-300">
                          {t.workflow_type}
                        </span>
                        <span
                          className={`text-[10px] font-mono px-1.5 py-0.5 rounded ${
                            t.status === "SUCCEEDED"
                              ? "bg-emerald-500/20 text-emerald-400"
                              : t.status === "FAILED" || t.status === "BLOCKED"
                              ? "bg-red-500/20 text-red-400"
                              : t.status === "AWAITING_APPROVAL"
                              ? "bg-amber-500/20 text-amber-400"
                              : "bg-blue-500/20 text-blue-400"
                          }`}
                        >
                          {t.status}
                        </span>
                      </div>
                      <p className="text-xs text-zinc-200 line-clamp-2">{t.objective}</p>
                      <div className="mt-2 text-[10px] text-zinc-500 font-mono">
                        {new Date(t.created_at).toLocaleString()}
                      </div>
                    </div>
                  ))
                )}
              </div>
            </div>

            {/* Task Details Pane */}
            <div className="lg:col-span-2 border border-[#26262c] rounded-xl bg-[#18181c] p-4 flex flex-col h-[75vh]">
              {selectedTask ? (
                <div className="flex-1 flex flex-col overflow-hidden">
                  <div className="flex items-center justify-between border-b border-[#26262a] pb-3 mb-3">
                    <div>
                      <h2 className="text-sm font-semibold text-zinc-100">
                        Task: {selectedTask.task_id}
                      </h2>
                      <p className="text-xs text-zinc-400 mt-0.5">{selectedTask.objective}</p>
                    </div>
                    {["EXECUTING", "PLANNING", "VERIFYING"].includes(selectedTask.status) && (
                      <button
                        onClick={() => handleCancelTask(selectedTask.task_id)}
                        className="px-3 py-1 bg-red-600/20 border border-red-500/40 text-red-400 rounded-lg text-xs hover:bg-red-600/30 transition"
                      >
                        Cancel Task
                      </button>
                    )}
                  </div>

                  {/* Verification Checks */}
                  <div className="mb-4">
                    <h3 className="text-xs font-semibold text-zinc-400 uppercase tracking-wider mb-2">
                      Deterministic Checks
                    </h3>
                    <div className="space-y-1.5">
                      {selectedTask.checks.length === 0 ? (
                        <span className="text-xs text-zinc-500">No verification checks recorded.</span>
                      ) : (
                        selectedTask.checks.map((chk, idx) => (
                          <div
                            key={idx}
                            className="flex items-center justify-between p-2 rounded bg-[#1f1f24] border border-[#2a2a30] text-xs font-mono"
                          >
                            <span className="text-zinc-200">{chk.name}</span>
                            <span
                              className={`px-2 py-0.5 rounded text-[10px] ${
                                chk.status === "passed"
                                  ? "bg-emerald-500/20 text-emerald-400"
                                  : "bg-red-500/20 text-red-400"
                              }`}
                            >
                              {chk.status} (exit {chk.exit_code ?? "?"})
                            </span>
                          </div>
                        ))
                      )}
                    </div>
                  </div>

                  {/* Live SSE Trace Events */}
                  <div className="flex-1 flex flex-col overflow-hidden">
                    <h3 className="text-xs font-semibold text-zinc-400 uppercase tracking-wider mb-2">
                      Live Event Stream (SSE)
                    </h3>
                    <div className="flex-1 bg-[#121214] rounded-lg p-3 font-mono text-xs overflow-y-auto text-zinc-300 space-y-1 border border-[#222226]">
                      {liveEvents.length === 0 ? (
                        <span className="text-zinc-600">Waiting for live task events...</span>
                      ) : (
                        liveEvents.map((ev, i) => (
                          <div key={i} className="text-zinc-400 border-b border-zinc-900 pb-0.5">
                            {ev}
                          </div>
                        ))
                      )}
                    </div>
                  </div>
                </div>
              ) : (
                <div className="flex-1 flex items-center justify-center text-xs text-zinc-500">
                  Select a task from the board to inspect verification evidence and live trace.
                </div>
              )}
            </div>
          </div>
        </div>
      )}

        {/* APPROVALS TAB */}
        {activeTab === "approvals" && (
          <div className="space-y-3 max-w-4xl">
            <h2 className="text-xs font-semibold text-zinc-400 uppercase tracking-wider mb-2">
              Pending Actions Requiring Approval
            </h2>
            {approvals.length === 0 ? (
              <div className="p-8 rounded-xl border border-[#26262a] bg-[#18181c] text-center text-xs text-zinc-500">
                No sensitive actions pending human approval.
              </div>
            ) : (
              approvals.map((appr) => (
                <div
                  key={appr.id}
                  className="p-4 rounded-xl border border-amber-500/30 bg-[#1c1a16] flex flex-col gap-3"
                >
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <AlertTriangle className="h-4 w-4 text-amber-400" />
                      <span className="text-xs font-semibold text-amber-300 font-mono">
                        Tool: {appr.proposed_tool}
                      </span>
                    </div>
                    <span className="px-2 py-0.5 rounded bg-amber-500/20 text-amber-300 text-[10px] font-mono">
                      Risk Class: {appr.risk_class}
                    </span>
                  </div>
                  <p className="text-xs text-zinc-300">{appr.reason}</p>
                  <div className="text-[11px] font-mono text-zinc-500">
                    Argument Hash: {appr.argument_hash}
                  </div>
                  <div className="flex items-center gap-2 pt-2 border-t border-amber-500/20">
                    <button
                      onClick={() => handleApprovalDecision(appr.id, "approved")}
                      className="px-3 py-1.5 rounded-lg bg-emerald-600 text-white text-xs font-medium hover:bg-emerald-500 transition"
                    >
                      Approve This Exact Action
                    </button>
                    <button
                      onClick={() => handleApprovalDecision(appr.id, "rejected")}
                      className="px-3 py-1.5 rounded-lg bg-zinc-800 text-zinc-300 text-xs font-medium hover:bg-zinc-700 transition"
                    >
                      Reject
                    </button>
                  </div>
                </div>
              ))
            )}
          </div>
        )}

        {/* POLICIES TAB */}
        {activeTab === "policies" && (
          <div className="max-w-3xl space-y-4">
            <div className="p-4 rounded-xl border border-[#26262a] bg-[#18181c] space-y-3">
              <h2 className="text-xs font-semibold text-zinc-200 uppercase tracking-wider">
                Repository Policy Guardrails
              </h2>
              <p className="text-xs text-zinc-400">
                Deterministic policy enforces R0-R4 boundaries before any tool is dispatched to the sandbox.
              </p>
              <div className="space-y-2 text-xs font-mono">
                <div className="p-2.5 rounded bg-[#141416] border border-[#222226] flex justify-between">
                  <span className="text-zinc-400">Max Tool Calls per Run:</span>
                  <span className="text-zinc-200">{samplePolicy.max_tool_calls}</span>
                </div>
                <div className="p-2.5 rounded bg-[#141416] border border-[#222226] flex justify-between">
                  <span className="text-zinc-400">Max Repair Cycles:</span>
                  <span className="text-zinc-200">{samplePolicy.max_repair_cycles}</span>
                </div>
                <div className="p-2.5 rounded bg-[#141416] border border-[#222226] flex justify-between">
                  <span className="text-zinc-400">Model Spend Limit:</span>
                  <span className="text-zinc-200">${samplePolicy.max_model_cost_usd.toFixed(2)} USD</span>
                </div>
                <div className="p-2.5 rounded bg-[#141416] border border-[#222226] flex justify-between">
                  <span className="text-zinc-400">Prohibited File Paths:</span>
                  <span className="text-red-400">{samplePolicy.prohibited_paths.join(", ")}</span>
                </div>
              </div>
            </div>
          </div>
        )}

        {/* EVIDENCE TAB */}
        {activeTab === "evidence" && (
          <div className="max-w-4xl p-6 rounded-xl border border-[#26262a] bg-[#18181c]">
            <h2 className="text-xs font-semibold text-zinc-200 uppercase tracking-wider mb-2">
              Tamper-Evident Verification Evidence
            </h2>
            <p className="text-xs text-zinc-400 mb-4">
              All artifacts and test check executions are hashed with SHA256 and tied to immutable head commit SHAs.
            </p>
            <div className="p-4 rounded-lg bg-[#141416] border border-[#222226] text-xs font-mono text-zinc-400 space-y-1">
              <div>&gt; verification.runner: pytest --exit-code-exact</div>
              <div>&gt; policy.audit: secret_masking=enabled (0 leaks detected)</div>
              <div>&gt; branch.protection: direct_commits=denied (draft_prs_only)</div>
              <div>&gt; status: VERIFIED_TAMPER_EVIDENT</div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

export default function MissionControlPage() {
  return (
    <Suspense fallback={<div className="p-8 text-xs text-zinc-500">Loading Mission Control...</div>}>
      <MissionControlContent />
    </Suspense>
  );
}
