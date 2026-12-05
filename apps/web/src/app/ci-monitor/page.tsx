"use client";

import React, { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { PageHeader } from "../../components/layout/PageHeader";
import { useSearchParams } from "next/navigation";
import {
  Activity,
  Clock,
  ExternalLink,
  Play,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  Terminal,
} from "lucide-react";
import { api } from "../../lib/api-client";
import { getStoredActiveRepoId, pickPreferredRepoId, setStoredActiveRepoId } from "../../lib/active-repo";
import { CIRun, RepositoryAutomation, TaskSummary } from "../../types/contracts";

function statusTone(run: CIRun): string {
  if (run.source === "orion") {
    if (run.status === "SUCCEEDED") return "bg-emerald-500/20 text-emerald-400";
    if (["FAILED", "BLOCKED", "CANCELLED", "TIMED_OUT"].includes(run.status))
      return "bg-red-500/20 text-red-400";
    return "bg-blue-500/20 text-blue-400";
  }
  if (run.status !== "completed") return "bg-blue-500/20 text-blue-400";
  if (run.conclusion === "success") return "bg-emerald-500/20 text-emerald-400";
  if (run.conclusion === "cancelled" || run.conclusion === "skipped")
    return "bg-zinc-500/20 text-zinc-300";
  return "bg-red-500/20 text-red-400";
}

function CIMonitorContent() {
  const searchParams = useSearchParams();
  const [repos, setRepos] = useState<RepositoryAutomation[]>([]);
  const [selectedRepoId, setSelectedRepoId] = useState<string | null>(null);
  const [runs, setRuns] = useState<CIRun[]>([]);
  const [tasks, setTasks] = useState<TaskSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [repairingId, setRepairingId] = useState<string | null>(null);
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [message, setMessage] = useState<string | null>(null);

  const selectedRepo = useMemo(
    () => repos.find((r) => r.id === selectedRepoId) || null,
    [repos, selectedRepoId]
  );

  const loadRepos = useCallback(async () => {
    try {
      const list = await api.listAutomationRepositories();
      setRepos(list);
      const requested = searchParams.get("repo");
      const nextId = pickPreferredRepoId(list, requested, selectedRepoId, getStoredActiveRepoId());
      setSelectedRepoId(nextId);
      return nextId;
    } catch (err) {
      setMessage(`Failed to load repositories: ${(err as Error).message}`);
      return null;
    }
  }, [searchParams, selectedRepoId]);

  const loadRuns = useCallback(async (repoId: string, quiet = false) => {
    if (!quiet) setLoading(true);
    try {
      const [ciRuns, taskList] = await Promise.all([
        api.listRepoCIRuns(repoId).catch((err) => {
          setMessage(`CI runs unavailable: ${(err as Error).message}`);
          return [] as CIRun[];
        }),
        api.listTasks(repoId, "CI_REPAIR").catch(() => [] as TaskSummary[]),
      ]);
      setRuns(ciRuns);
      setTasks(taskList);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    (async () => {
      const repoId = await loadRepos();
      if (repoId) await loadRuns(repoId);
      else setLoading(false);
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!autoRefresh || !selectedRepoId) return;
    const timer = setInterval(() => {
      loadRuns(selectedRepoId, true);
    }, 15000);
    return () => clearInterval(timer);
  }, [autoRefresh, selectedRepoId, loadRuns]);

  const handleRepoChange = async (repoId: string) => {
    setSelectedRepoId(repoId);
    setStoredActiveRepoId(repoId);
    setMessage(null);
    await loadRuns(repoId);
  };

  const handleRepair = async (run: CIRun) => {
    if (!selectedRepoId) return;
    if (run.source === "orion" || !run.github_run_id) {
      setMessage("Repair must target a real GitHub Actions run, not an ORION task row.");
      return;
    }
    try {
      setRepairingId(run.id);
      const task = await api.triggerCIRunRepair(
        selectedRepoId,
        String(run.github_run_id),
        run.head_sha
      );
      setMessage(
        `Autonomous repair queued as task ${task.task_id.slice(0, 8)} for ${run.name}.`
      );
      await loadRuns(selectedRepoId, true);
    } catch (err) {
      setMessage(`Repair request failed: ${(err as Error).message}`);
    } finally {
      setRepairingId(null);
    }
  };

  const failedRuns = runs.filter(
    (r) => r.status === "completed" && ["failure", "timed_out"].includes(r.conclusion || "")
  );
  const activeTasks = tasks.filter(
    (t) => !["SUCCEEDED", "FAILED", "BLOCKED", "CANCELLED", "TIMED_OUT"].includes(t.status)
  );

  return (
    <div
      className="flex h-screen flex-1 flex-col overflow-hidden"
      style={{ backgroundColor: "var(--orion-bg)", color: "var(--orion-text)" }}
    >
      <PageHeader
        title="Autonomous CI Monitor"
        subtitle="Exact-commit failure intake → isolated repair → verified Draft PR"
        actions={
          <>
            <label
              className="flex cursor-pointer items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium"
              style={{
                backgroundColor: "var(--orion-input)",
                borderColor: "var(--orion-border)",
                color: "var(--orion-text-secondary)",
              }}
            >
              <input
                type="checkbox"
                checked={autoRefresh}
                onChange={(e) => setAutoRefresh(e.target.checked)}
                className="h-3.5 w-3.5 accent-[#4CAF74]"
              />
              Auto-refresh 15s
            </label>
            <button
              onClick={() => selectedRepoId && loadRuns(selectedRepoId)}
              disabled={loading || !selectedRepoId}
              className="flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition hover:opacity-90 disabled:opacity-50"
              style={{
                backgroundColor: "var(--orion-input)",
                borderColor: "var(--orion-border)",
                color: "var(--orion-text)",
              }}
            >
              <RotateCcw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
              Refresh
            </button>
          </>
        }
      />

      {message && (
        <div
          className="flex items-center justify-between border-b px-6 py-2 text-xs"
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
        {repos.length === 0 ? (
          <div className="flex h-full flex-col items-center justify-center gap-3 text-center">
            <Terminal className="h-8 w-8 text-[#666666]" />
            <div className="text-sm text-[#F5F5F5]">No repositories connected.</div>
            <p className="max-w-md text-xs text-[#949494]">
              Install and sync the ORION GitHub App from Integrations, then enable CI monitoring in
              Repository Automation.
            </p>
            <div className="flex gap-2">
              <Link
                href="/integrations"
                className="rounded-lg border border-[#3A3A3A] bg-[#2B2B2B] px-3 py-1.5 text-xs font-medium text-[#F5F5F5] transition hover:bg-[#383838]"
              >
                Integrations
              </Link>
              <Link
                href="/repositories"
                className="rounded-lg border border-[#3A3A3A] bg-[#2B2B2B] px-3 py-1.5 text-xs font-medium text-[#F5F5F5] transition hover:bg-[#383838]"
              >
                Repository Automation
              </Link>
            </div>
          </div>
        ) : (
          <div className="space-y-5">
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#303030] bg-[#202020] p-4">
              <div className="flex items-center gap-3">
                <Activity className="h-4 w-4 text-[#4CAF74]" />
                <div>
                  <div className="text-xs font-semibold text-[#F5F5F5]">Repository</div>
                  <select
                    value={selectedRepoId || ""}
                    onChange={(e) => handleRepoChange(e.target.value)}
                    className="mt-1 rounded-lg border border-[#383838] bg-[#262626] px-2 py-1 text-xs text-[#F5F5F5] outline-none"
                  >
                    {repos.map((repo) => (
                      <option key={repo.id} value={repo.id}>
                        {repo.full_name}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-2 text-[10px] font-mono">
                <span
                  className={`rounded border px-2 py-1 ${
                    selectedRepo?.enable_monitoring
                      ? "border-[#2F5E3A] bg-[#1E3524] text-[#4CAF74]"
                      : "border-[#523B28] bg-[#332519] text-[#D4A557]"
                  }`}
                >
                  Monitoring: {selectedRepo?.enable_monitoring ? "ON" : "OFF"}
                </span>
                <span
                  className={`rounded border px-2 py-1 ${
                    selectedRepo?.enable_repair
                      ? "border-[#2F5E3A] bg-[#1E3524] text-[#4CAF74]"
                      : "border-[#523B28] bg-[#332519] text-[#D4A557]"
                  }`}
                >
                  Repair: {selectedRepo?.enable_repair ? "ON" : "OFF"}
                </span>
                <span
                  className={`rounded border px-2 py-1 ${
                    selectedRepo?.enable_draft_pr
                      ? "border-[#264D73] bg-[#1E2E3D] text-[#58A6FF]"
                      : "border-[#523B28] bg-[#332519] text-[#D4A557]"
                  }`}
                >
                  Draft PR: {selectedRepo?.enable_draft_pr ? "ON" : "OFF"}
                </span>
                <Link
                  href={`/repositories?repo=${selectedRepoId}`}
                  className="rounded border border-[#383838] bg-[#262626] px-2 py-1 text-[#C7C7C7] transition hover:bg-[#2D2D2D]"
                >
                  Edit policy
                </Link>
              </div>
            </div>

            <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
              <div className="rounded-xl border border-[#303030] bg-[#202020] p-4">
                <div className="text-[10px] font-mono uppercase tracking-wider text-[#949494]">
                  Workflow runs
                </div>
                <div className="mt-1 text-xl font-semibold text-[#F5F5F5]">{runs.length}</div>
              </div>
              <div className="rounded-xl border border-[#303030] bg-[#202020] p-4">
                <div className="text-[10px] font-mono uppercase tracking-wider text-[#949494]">
                  Failed / timed out
                </div>
                <div className="mt-1 text-xl font-semibold text-[#D96B6B]">{failedRuns.length}</div>
              </div>
              <div className="rounded-xl border border-[#303030] bg-[#202020] p-4">
                <div className="text-[10px] font-mono uppercase tracking-wider text-[#949494]">
                  Active repair tasks
                </div>
                <div className="mt-1 text-xl font-semibold text-[#58A6FF]">{activeTasks.length}</div>
              </div>
            </div>

            <section>
              <div className="mb-2 flex items-center gap-2">
                <Terminal className="h-4 w-4 text-[#949494]" />
                <h2 className="text-xs font-semibold uppercase tracking-wider text-[#F5F5F5]">
                  Recent GitHub Actions runs
                </h2>
              </div>
              {loading && runs.length === 0 ? (
                <div className="flex items-center justify-center rounded-xl border border-[#303030] bg-[#202020] p-8 text-xs text-[#949494]">
                  <RefreshCw className="mr-2 h-4 w-4 animate-spin" /> Loading workflow runs...
                </div>
              ) : runs.length === 0 ? (
                <div className="rounded-xl border border-[#303030] bg-[#202020] p-8 text-center text-xs text-[#949494]">
                  No workflow runs were returned. Check that the GitHub App installation has Actions
                  read access and that this repository has run CI.
                </div>
              ) : (
                <div className="space-y-2">
                  {runs.map((run) => (
                    <div
                      key={run.id}
                      className="flex flex-col gap-3 rounded-xl border border-[#303030] bg-[#202020] p-3 md:flex-row md:items-center md:justify-between"
                    >
                      <div className="min-w-0">
                        <div className="flex items-center gap-2">
                          <span className="truncate text-xs font-medium text-[#F5F5F5]">
                            {run.name}
                          </span>
                          <span
                            className={`rounded px-1.5 py-0.5 text-[10px] font-mono ${statusTone(run)}`}
                          >
                            {run.source === "orion" ? run.status : run.conclusion || run.status}
                          </span>
                          <span
                            className={`rounded border px-1.5 py-0.5 text-[9px] font-mono ${
                              run.source === "orion"
                                ? "border-[#3A3A3A] text-[#949494]"
                                : "border-[#264D73] text-[#58A6FF]"
                            }`}
                          >
                            {run.source === "orion" ? "ORION" : "GitHub"}
                          </span>
                        </div>
                        <div className="mt-1 flex flex-wrap items-center gap-2 font-mono text-[10px] text-[#808080]">
                          {run.source !== "orion" && (
                            <span>SHA {run.head_sha?.slice(0, 7) || "unknown"}</span>
                          )}
                          <span className="flex items-center gap-1">
                            <Clock className="h-3 w-3" />
                            {new Date(run.created_at).toLocaleString()}
                          </span>
                          {run.github_run_id && <span>Run #{run.github_run_id}</span>}
                        </div>
                      </div>
                      <div className="flex shrink-0 items-center gap-2">
                        {run.html_url && (
                          <a
                            href={run.html_url}
                            target="_blank"
                            rel="noreferrer"
                            className="flex items-center gap-1 rounded-lg border border-[#383838] bg-[#262626] px-2.5 py-1 text-xs text-[#C7C7C7] transition hover:bg-[#2D2D2D]"
                          >
                            <ExternalLink className="h-3 w-3" /> Logs
                          </a>
                        )}
                        {run.can_repair && run.source !== "orion" ? (
                          <button
                            onClick={() => handleRepair(run)}
                            disabled={repairingId === run.id || !selectedRepo?.enable_repair}
                            title={
                              selectedRepo?.enable_repair
                                ? "Queue an autonomous repair task"
                                : "Repair consent is disabled for this repository"
                            }
                            className="flex items-center gap-1 rounded-lg bg-[#238636] px-2.5 py-1 text-xs font-medium text-white transition hover:bg-[#2EA043] disabled:opacity-40"
                          >
                            {repairingId === run.id ? (
                              <RefreshCw className="h-3 w-3 animate-spin" />
                            ) : (
                              <Play className="h-3 w-3" />
                            )}
                            Repair
                          </button>
                        ) : (
                          <span className="flex items-center gap-1 rounded-lg border border-[#383838] bg-[#262626] px-2.5 py-1 text-[10px] font-mono text-[#737373]">
                            <ShieldAlert className="h-3 w-3" /> No failure
                          </span>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>

            <section>
              <div className="mb-2 flex items-center gap-2">
                <ShieldAlert className="h-4 w-4 text-[#949494]" />
                <h2 className="text-xs font-semibold uppercase tracking-wider text-[#F5F5F5]">
                  CI repair tasks
                </h2>
              </div>
              {tasks.length === 0 ? (
                <div className="rounded-xl border border-[#303030] bg-[#202020] p-6 text-center text-xs text-[#949494]">
                  No CI repair tasks have been queued for this repository.
                </div>
              ) : (
                <div className="space-y-2">
                  {tasks.slice(0, 12).map((task) => (
                    <div
                      key={task.task_id}
                      className="flex items-center justify-between gap-3 rounded-xl border border-[#303030] bg-[#202020] p-3"
                    >
                      <div className="min-w-0">
                        <div className="truncate text-xs text-[#F5F5F5]">{task.objective}</div>
                        <div className="mt-1 font-mono text-[10px] text-[#808080]">
                          Task {task.task_id.slice(0, 8)} · {new Date(task.created_at).toLocaleString()}
                        </div>
                      </div>
                      <span
                        className={`shrink-0 rounded px-2 py-0.5 text-[10px] font-mono ${
                          task.status === "SUCCEEDED"
                            ? "bg-emerald-500/20 text-emerald-400"
                            : ["FAILED", "BLOCKED", "CANCELLED", "TIMED_OUT"].includes(task.status)
                            ? "bg-red-500/20 text-red-400"
                            : "bg-blue-500/20 text-blue-400"
                        }`}
                      >
                        {task.status}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </section>
          </div>
        )}
      </div>
    </div>
  );
}

export default function CIMonitorPage() {
  return (
    <Suspense fallback={<div className="p-8 text-xs text-[#949494]">Loading CI monitor...</div>}>
      <CIMonitorContent />
    </Suspense>
  );
}
