"use client";

import React, { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import {
  ArrowRight,
  Bot,
  Code2,
  Cpu,
  FileCode,
  FolderGit2,
  History,
  Play,
  RotateCcw,
  ShieldAlert,
  Sparkles,
  Terminal,
} from "lucide-react";
import { api } from "../lib/api-client";
import { RepositorySummary, SessionSummary } from "../types/contracts";

export default function OrionHomePage() {
  const router = useRouter();
  const [prompt, setPrompt] = useState("");
  const [model, setModel] = useState("claude-3-5-sonnet-latest");
  const [selectedRepo, setSelectedRepo] = useState<string>("");
  const [repos, setRepos] = useState<RepositorySummary[]>([]);
  const [mode, setMode] = useState("autonomous");
  const [permissionProfile, setPermissionProfile] = useState("standard");
  const [submitting, setSubmitting] = useState(false);
  const [recentSessions, setRecentSessions] = useState<SessionSummary[]>([]);
  const [loadingSessions, setLoadingSessions] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    loadInitialData();
  }, []);

  const loadInitialData = async () => {
    try {
      setLoadingSessions(true);
      const [sessionsList, reposList] = await Promise.all([
        api.listSessions().catch(() => []),
        api.listRepos("default-workspace").catch(() => []),
      ]);
      setRecentSessions(sessionsList.slice(0, 5));
      setRepos(reposList);
      if (reposList.length > 0) {
        setSelectedRepo(reposList[0].id);
      }
    } catch (err: unknown) {
      console.error("Initial load error", err);
    } finally {
      setLoadingSessions(false);
    }
  };

  const handleCreateSession = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (!prompt.trim() || submitting) return;

    try {
      setSubmitting(true);
      setError(null);
      const session = await api.createSession({
        title: prompt.trim().split("\n")[0].slice(0, 45) || "New Session",
        repo_id: selectedRepo || null,
        model,
        mode,
        permission_profile: permissionProfile,
        initial_prompt: prompt.trim(),
      });
      router.push(`/workspace/${session.id}`);
    } catch (err: any) {
      setError(err?.message || "Failed to create session");
      setSubmitting(false);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
      e.preventDefault();
      handleCreateSession();
    }
  };

  const promptChips = [
    { label: "Diagnose CI failure", prompt: "Inspect the latest CI failure logs, reproduce in sandbox, and propose a verified fix." },
    { label: "Implement Issue", prompt: "Implement the feature requested in issue #12, adding complete unit tests." },
    { label: "Security & Secret Audit", prompt: "Run AST and regex scanner across repository to check for secrets, vulnerable dependencies, and CWE patterns." },
    { label: "Run Test Suite", prompt: "Run pytest in the isolated sandbox, capture stdout/stderr and verify zero regressions." },
  ];

  return (
    <div className="flex-1 flex flex-col items-center justify-between p-6 overflow-y-auto bg-[#111113]">
      <div className="w-full max-w-3xl flex-1 flex flex-col justify-center items-center py-10">
        
        {/* Welcome Header */}
        <div className="text-center mb-8 flex flex-col items-center">
          <img src="/logo.png" alt="ORION Logo" className="h-16 w-16 mb-3 object-contain drop-shadow" />
          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-[#1c1c22] border border-[#2e2e36] text-xs font-mono text-violet-400 mb-3">
            <Sparkles className="h-3.5 w-3.5" />
            <span>Autonomous Software Engineering Workspace</span>
          </div>
          <h1 className="text-4xl font-semibold tracking-tight text-zinc-100 sm:text-5xl">
            Let&apos;s build something.
          </h1>
          <p className="mt-2 text-sm text-zinc-400">
            Pair with an autonomous agent inside an isolated sandbox. Real code, real tests, verifiable evidence.
          </p>
        </div>

        {/* Prompt Composer Box */}
        <div className="w-full rounded-2xl border border-[#2b2b32] bg-[#18181c] shadow-2xl transition-all focus-within:border-violet-500/70 focus-within:ring-2 focus-within:ring-violet-500/20">
          <div className="p-4">
            <textarea
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="What would you like to build, debug, or verify? (Press Ctrl+Enter to submit)"
              rows={3}
              className="w-full resize-none bg-transparent text-sm text-zinc-100 placeholder-zinc-500 focus:outline-none"
            />
          </div>

          {/* Quick Action Suggestion Chips */}
          <div className="px-4 pb-3 flex flex-wrap gap-1.5">
            {promptChips.map((chip) => (
              <button
                key={chip.label}
                type="button"
                onClick={() => setPrompt(chip.prompt)}
                className="rounded-full bg-[#222228] border border-[#2e2e38] px-2.5 py-1 text-[11px] text-zinc-300 hover:bg-[#2c2c36] hover:text-white transition active:scale-95"
              >
                {chip.label}
              </button>
            ))}
          </div>

          {/* Composer Footer & Options */}
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[#26262c] px-4 py-2.5 bg-[#141416] rounded-b-2xl">
            <div className="flex flex-wrap items-center gap-2 text-xs">
              
              {/* Model Picker */}
              <div className="flex items-center gap-1.5 rounded-lg border border-[#2a2a32] bg-[#1c1c20] px-2.5 py-1 text-zinc-300">
                <Cpu className="h-3.5 w-3.5 text-violet-400" />
                <select
                  value={model}
                  onChange={(e) => setModel(e.target.value)}
                  className="bg-transparent text-xs text-zinc-200 focus:outline-none cursor-pointer"
                >
                  <option value="claude-3-5-sonnet-latest" className="bg-[#18181c]">Claude 3.5 Sonnet</option>
                  <option value="gpt-4o" className="bg-[#18181c]">GPT-4o</option>
                  <option value="deepseek-v3" className="bg-[#18181c]">DeepSeek-V3</option>
                  <option value="local-ollama" className="bg-[#18181c]">Local / Ollama</option>
                </select>
              </div>

              {/* Execution Mode */}
              <div className="flex items-center gap-1.5 rounded-lg border border-[#2a2a32] bg-[#1c1c20] px-2.5 py-1 text-zinc-300">
                <Bot className="h-3.5 w-3.5 text-emerald-400" />
                <select
                  value={mode}
                  onChange={(e) => setMode(e.target.value)}
                  className="bg-transparent text-xs text-zinc-200 focus:outline-none cursor-pointer"
                >
                  <option value="autonomous" className="bg-[#18181c]">Autonomous Fix</option>
                  <option value="pair" className="bg-[#18181c]">Interactive Pair</option>
                  <option value="plan_only" className="bg-[#18181c]">Plan Only</option>
                  <option value="review" className="bg-[#18181c]">Code Review</option>
                </select>
              </div>

              {/* Repository Selector (if available) */}
              {repos.length > 0 && (
                <div className="flex items-center gap-1.5 rounded-lg border border-[#2a2a32] bg-[#1c1c20] px-2.5 py-1 text-zinc-300">
                  <FolderGit2 className="h-3.5 w-3.5 text-blue-400" />
                  <select
                    value={selectedRepo}
                    onChange={(e) => setSelectedRepo(e.target.value)}
                    className="bg-transparent text-xs text-zinc-200 focus:outline-none cursor-pointer"
                  >
                    {repos.map((r) => (
                      <option key={r.id} value={r.id} className="bg-[#18181c]">
                        {r.full_name}
                      </option>
                    ))}
                  </select>
                </div>
              )}
            </div>

            {/* Submit Button */}
            <button
              onClick={() => handleCreateSession()}
              disabled={submitting || !prompt.trim()}
              className="flex items-center gap-1.5 rounded-lg bg-violet-600 px-4 py-1.5 text-xs font-medium text-white shadow-md hover:bg-violet-500 disabled:opacity-40 disabled:hover:bg-violet-600 transition active:scale-95"
            >
              {submitting ? (
                <span>Initializing...</span>
              ) : (
                <>
                  <span>Start Session</span>
                  <ArrowRight className="h-3.5 w-3.5" />
                </>
              )}
            </button>
          </div>
        </div>

        {error && (
          <div className="mt-3 w-full rounded-lg bg-red-500/10 border border-red-500/30 px-3 py-2 text-xs text-red-400">
            {error}
          </div>
        )}

        {/* Previous Sessions Shelf */}
        {recentSessions.length > 0 && (
          <div className="w-full mt-10">
            <div className="flex items-center justify-between mb-3 px-1">
              <span className="text-xs font-medium text-zinc-400 uppercase tracking-wider flex items-center gap-1.5">
                <History className="h-3.5 w-3.5" />
                Resume Recent Sessions
              </span>
              <button
                onClick={() => router.push("/workspace")}
                className="text-xs text-violet-400 hover:text-violet-300 transition"
              >
                Open Latest Workspace &rarr;
              </button>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              {recentSessions.map((s) => (
                <div
                  key={s.id}
                  onClick={() => router.push(`/workspace/${s.id}`)}
                  className="group flex flex-col justify-between p-3.5 rounded-xl border border-[#24242a] bg-[#16161a] hover:border-violet-500/50 hover:bg-[#1a1a20] transition cursor-pointer"
                >
                  <div className="flex items-start justify-between gap-2">
                    <span className="text-xs font-medium text-zinc-200 group-hover:text-violet-300 line-clamp-1">
                      {s.title}
                    </span>
                    <span className="text-[10px] uppercase font-mono px-1.5 py-0.5 rounded bg-zinc-800 text-zinc-400 shrink-0">
                      {s.mode}
                    </span>
                  </div>
                  <div className="flex items-center justify-between mt-3 text-[11px] text-zinc-500">
                    <span className="font-mono">{new Date(s.updated_at).toLocaleDateString()}</span>
                    <span className="flex items-center gap-1 text-zinc-400 group-hover:text-zinc-200">
                      Resume <ArrowRight className="h-3 w-3" />
                    </span>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

      </div>

      {/* Footer Info */}
      <footer className="w-full max-w-3xl border-t border-[#222226] pt-4 pb-2 flex items-center justify-between text-[11px] text-zinc-500">
        <div className="flex items-center gap-4">
          <span>Sandbox Isolation Active</span>
          <span>Policy Enforcement: R0-R4</span>
          <span>Draft PRs Only</span>
        </div>
        <div className="font-mono">ORION v0.3.0</div>
      </footer>
    </div>
  );
}
