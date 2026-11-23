"use client";

import React, { useEffect, useState } from "react";
import { PageHeader } from "../../components/layout/PageHeader";
import {
  CheckCircle2,
  XCircle,
  Clock,
  AlertTriangle,
  RotateCcw,
  GitBranch,
} from "lucide-react";
import { api } from "../../lib/api-client";
import { ApprovalRequest, TaskSummary } from "../../types/contracts";

export default function PullRequestsPage() {
  const [approvals, setApprovals] = useState<ApprovalRequest[]>([]);
  const [tasks, setTasks] = useState<TaskSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [actionLoading, setActionLoading] = useState<string | null>(null);
  const [filter, setFilter] = useState<"all" | "pending" | "resolved">("all");
  const [message, setMessage] = useState<string | null>(null);

  const loadData = async () => {
    try {
      setLoading(true);
      const [apprs, tlist] = await Promise.all([
        api.listApprovals().catch(() => []),
        api.listTasks().catch(() => []),
      ]);
      setApprovals(apprs);
      setTasks(tlist);
    } catch (err) {
      console.error("Failed to load pull requests data", err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    const timer = setTimeout(() => { void loadData(); }, 0);
    return () => clearTimeout(timer);
  }, []);

  const handleDecision = async (
    approvalId: string,
    decision: "approved" | "rejected"
  ) => {
    try {
      setActionLoading(approvalId);
      await api.decideApproval(approvalId, decision, `Manual ${decision} via Pull Requests Hub`);
      setMessage(`Successfully ${decision} action.`);
      await loadData();
    } catch (err) {
      setMessage(`Decision error: ${(err as Error).message}`);
    } finally {
      setActionLoading(null);
    }
  };

  // Find PR-related tasks (e.g. CI_REPAIR, ISSUE_TO_PR, DEPENDENCY_UPDATE)
  const prTasks = tasks.filter(
    (t) =>
      ["CI_REPAIR", "ISSUE_TO_PR", "DEPENDENCY_UPDATE"].includes(t.workflow_type) ||
      t.status === "AWAITING_APPROVAL"
  );

  const pendingApprovals = approvals.filter((a) => a.status === "pending");
  const resolvedApprovals = approvals.filter((a) => a.status !== "pending");

  const displayedApprovals =
    filter === "all"
      ? approvals
      : filter === "pending"
      ? pendingApprovals
      : resolvedApprovals;

  return (
    <div
      className="flex h-screen flex-1 flex-col overflow-hidden"
      style={{ backgroundColor: "var(--orion-bg)", color: "var(--orion-text)" }}
    >
      <PageHeader
        title="Pull Requests & Approvals"
        subtitle="Autonomous Draft PR governance & verification gate"
        actions={
          <>
            <div
              className="flex items-center rounded-lg border p-0.5 text-xs"
              style={{
                backgroundColor: "var(--orion-input)",
                borderColor: "var(--orion-border)",
              }}
            >
              {(["all", "pending", "resolved"] as const).map((tab) => {
                const active = filter === tab;
                const count =
                  tab === "all"
                    ? approvals.length
                    : tab === "pending"
                    ? pendingApprovals.length
                    : resolvedApprovals.length;
                const label = tab.charAt(0).toUpperCase() + tab.slice(1);
                return (
                  <button
                    key={tab}
                    onClick={() => setFilter(tab)}
                    className="rounded-md px-2.5 py-1 font-medium transition"
                    style={{
                      backgroundColor: active ? "var(--orion-surface-hover)" : "transparent",
                      color: active ? "var(--orion-text)" : "var(--orion-text-secondary)",
                    }}
                  >
                    {label} ({count})
                  </button>
                );
              })}
            </div>

            <button
              onClick={loadData}
              disabled={loading}
              className="flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition hover:opacity-90"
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

      {/* Main Content */}
      <div className="flex-1 overflow-y-auto p-6 space-y-6">
        {/* Section 1: Pending Approvals Queue */}
        <div>
          <div className="flex items-center justify-between mb-3">
            <div className="flex items-center gap-2">
              <Clock className="h-4 w-4 text-amber-400" />
              <h2 className="text-xs font-semibold text-zinc-300 uppercase tracking-wider">
                Approval Queue (Draft PRs & Sensitive Tools)
              </h2>
            </div>
            <span className="text-xs text-zinc-500">
              {pendingApprovals.length} action(s) requiring human sign-off
            </span>
          </div>

          {displayedApprovals.length === 0 ? (
            <div className="p-8 rounded-xl border border-[#222226] bg-[#141416] text-center text-xs text-zinc-500">
              No approval requests match the current filter.
            </div>
          ) : (
            <div className="space-y-3">
              {displayedApprovals.map((appr) => {
                const isPending = appr.status === "pending";
                return (
                  <div
                    key={appr.id}
                    className={`p-4 rounded-xl border transition ${
                      isPending
                        ? "border-amber-500/30 bg-[#171511]"
                        : "border-[#24242a] bg-[#141416]"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-4 mb-2">
                      <div className="flex items-center gap-2.5">
                        {isPending ? (
                          <AlertTriangle className="h-4 w-4 text-amber-400" />
                        ) : appr.status === "approved" ? (
                          <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                        ) : (
                          <XCircle className="h-4 w-4 text-red-400" />
                        )}
                        <span className="text-xs font-semibold text-zinc-100 font-mono">
                          {appr.proposed_tool}
                        </span>
                        <span className="rounded bg-zinc-800 px-2 py-0.5 text-[10px] font-mono text-zinc-400">
                          Risk: {appr.risk_class}
                        </span>
                      </div>

                      <div className="flex items-center gap-2">
                        <span
                          className={`px-2 py-0.5 rounded text-[10px] font-mono uppercase ${
                            isPending
                              ? "bg-amber-500/20 text-amber-300"
                              : appr.status === "approved"
                              ? "bg-emerald-500/20 text-emerald-300"
                              : "bg-red-500/20 text-red-300"
                          }`}
                        >
                          {appr.status}
                        </span>

                        {isPending && (
                          <div className="flex items-center gap-1.5 ml-2">
                            <button
                              onClick={() => handleDecision(appr.id, "approved")}
                              disabled={actionLoading === appr.id}
                              className="px-2.5 py-1 rounded bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-medium transition disabled:opacity-50"
                            >
                              Approve
                            </button>
                            <button
                              onClick={() => handleDecision(appr.id, "rejected")}
                              disabled={actionLoading === appr.id}
                              className="px-2.5 py-1 rounded bg-red-600/30 border border-red-500/50 hover:bg-red-600/40 text-red-300 text-xs font-medium transition disabled:opacity-50"
                            >
                              Reject
                            </button>
                          </div>
                        )}
                      </div>
                    </div>

                    <p className="text-xs text-zinc-300">{appr.reason}</p>

                    <div className="mt-3 flex items-center justify-between text-[11px] text-zinc-500 font-mono border-t border-zinc-800/60 pt-2">
                      <span>Run ID: {appr.run_id?.slice(0, 8)}...</span>
                      <span>Argument Hash: {appr.argument_hash?.slice(0, 12)}...</span>
                      <span>Expires: {new Date(appr.expires_at).toLocaleString()}</span>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Section 2: Autonomous Engineering Pull Requests */}
        <div>
          <div className="flex items-center justify-between mb-3">
            <div className="flex items-center gap-2">
              <GitBranch className="h-4 w-4 text-[#949494]" />
              <h2 className="text-xs font-semibold text-[#949494] uppercase tracking-wider">
                Automated Pull Request Workflows
              </h2>
            </div>
            <span className="text-xs text-[#666666]">{prTasks.length} PR workflow(s) recorded</span>
          </div>

          {prTasks.length === 0 ? (
            <div className="p-8 rounded-xl border border-[#303030] bg-[#202020] text-center text-xs text-[#666666]">
              No automated PR tasks recorded yet. Launch an autonomous session from Home.
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {prTasks.map((t) => (
                <div
                  key={t.task_id}
                  className="p-4 rounded-xl border border-[#303030] bg-[#202020] flex flex-col justify-between"
                >
                  <div>
                    <div className="flex items-center justify-between mb-2">
                      <span className="text-[10px] font-mono uppercase px-2 py-0.5 rounded bg-[#262626] text-[#F5F5F5] border border-[#383838]">
                        {t.workflow_type}
                      </span>
                      <span
                        className={`text-[10px] font-mono px-2 py-0.5 rounded ${
                          t.status === "SUCCEEDED"
                            ? "bg-emerald-500/20 text-emerald-400"
                            : t.status === "AWAITING_APPROVAL"
                            ? "bg-amber-500/20 text-amber-400"
                            : "bg-blue-500/20 text-blue-400"
                        }`}
                      >
                        {t.status}
                      </span>
                    </div>
                    <p className="text-xs font-medium text-zinc-200 line-clamp-2">{t.objective}</p>
                  </div>

                  <div className="mt-4 pt-3 border-t border-[#222226] flex items-center justify-between text-[11px] text-zinc-500 font-mono">
                    <span>Task: {t.task_id.slice(0, 8)}...</span>
                    <span>{new Date(t.created_at).toLocaleDateString()}</span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
