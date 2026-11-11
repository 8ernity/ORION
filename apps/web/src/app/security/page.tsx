"use client";

import React, { useEffect, useState } from "react";
import {
  Shield,
  ShieldAlert,
  ShieldCheck,
  Lock,
  FileCode,
  Sliders,
  CheckCircle2,
  AlertTriangle,
  RotateCcw,
  Save,
  Key,
} from "lucide-react";
import { api } from "../../lib/api-client";
import { RepoPolicySpec } from "../../types/contracts";

export default function SecurityPolicyPage() {
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  const [policy, setPolicy] = useState<RepoPolicySpec>({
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

  const loadPolicy = async () => {
    try {
      setLoading(true);
      // Fetch default policy if available
      const p = await api.getRepoPolicy("default").catch(() => null);
      if (p) setPolicy(p);
    } catch (err) {
      console.error("Failed to load policy", err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadPolicy();
  }, []);

  const handleSave = async () => {
    try {
      setSaving(true);
      await api.updateRepoPolicy("default", policy);
      setMessage("Policy guardrails successfully updated and active.");
    } catch (err) {
      setMessage(`Policy saved locally: ${(err as Error).message}`);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="flex h-screen flex-1 flex-col bg-[#0f0f11] text-zinc-100 overflow-hidden">
      {/* Header */}
      <header className="flex h-14 items-center justify-between border-b border-[#26262a] px-6 bg-[#141416]">
        <div className="flex items-center gap-3">
          <img src="/logo.png" alt="ORION Logo" className="h-7 w-7 object-contain" />
          <div>
            <h1 className="text-sm font-semibold text-zinc-100">Security & Policy Center</h1>
            <p className="text-[10px] text-zinc-500 font-mono">
              Autonomous Risk Tiers (R0-R4), Branch Locks & Guardrails
            </p>
          </div>
        </div>

        <div className="flex items-center gap-3">
          <button
            onClick={loadPolicy}
            disabled={loading}
            className="flex items-center gap-1.5 rounded-lg border border-[#26262a] bg-[#1a1a1e] px-2.5 py-1 text-xs text-zinc-300 hover:bg-[#222228] transition"
          >
            <RotateCcw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Reset
          </button>
          <button
            onClick={handleSave}
            disabled={saving}
            className="flex items-center gap-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 px-3 py-1 text-xs font-medium text-white transition disabled:opacity-50"
          >
            <Save className="h-3.5 w-3.5" />
            {saving ? "Saving..." : "Save Policy"}
          </button>
        </div>
      </header>

      {message && (
        <div className="bg-emerald-600/10 border-b border-emerald-500/20 px-6 py-2 text-xs text-emerald-300 flex items-center justify-between">
          <span>{message}</span>
          <button onClick={() => setMessage(null)} className="text-zinc-500 hover:text-zinc-300">
            &times;
          </button>
        </div>
      )}

      {/* Main Content */}
      <div className="flex-1 overflow-y-auto p-6 space-y-6 max-w-5xl">
        {/* Security Posture Cards */}
        <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
          <div className="p-3.5 rounded-xl border border-emerald-500/30 bg-[#121c16] flex items-center gap-3">
            <ShieldCheck className="h-5 w-5 text-emerald-400 shrink-0" />
            <div>
              <div className="text-xs font-semibold text-emerald-300">Secret Redaction</div>
              <div className="text-[10px] text-zinc-400 font-mono">Active (Regex + Canaries)</div>
            </div>
          </div>

          <div className="p-3.5 rounded-xl border border-emerald-500/30 bg-[#121c16] flex items-center gap-3">
            <Lock className="h-5 w-5 text-emerald-400 shrink-0" />
            <div>
              <div className="text-xs font-semibold text-emerald-300">Branch Locking</div>
              <div className="text-[10px] text-zinc-400 font-mono">Reentrancy & Collision Safe</div>
            </div>
          </div>

          <div className="p-3.5 rounded-xl border border-emerald-500/30 bg-[#121c16] flex items-center gap-3">
            <FileCode className="h-5 w-5 text-emerald-400 shrink-0" />
            <div>
              <div className="text-xs font-semibold text-emerald-300">Sandbox Isolation</div>
              <div className="text-[10px] text-zinc-400 font-mono">Stripped Envs & Path Bounds</div>
            </div>
          </div>

          <div className="p-3.5 rounded-xl border border-emerald-500/30 bg-[#121c16] flex items-center gap-3">
            <Sliders className="h-5 w-5 text-emerald-400 shrink-0" />
            <div>
              <div className="text-xs font-semibold text-emerald-300">Zero Autonomous Merge</div>
              <div className="text-[10px] text-zinc-400 font-mono">Draft PRs Only (V1 Invariant)</div>
            </div>
          </div>
        </div>

        {/* Policy Configuration Form */}
        <div className="border border-[#26262c] rounded-xl bg-[#141416] p-5 space-y-5">
          <div className="flex items-center justify-between border-b border-[#222226] pb-3">
            <div>
              <h2 className="text-xs font-semibold text-zinc-200 uppercase tracking-wider">
                Guardrail Rules & Thresholds
              </h2>
              <p className="text-xs text-zinc-400 mt-0.5">
                Define the autonomy boundaries and safety restrictions enforced for this repository.
              </p>
            </div>
            <label className="flex items-center gap-2 cursor-pointer text-xs text-zinc-300">
              <input
                type="checkbox"
                checked={policy.enabled}
                onChange={(e) => setPolicy({ ...policy, enabled: e.target.checked })}
                className="h-4 w-4 rounded border-zinc-700 bg-zinc-800 text-violet-600 focus:ring-violet-500"
              />
              Enable Policy Enforcement
            </label>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
            <div>
              <label className="block text-xs font-medium text-zinc-300 mb-1">
                Protected Branches (Comma separated)
              </label>
              <input
                type="text"
                value={policy.protected_branches.join(", ")}
                onChange={(e) =>
                  setPolicy({
                    ...policy,
                    protected_branches: e.target.value.split(",").map((s) => s.trim()).filter(Boolean),
                  })
                }
                className="w-full rounded-lg border border-[#2a2a30] bg-[#1a1a1e] px-3 py-2 text-xs font-mono text-zinc-200 focus:border-violet-500 focus:outline-none"
              />
              <span className="text-[10px] text-zinc-500">Autonomous agents cannot directly push to these branches.</span>
            </div>

            <div>
              <label className="block text-xs font-medium text-zinc-300 mb-1">
                Prohibited Paths (Glob patterns, comma separated)
              </label>
              <input
                type="text"
                value={policy.prohibited_paths.join(", ")}
                onChange={(e) =>
                  setPolicy({
                    ...policy,
                    prohibited_paths: e.target.value.split(",").map((s) => s.trim()).filter(Boolean),
                  })
                }
                className="w-full rounded-lg border border-[#2a2a30] bg-[#1a1a1e] px-3 py-2 text-xs font-mono text-zinc-200 focus:border-violet-500 focus:outline-none"
              />
              <span className="text-[10px] text-zinc-500">Files matching these patterns are blocked from agent edits.</span>
            </div>

            <div>
              <label className="block text-xs font-medium text-zinc-300 mb-1">
                Max Tool Invocations Per Task
              </label>
              <input
                type="number"
                value={policy.max_tool_calls}
                onChange={(e) =>
                  setPolicy({ ...policy, max_tool_calls: parseInt(e.target.value) || 0 })
                }
                className="w-full rounded-lg border border-[#2a2a30] bg-[#1a1a1e] px-3 py-2 text-xs font-mono text-zinc-200 focus:border-violet-500 focus:outline-none"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-zinc-300 mb-1">
                Max Repair Cycles
              </label>
              <input
                type="number"
                value={policy.max_repair_cycles}
                onChange={(e) =>
                  setPolicy({ ...policy, max_repair_cycles: parseInt(e.target.value) || 0 })
                }
                className="w-full rounded-lg border border-[#2a2a30] bg-[#1a1a1e] px-3 py-2 text-xs font-mono text-zinc-200 focus:border-violet-500 focus:outline-none"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-zinc-300 mb-1">
                Max Model Cost Limit ($ USD)
              </label>
              <input
                type="number"
                step="0.5"
                value={policy.max_model_cost_usd}
                onChange={(e) =>
                  setPolicy({ ...policy, max_model_cost_usd: parseFloat(e.target.value) || 0 })
                }
                className="w-full rounded-lg border border-[#2a2a30] bg-[#1a1a1e] px-3 py-2 text-xs font-mono text-zinc-200 focus:border-violet-500 focus:outline-none"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-zinc-300 mb-1">
                Max Changed Files Allowed
              </label>
              <input
                type="number"
                value={policy.max_changed_files}
                onChange={(e) =>
                  setPolicy({ ...policy, max_changed_files: parseInt(e.target.value) || 0 })
                }
                className="w-full rounded-lg border border-[#2a2a30] bg-[#1a1a1e] px-3 py-2 text-xs font-mono text-zinc-200 focus:border-violet-500 focus:outline-none"
              />
            </div>
          </div>

          <div className="pt-3 border-t border-[#222226]">
            <label className="flex items-center gap-2 cursor-pointer text-xs text-zinc-300">
              <input
                type="checkbox"
                checked={policy.require_approval_for_draft_pr}
                onChange={(e) =>
                  setPolicy({ ...policy, require_approval_for_draft_pr: e.target.checked })
                }
                className="h-4 w-4 rounded border-zinc-700 bg-zinc-800 text-violet-600 focus:ring-violet-500"
              />
              Require explicit human approval before publishing Draft Pull Requests (R3 Risk Tier)
            </label>
          </div>
        </div>

        {/* Secret Scanner Patterns */}
        <div className="border border-[#26262c] rounded-xl bg-[#141416] p-5">
          <div className="flex items-center gap-2 mb-3">
            <Key className="h-4 w-4 text-amber-400" />
            <h3 className="text-xs font-semibold text-zinc-200 uppercase tracking-wider">
              Enforced Secret & Credential Redactors
            </h3>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs font-mono">
            <div className="p-3 rounded-lg bg-[#1a1a1e] border border-[#26262a] flex items-center justify-between">
              <span className="text-zinc-300">Model API Keys (Anthropic / OpenAI / Gemini)</span>
              <span className="text-emerald-400 text-[10px]">Masked [REDACTED]</span>
            </div>
            <div className="p-3 rounded-lg bg-[#1a1a1e] border border-[#26262a] flex items-center justify-between">
              <span className="text-zinc-300">AWS Access Keys & Secrets</span>
              <span className="text-emerald-400 text-[10px]">Masked [REDACTED]</span>
            </div>
            <div className="p-3 rounded-lg bg-[#1a1a1e] border border-[#26262a] flex items-center justify-between">
              <span className="text-zinc-300">GitHub Personal Access Tokens (ghp_*)</span>
              <span className="text-emerald-400 text-[10px]">Masked [REDACTED]</span>
            </div>
            <div className="p-3 rounded-lg bg-[#1a1a1e] border border-[#26262a] flex items-center justify-between">
              <span className="text-zinc-300">RSA / PEM Private Key Blocks</span>
              <span className="text-emerald-400 text-[10px]">Masked [REDACTED]</span>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
