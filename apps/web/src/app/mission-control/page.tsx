"use client";

import React, { Suspense, useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { PageHeader } from "../../components/layout/PageHeader";
import { useSearchParams } from "next/navigation";
import {
  AlertTriangle,
  CheckCircle2,
  Layers,
  Play,
  RotateCcw,
  Shield,
  Terminal,
} from "lucide-react";
import { api } from "../../lib/api-client";
import { getStoredActiveRepoId, pickPreferredRepoId, setStoredActiveRepoId } from "../../lib/active-repo";
import {
  ApprovalRequest,
  CheckEvidence,
  CIRun,
  HealthResponse,
  RepoPolicySpec,
  RepositoryAutomation,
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
  const [repos, setRepos] = useState<RepositoryAutomation[]>([]);
  const [ciRuns, setCiRuns] = useState<CIRun[]>([]);
  const [selectedRepoId, setSelectedRepoId] = useState<string | null>(null);
  const [selectedTask, setSelectedTask] = useState<TaskDetail | null>(null);
  const [liveEvents, setLiveEvents] = useState<string[]>([]);
  const [streamState, setStreamState] = useState<"idle" | "live" | "closed">("idle");
  const [policy, setPolicy] = useState<RepoPolicySpec | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [message, setMessage] = useState<string | null>(null);
  const eventSourceRef = useRef<EventSource | null>(null);

  const closeStream = useCallback(() => {
    if (eventSourceRef.current) {
      eventSourceRef.current.close();
      eventSourceRef.current = null;
    }
    setStreamState("idle");
  }, []);

  const loadRepoContext = useCallback(async (repoId: string | null) => {
    if (!repoId) {
      setCiRuns([]);
      setPolicy(null);
      return;
    }
    const [runs, repoPolicy] = await Promise.all([
      api.listRepoCIRuns(repoId).catch((err) => {
        setMessage(`CI runs unavailable: ${(err as Error).message}`);
        return [] as CIRun[];
      }),
      api.getRepoPolicy(repoId).catch(() => null),
    ]);
    setCiRuns(runs);
    setPolicy(repoPolicy);
  }, []);

  const loadData = useCallback(async () => {
    try {
      setLoading(true);
      const [h, t, a, repoList] = await Promise.all([
        api.getHealth().catch(() => null),
        api.listTasks().catch(() => []),
        api.listApprovals().catch(() => []),
        api.listAutomationRepositories().catch(() => []),
      ]);
      setHealth(h);
      setTasks(t);
      setApprovals(a);
      setRepos(repoList);

      const requested = searchParams.get("repo");
      const activeRepoId = pickPreferredRepoId(
        repoList,
        requested,
        selectedRepoId,
        getStoredActiveRepoId(),
      );
      setSelectedRepoId(activeRepoId);
      await loadRepoContext(activeRepoId);
    } catch (err: unknown) {
      console.error("Mission Control initial load failed", err);
    } finally {
      setLoading(false);
    }
  }, [loadRepoContext, searchParams, selectedRepoId]);

  useEffect(() => {
    const timer = setTimeout(() => { void loadData(); }, 0);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const tabParam = searchParams.get("tab");
    const frame = requestAnimationFrame(() => setActiveTab(resolveTab(tabParam)));
    return () => cancelAnimationFrame(frame);
  }, [searchParams]);

  useEffect(() => closeStream, [closeStream]);

  const handleRepoChange = async (repoId: string) => {
    setSelectedRepoId(repoId);
    setStoredActiveRepoId(repoId);
    await loadRepoContext(repoId);
  };

  const handleTriggerRepair = async (run: CIRun) => {
    if (!selectedRepoId) return;
    try {
      setLoading(true);
      const newTask = await api.triggerCIRunRepair(selectedRepoId, run.id, run.head_sha);
      setMessage(`Enqueued autonomous CI repair task ${newTask.task_id.slice(0, 8)}`);
      await loadData();
    } catch (err: unknown) {
      setMessage(`Failed to start CI repair: ${(err instanceof Error ? err.message : "Error")}`);
    } finally {
      setLoading(false);
    }
  };

  const handleSelectTask = async (taskId: string) => {
    try {
      closeStream();
      setLoading(true);
      const detail = await api.getTask(taskId);
      setSelectedTask(detail);
      setLiveEvents([]);

      const sseUrl = api.getTaskEventsUrl(taskId);
      const eventSource = new EventSource(sseUrl, { withCredentials: true });
      eventSourceRef.current = eventSource;
      setStreamState("live");

      eventSource.onmessage = (event) => {
        try {
          const payload = JSON.parse(event.data);
          setLiveEvents((prev) => [
            ...prev,
            `${payload.event_type || "event"}: ${JSON.stringify(payload.data ?? payload)}`,
          ]);
        } catch {
          setLiveEvents((prev) => [...prev, event.data]);
        }
      };

      eventSource.onerror = () => {
        eventSource.close();
        eventSourceRef.current = null;
        setStreamState("closed");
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
      await loadData();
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
      await loadData();
    } catch (err: unknown) {
      setMessage(`Error submitting approval: ${String(err)}`);
    } finally {
      setLoading(false);
    }
  };

  const renderCheck = (check: CheckEvidence, index: number) => (
    <div
      key={`${check.name}-${index}`}
      className="rounded-lg border border-[#2a2a30] bg-[#1f1f24] p-2.5 text-xs"
    >
      <div className="flex items-center justify-between gap-2">
        <span className="font-mono text-[#F5F5F5]">{check.name}</span>
        <span
          className={`rounded px-2 py-0.5 text-[10px] font-mono ${
            check.status === "passed"
              ? "bg-emerald-500/20 text-emerald-400"
              : check.status === "failed" || check.status === "timed_out"
              ? "bg-red-500/20 text-red-400"
              : "bg-zinc-500/20 text-zinc-300"
          }`}
        >
          {check.status}
          {check.exit_code !== null && check.exit_code !== undefined
            ? ` · exit ${check.exit_code}`
            : ""}
        </span>
      </div>
      <div className="mt-1 truncate font-mono text-[10px] text-[#9a9a9a]">
        $ {check.command.join(" ") || "command not recorded"}
      </div>
      <div className="mt-1 flex flex-wrap gap-x-3 font-mono text-[10px] text-[#737373]">
        {check.duration_ms !== null && check.duration_ms !== undefined && (
          <span>{check.duration_ms} ms</span>
        )}
        {check.artifact_id && <span>artifact {check.artifact_id.slice(0, 8)}</span>}
        {check.reason && <span className="text-[#9a9a9a]">{check.reason}</span>}
      </div>
    </div>
  );

  return (
    <div
      className="flex h-full flex-1 flex-col overflow-hidden"
      style={{ backgroundColor: "var(--orion-bg)", color: "var(--orion-text)" }}
    >
      <PageHeader
        title="Mission Control"
        leftExtra={
          <span
            className="rounded border px-2 py-0.5 text-[11px] font-medium"
            style={{
              backgroundColor: "var(--orion-input)",
              borderColor: "var(--orion-border)",
              color: "var(--orion-text-secondary)",
            }}
          >
            Autonomous Engine
          </span>
        }
        actions={
          <>
            {health?.status === "ok" ? (
              <span className="flex items-center gap-1.5 rounded-full border border-[#4CAF74]/30 bg-[#4CAF74]/10 px-2.5 py-0.5 text-xs text-[#4CAF74]">
                <span className="h-1.5 w-1.5 rounded-full bg-[#4CAF74]" />
                API Ready
              </span>
            ) : (
              <span className="flex items-center gap-1.5 rounded-full border border-[#D4A557]/30 bg-[#D4A557]/10 px-2.5 py-0.5 text-xs text-[#D4A557]">
                <span className="h-1.5 w-1.5 rounded-full bg-[#D4A557]" />
                API Offline
              </span>
            )}
            <button
              onClick={loadData}
              disabled={loading}
              className="rounded-lg p-1.5 transition hover:bg-[var(--orion-surface-hover)]"
              style={{ color: "var(--orion-text-secondary)" }}
              title="Refresh Data"
            >
              <RotateCcw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            </button>
          </>
        }
      />

      <div
        className="flex gap-1 border-b px-6"
        style={{ backgroundColor: "var(--orion-surface)", borderColor: "var(--orion-border)" }}
      >
        {[
          { id: "tasks", label: `Tasks Board (${tasks.length})` },
          { id: "approvals", label: `Approval Queue (${approvals.length})` },
          { id: "policies", label: "Policy Guardrails" },
          { id: "evidence", label: "Verification Evidence" },
        ].map((tab) => {
          const active = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              onClick={() => setActiveTab(tab.id as typeof activeTab)}
              className="border-b-2 px-4 py-2.5 text-xs font-medium transition"
              style={{
                borderColor: active ? "var(--orion-text)" : "transparent",
                backgroundColor: active ? "var(--orion-surface-hover)" : "transparent",
                color: active ? "var(--orion-text)" : "var(--orion-text-secondary)",
              }}
            >
              {tab.label}
            </button>
          );
        })}
      </div>

      {message && (
        <div
          className="flex items-center justify-between border-b px-6 py-1.5 text-xs"
          style={{
            backgroundColor: "var(--orion-surface)",
            borderColor: "var(--orion-border)",
            color: "var(--orion-text)",
          }}
        >
          <span>{message}</span>
          <button
            onClick={() => setMessage(null)}
            style={{ color: "var(--orion-text-secondary)" }}
          >
            &times;
          </button>
        </div>
      )}

      <div className="flex-1 overflow-y-auto p-6">
        {activeTab === "tasks" && (
          <div className="space-y-4">
            {repos.length > 0 && (
              <div className="rounded-xl border border-[#303030] bg-[#202020] p-4">
                <div className="mb-3 flex items-center justify-between gap-3">
                  <div className="flex items-center gap-2">
                    <Terminal className="h-4 w-4 text-[#4CAF74]" />
                    <h3 className="text-xs font-semibold uppercase tracking-wider text-[#F5F5F5]">
                      CI Pipeline Runs & Autonomous Repair
                    </h3>
                  </div>
                  <select
                    value={selectedRepoId || ""}
                    onChange={(e) => handleRepoChange(e.target.value)}
                    className="rounded border border-[#383838] bg-[#262626] px-2 py-1 text-xs text-[#F5F5F5]"
                  >
                    {repos.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.full_name}
                      </option>
                    ))}
                  </select>
                </div>

                {ciRuns.length === 0 ? (
                  <div className="rounded-lg border border-[#2A2A2A] bg-[#191919] p-4 text-center text-xs text-[#808080]">
                    No workflow runs returned for this repository.{" "}
                    <Link href="/ci-monitor" className="text-[#58A6FF] hover:underline">
                      Open CI Monitor
                    </Link>
                  </div>
                ) : (
                  <div className="grid grid-cols-1 gap-2.5 md:grid-cols-2 lg:grid-cols-3">
                    {ciRuns.slice(0, 6).map((run) => (
                      <div
                        key={run.id}
                        className="flex items-center justify-between gap-2 rounded-lg border border-[#2A2A2A] bg-[#191919] p-3"
                      >
                        <div className="min-w-0">
                          <div className="truncate text-xs font-medium text-[#F5F5F5]">
                            {run.name}
                          </div>
                          <div className="mt-0.5 flex items-center gap-1.5 font-mono text-[10px] text-[#808080]">
                            <span
                              className={`rounded px-1.5 py-0.5 ${
                                run.conclusion === "success"
                                  ? "bg-emerald-500/20 text-emerald-400"
                                  : ["failure", "timed_out"].includes(run.conclusion || "")
                                  ? "bg-red-500/20 text-red-400"
                                  : "bg-blue-500/20 text-blue-400"
                              }`}
                            >
                              {run.conclusion || run.status}
                            </span>
                            <span>SHA: {run.head_sha.slice(0, 7)}</span>
                          </div>
                        </div>

                        {run.can_repair && (
                          <button
                            onClick={() => handleTriggerRepair(run)}
                            className="flex shrink-0 items-center gap-1 rounded bg-[#238636] px-2.5 py-1 text-xs font-medium text-white transition hover:bg-[#2EA043]"
                          >
                            <Play className="h-3 w-3" /> Repair
                          </button>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}

            <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
              <div className="flex h-[75vh] flex-col rounded-xl border border-[#303030] bg-[#202020] p-4 lg:col-span-1">
                <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-[#949494]">
                  Autonomous Tasks
                </h2>
                <div className="flex-1 space-y-2 overflow-y-auto pr-1">
                  {tasks.length === 0 ? (
                    <div className="py-10 text-center text-xs text-[#666666]">
                      No background tasks enqueued.
                    </div>
                  ) : (
                    tasks.map((t) => (
                      <div
                        key={t.task_id}
                        onClick={() => handleSelectTask(t.task_id)}
                        className={`cursor-pointer rounded-lg border p-3 transition ${
                          selectedTask?.task_id === t.task_id
                            ? "border-[#F5F5F5] bg-[#2D2D2D]"
                            : "border-[#303030] bg-[#262626] hover:border-[#404040]"
                        }`}
                      >
                        <div className="mb-1 flex items-center justify-between gap-1">
                          <span className="rounded bg-zinc-800 px-1.5 py-0.5 font-mono text-[10px] uppercase text-zinc-300">
                            {t.workflow_type}
                          </span>
                          <span
                            className={`rounded px-1.5 py-0.5 font-mono text-[10px] ${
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
                        <p className="line-clamp-2 text-xs text-zinc-200">{t.objective}</p>
                        <div className="mt-2 font-mono text-[10px] text-zinc-500">
                          {new Date(t.created_at).toLocaleString()}
                        </div>
                      </div>
                    ))
                  )}
                </div>
              </div>

              <div className="flex h-[75vh] flex-col rounded-xl border border-[#26262c] bg-[#18181c] p-4 lg:col-span-2">
                {selectedTask ? (
                  <div className="flex flex-1 flex-col overflow-hidden">
                    <div className="mb-3 flex items-center justify-between border-b border-[#26262a] pb-3">
                      <div>
                        <h2 className="text-sm font-semibold text-zinc-100">
                          Task: {selectedTask.task_id}
                        </h2>
                        <p className="mt-0.5 text-xs text-zinc-400">{selectedTask.objective}</p>
                      </div>
                      {["EXECUTING", "PLANNING", "VERIFYING"].includes(selectedTask.status) && (
                        <button
                          onClick={() => handleCancelTask(selectedTask.task_id)}
                          className="rounded-lg border border-red-500/40 bg-red-600/20 px-3 py-1 text-xs text-red-400 transition hover:bg-red-600/30"
                        >
                          Cancel Task
                        </button>
                      )}
                    </div>

                    <div className="mb-2 flex items-center justify-between">
                      <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-400">
                        Deterministic Checks
                      </h3>
                      <button
                        onClick={() => handleSelectTask(selectedTask.task_id)}
                        className="text-[10px] font-mono text-[#58A6FF] hover:underline"
                      >
                        Refresh evidence
                      </button>
                    </div>
                    <div className="mb-4 space-y-1.5">
                      {selectedTask.checks.length === 0 ? (
                        <span className="text-xs text-zinc-500">
                          No verification checks recorded yet.
                        </span>
                      ) : (
                        selectedTask.checks.map(renderCheck)
                      )}
                    </div>

                    <div className="flex flex-1 flex-col overflow-hidden">
                      <div className="mb-2 flex items-center justify-between">
                        <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-400">
                          Live Event Stream (SSE)
                        </h3>
                        <span className="font-mono text-[10px] text-zinc-500">
                          {streamState === "live"
                            ? "streaming"
                            : streamState === "closed"
                            ? "stream closed"
                            : "not connected"}
                        </span>
                      </div>
                      <div className="flex-1 space-y-1 overflow-y-auto rounded-lg border border-[#222226] bg-[#121214] p-3 font-mono text-xs text-zinc-300">
                        {liveEvents.length === 0 ? (
                          <span className="text-zinc-600">
                            {streamState === "live"
                              ? "Waiting for live task events..."
                              : "No task events recorded."}
                          </span>
                        ) : (
                          liveEvents.map((ev, i) => (
                            <div key={i} className="border-b border-zinc-900 pb-0.5 text-zinc-400">
                              {ev}
                            </div>
                          ))
                        )}
                      </div>
                    </div>
                  </div>
                ) : (
                  <div className="flex flex-1 items-center justify-center text-xs text-zinc-500">
                    Select a task from the board to inspect verification evidence and live trace.
                  </div>
                )}
              </div>
            </div>
          </div>
        )}

        {activeTab === "approvals" && (
          <div className="max-w-4xl space-y-3">
            <h2 className="mb-2 text-xs font-semibold uppercase tracking-wider text-zinc-400">
              Pending Actions Requiring Approval
            </h2>
            {approvals.length === 0 ? (
              <div className="rounded-xl border border-[#26262a] bg-[#18181c] p-8 text-center text-xs text-zinc-500">
                No sensitive actions pending human approval.
              </div>
            ) : (
              approvals.map((appr) => (
                <div
                  key={appr.id}
                  className="flex flex-col gap-3 rounded-xl border border-amber-500/30 bg-[#1c1a16] p-4"
                >
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <AlertTriangle className="h-4 w-4 text-amber-400" />
                      <span className="font-mono text-xs font-semibold text-amber-300">
                        Tool: {appr.proposed_tool}
                      </span>
                    </div>
                    <span className="rounded bg-amber-500/20 px-2 py-0.5 font-mono text-[10px] text-amber-300">
                      Risk Class: {appr.risk_class}
                    </span>
                  </div>
                  <p className="text-xs text-zinc-300">{appr.reason}</p>
                    <pre className="max-h-64 overflow-auto whitespace-pre-wrap rounded bg-black/20 p-3 text-xs">
                      {JSON.stringify(appr.arguments, null, 2)}
                    </pre>
                  <div className="font-mono text-[11px] text-zinc-500">
                    Argument Hash: {appr.argument_hash}
                  </div>
                  <div className="flex items-center gap-2 border-t border-amber-500/20 pt-2">
                    <button
                      onClick={() => handleApprovalDecision(appr.id, "approved")}
                      className="rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-emerald-500"
                    >
                      Approve This Exact Action
                    </button>
                    <button
                      onClick={() => handleApprovalDecision(appr.id, "rejected")}
                      className="rounded-lg bg-zinc-800 px-3 py-1.5 text-xs font-medium text-zinc-300 transition hover:bg-zinc-700"
                    >
                      Reject
                    </button>
                  </div>
                </div>
              ))
            )}
          </div>
        )}

        {activeTab === "policies" && (
          <div className="max-w-3xl space-y-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Shield className="h-4 w-4 text-[#4CAF74]" />
                <h2 className="text-xs font-semibold uppercase tracking-wider text-[#F5F5F5]">
                  Repository Policy Guardrails
                </h2>
              </div>
              <Link
                href="/security"
                className="rounded-lg border border-[#383838] bg-[#262626] px-2.5 py-1 text-xs text-[#C7C7C7] transition hover:bg-[#2D2D2D]"
              >
                Edit policy
              </Link>
            </div>
            {repos.length > 1 && (
              <select
                value={selectedRepoId || ""}
                onChange={(e) => handleRepoChange(e.target.value)}
                className="rounded border border-[#383838] bg-[#262626] px-2 py-1 text-xs text-[#F5F5F5]"
              >
                {repos.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.full_name}
                  </option>
                ))}
              </select>
            )}
            <div className="space-y-3 rounded-xl border border-[#26262a] bg-[#18181c] p-4">
              <p className="text-xs text-zinc-400">
                Deterministic policy is evaluated before any tool is dispatched to the sandbox.
                Values below are loaded from the selected repository&apos;s active policy.
              </p>
              {!policy ? (
                <div className="rounded-lg border border-[#222226] bg-[#141416] p-4 text-xs text-zinc-500">
                  No policy is available for this repository.{" "}
                  <Link href="/security" className="text-[#58A6FF] hover:underline">
                    Create one in the Security Center.
                  </Link>
                </div>
              ) : (
                <div className="space-y-2 font-mono text-xs">
                  <div className="flex justify-between rounded border border-[#222226] bg-[#141416] p-2.5">
                    <span className="text-zinc-400">Enforcement</span>
                    <span className={policy.enabled ? "text-emerald-400" : "text-red-400"}>
                      {policy.enabled ? "ENABLED" : "DISABLED"}
                    </span>
                  </div>
                  <div className="flex justify-between rounded border border-[#222226] bg-[#141416] p-2.5">
                    <span className="text-zinc-400">Allowed workflows</span>
                    <span className="text-right text-zinc-200">
                      {policy.allowed_workflows.join(", ") || "none"}
                    </span>
                  </div>
                  <div className="flex justify-between rounded border border-[#222226] bg-[#141416] p-2.5">
                    <span className="text-zinc-400">Protected branches</span>
                    <span className="text-right text-zinc-200">
                      {policy.protected_branches.join(", ") || "none"}
                    </span>
                  </div>
                  <div className="flex justify-between rounded border border-[#222226] bg-[#141416] p-2.5">
                    <span className="text-zinc-400">Max tool calls / run</span>
                    <span className="text-zinc-200">{policy.max_tool_calls}</span>
                  </div>
                  <div className="flex justify-between rounded border border-[#222226] bg-[#141416] p-2.5">
                    <span className="text-zinc-400">Max repair cycles</span>
                    <span className="text-zinc-200">{policy.max_repair_cycles}</span>
                  </div>
                  <div className="flex justify-between rounded border border-[#222226] bg-[#141416] p-2.5">
                    <span className="text-zinc-400">Max runtime / run</span>
                    <span className="text-zinc-200">{policy.max_runtime_minutes} min</span>
                  </div>
                  <div className="flex justify-between rounded border border-[#222226] bg-[#141416] p-2.5">
                    <span className="text-zinc-400">Model spend limit</span>
                    <span className="text-zinc-200">${policy.max_model_cost_usd.toFixed(2)} USD</span>
                  </div>
                  <div className="flex justify-between rounded border border-[#222226] bg-[#141416] p-2.5">
                    <span className="text-zinc-400">Max changed files</span>
                    <span className="text-zinc-200">{policy.max_changed_files}</span>
                  </div>
                  <div className="flex justify-between rounded border border-[#222226] bg-[#141416] p-2.5">
                    <span className="text-zinc-400">Draft PR approval</span>
                    <span className="text-zinc-200">
                      {policy.require_approval_for_draft_pr ? "required" : "not required"}
                    </span>
                  </div>
                  <div className="rounded border border-[#222226] bg-[#141416] p-2.5">
                    <div className="text-zinc-400">Prohibited paths</div>
                    <div className="mt-1 text-red-400">
                      {policy.prohibited_paths.join(", ") || "none"}
                    </div>
                  </div>
                </div>
              )}
            </div>
          </div>
        )}

        {activeTab === "evidence" && (
          <div className="max-w-4xl space-y-4">
            <div className="flex items-center gap-2">
              <Layers className="h-4 w-4 text-[#4CAF74]" />
              <h2 className="text-xs font-semibold uppercase tracking-wider text-[#F5F5F5]">
                Verification Evidence
              </h2>
            </div>
            {!selectedTask ? (
              <div className="rounded-xl border border-[#26262a] bg-[#18181c] p-8 text-center text-xs text-zinc-500">
                Select a task on the Tasks Board to inspect its persisted check evidence. Evidence is
                only shown when it was recorded by a real verification run.
              </div>
            ) : (
              <div className="space-y-4 rounded-xl border border-[#26262a] bg-[#18181c] p-4">
                <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[#26262a] pb-3">
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-semibold text-zinc-100">
                        {selectedTask.workflow_type}
                      </span>
                      <span
                        className={`rounded px-2 py-0.5 font-mono text-[10px] ${
                          selectedTask.status === "SUCCEEDED"
                            ? "bg-emerald-500/20 text-emerald-400"
                            : ["FAILED", "BLOCKED", "TIMED_OUT", "CANCELLED"].includes(
                                selectedTask.status
                              )
                            ? "bg-red-500/20 text-red-400"
                            : "bg-blue-500/20 text-blue-400"
                        }`}
                      >
                        {selectedTask.status}
                      </span>
                    </div>
                    <div className="mt-1 max-w-xl text-xs text-zinc-400">
                      {selectedTask.objective}
                    </div>
                  </div>
                  <div className="font-mono text-[10px] text-zinc-500">
                    <div>task {selectedTask.task_id}</div>
                    {selectedTask.run && (
                      <>
                        <div>base {(selectedTask.run.base_commit_sha || "").slice(0, 12)}</div>
                        <div>
                          cost ${selectedTask.run.model_cost_usd.toFixed(4)} ·{" "}
                          {selectedTask.run.tool_calls_used} tool calls
                        </div>
                      </>
                    )}
                  </div>
                </div>

                <div>
                  <div className="mb-2 font-mono text-[10px] uppercase tracking-wider text-zinc-500">
                    Executed checks ({selectedTask.checks.length})
                  </div>
                  {selectedTask.checks.length === 0 ? (
                    <div className="rounded-lg border border-[#222226] bg-[#141416] p-4 text-xs text-zinc-500">
                      No check evidence was persisted for this run.
                    </div>
                  ) : (
                    <div className="space-y-2">{selectedTask.checks.map(renderCheck)}</div>
                  )}
                </div>

                <div>
                  <div className="mb-2 font-mono text-[10px] uppercase tracking-wider text-zinc-500">
                    Hashed artifacts ({selectedTask.artifacts.length})
                  </div>
                  {selectedTask.artifacts.length === 0 ? (
                    <div className="rounded-lg border border-[#222226] bg-[#141416] p-4 text-xs text-zinc-500">
                      No evidence artifacts were recorded for this run.
                    </div>
                  ) : (
                    <div className="space-y-2">
                      {selectedTask.artifacts.map((artifact) => (
                        <div
                          key={artifact.id}
                          className="rounded-lg border border-[#222226] bg-[#141416] p-2.5 font-mono text-[10px]"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="text-zinc-300">{artifact.kind}</span>
                            <span className="text-zinc-500">
                              {new Date(artifact.created_at).toLocaleString()}
                            </span>
                          </div>
                          <div className="mt-1 text-[#58A6FF]">sha256 {artifact.sha256}</div>
                          <div className="mt-0.5 truncate text-zinc-500">
                            {artifact.storage_key} · redaction={artifact.redaction_level}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                {selectedTask.result && Object.keys(selectedTask.result).length > 0 && (
                  <div>
                    <div className="mb-2 font-mono text-[10px] uppercase tracking-wider text-zinc-500">
                      Delivery result
                    </div>
                    <div className="rounded-lg border border-[#222226] bg-[#141416] p-3 text-xs text-zinc-300">
                      {selectedTask.result.draft === true ? (
                        <div className="flex items-center gap-1.5 text-emerald-400">
                          <CheckCircle2 className="h-3.5 w-3.5" /> Draft pull request created
                        </div>
                      ) : null}
                      {typeof selectedTask.result.html_url === "string" ? (
                        <a
                          href={String(selectedTask.result.html_url)}
                          target="_blank"
                          rel="noreferrer"
                          className="mt-1 block break-all font-mono text-[10px] text-[#58A6FF] hover:underline"
                        >
                          {String(selectedTask.result.html_url)}
                        </a>
                      ) : null}
                      {typeof selectedTask.result.number === "number" ? (
                        <div className="mt-1 font-mono text-[10px] text-zinc-500">
                          PR #{String(selectedTask.result.number)}
                        </div>
                      ) : null}
                    </div>
                  </div>
                )}
              </div>
            )}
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
