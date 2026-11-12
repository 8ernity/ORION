"use client";

import React, { useState } from "react";
import {
  X,
  Settings,
  Cpu,
  FolderGit2,
  ShieldCheck,
  User,
  Sliders,
  Check,
  ExternalLink,
} from "lucide-react";

interface SettingsModalProps {
  isOpen: boolean;
  onClose: () => void;
}

export function SettingsModal({ isOpen, onClose }: SettingsModalProps) {
  const [activeTab, setActiveTab] = useState<"general" | "models" | "github" | "security">("general");
  const [defaultMode, setDefaultMode] = useState("work");
  const [defaultModel, setDefaultModel] = useState("gemini:gemini-2.0-flash");
  const [autoSave, setAutoSave] = useState(true);

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4">
      <div
        className="w-full max-w-2xl rounded-xl border border-[#303030] bg-[#202020] text-[#F5F5F5] shadow-2xl flex flex-col max-h-[85vh] overflow-hidden animate-in fade-in zoom-in-95 duration-150"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex h-12 items-center justify-between px-5 border-b border-[#303030]">
          <div className="flex items-center gap-2">
            <Settings className="h-4 w-4 text-[#949494]" />
            <span className="text-sm font-medium text-[#F5F5F5]">Settings</span>
          </div>
          <button
            onClick={onClose}
            className="rounded p-1 text-[#949494] hover:bg-[#2D2D2D] hover:text-[#F5F5F5] transition"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Modal Body */}
        <div className="flex flex-1 overflow-hidden min-h-[380px]">
          {/* Navigation Sub-menu */}
          <div className="w-48 border-r border-[#303030] bg-[#1D1D1D] p-2 space-y-1">
            <button
              onClick={() => setActiveTab("general")}
              className={`flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-xs font-medium transition ${
                activeTab === "general"
                  ? "bg-[#383838] text-[#F5F5F5]"
                  : "text-[#949494] hover:bg-[#2D2D2D] hover:text-[#F5F5F5]"
              }`}
            >
              <Sliders className="h-3.5 w-3.5" />
              <span>General</span>
            </button>
            <button
              onClick={() => setActiveTab("models")}
              className={`flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-xs font-medium transition ${
                activeTab === "models"
                  ? "bg-[#383838] text-[#F5F5F5]"
                  : "text-[#949494] hover:bg-[#2D2D2D] hover:text-[#F5F5F5]"
              }`}
            >
              <Cpu className="h-3.5 w-3.5" />
              <span>AI Providers</span>
            </button>
            <button
              onClick={() => setActiveTab("github")}
              className={`flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-xs font-medium transition ${
                activeTab === "github"
                  ? "bg-[#383838] text-[#F5F5F5]"
                  : "text-[#949494] hover:bg-[#2D2D2D] hover:text-[#F5F5F5]"
              }`}
            >
              <FolderGit2 className="h-3.5 w-3.5" />
              <span>GitHub</span>
            </button>
            <button
              onClick={() => setActiveTab("security")}
              className={`flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-xs font-medium transition ${
                activeTab === "security"
                  ? "bg-[#383838] text-[#F5F5F5]"
                  : "text-[#949494] hover:bg-[#2D2D2D] hover:text-[#F5F5F5]"
              }`}
            >
              <ShieldCheck className="h-3.5 w-3.5" />
              <span>Security & Policies</span>
            </button>
          </div>

          {/* Tab Content Panel */}
          <div className="flex-1 overflow-y-auto p-5 text-xs text-[#C7C7C7] space-y-5">
            {activeTab === "general" && (
              <>
                <div>
                  <h3 className="text-sm font-medium text-[#F5F5F5] mb-1">General Preferences</h3>
                  <p className="text-[#949494]">Configure default behavior for ORION autonomous tasks.</p>
                </div>

                <div className="space-y-4 pt-2">
                  <div className="flex items-center justify-between pb-3 border-b border-[#303030]">
                    <div>
                      <div className="text-[#F5F5F5] font-medium">Default Mode</div>
                      <div className="text-[#949494] text-[11px]">Primary operating mode on startup.</div>
                    </div>
                    <select
                      value={defaultMode}
                      onChange={(e) => setDefaultMode(e.target.value)}
                      className="rounded-lg border border-[#303030] bg-[#262626] px-3 py-1.5 text-xs text-[#F5F5F5] focus:outline-none"
                    >
                      <option value="chat">Chat (Discussion & Advice)</option>
                      <option value="work">Work (Autonomous Coding)</option>
                    </select>
                  </div>

                  <div className="flex items-center justify-between pb-3 border-b border-[#303030]">
                    <div>
                      <div className="text-[#F5F5F5] font-medium">Editor Auto-save</div>
                      <div className="text-[#949494] text-[11px]">Automatically save modified files before test runs.</div>
                    </div>
                    <button
                      onClick={() => setAutoSave(!autoSave)}
                      className={`relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full transition-colors ${
                        autoSave ? "bg-[#F5F5F5]" : "bg-[#383838]"
                      }`}
                    >
                      <span
                        className={`pointer-events-none inline-block h-4 w-4 transform rounded-full bg-[#171717] shadow-lg ring-0 transition duration-200 ease-in-out mt-0.5 ml-0.5 ${
                          autoSave ? "translate-x-4" : "translate-x-0"
                        }`}
                      />
                    </button>
                  </div>

                  <div>
                    <div className="text-[#F5F5F5] font-medium mb-1">Interface Appearance</div>
                    <div className="text-[#949494] text-[11px] mb-2">Neutral monochromatic dark desktop theme.</div>
                    <div className="rounded-lg border border-[#303030] bg-[#262626] p-3 text-[11px] text-[#949494] flex items-center justify-between">
                      <span>ChatGPT-inspired desktop dark theme active</span>
                      <span className="flex items-center gap-1 text-[#4CAF74]">
                        <Check className="h-3 w-3" /> Enabled
                      </span>
                    </div>
                  </div>
                </div>
              </>
            )}

            {activeTab === "models" && (
              <>
                <div className="flex items-center justify-between">
                  <div>
                    <h3 className="text-sm font-medium text-[#F5F5F5] mb-1">Configured AI Providers</h3>
                    <p className="text-[#949494]">Multi-provider routing and token budget controls.</p>
                  </div>
                  <a
                    href="/integrations"
                    className="inline-flex items-center gap-1 rounded-lg border border-[#303030] bg-[#262626] px-2.5 py-1 text-xs text-[#F5F5F5] hover:bg-[#2D2D2D] transition"
                  >
                    <span>Manage Keys</span>
                    <ExternalLink className="h-3 w-3" />
                  </a>
                </div>

                <div className="space-y-2 pt-2">
                  {[
                    { name: "Google Gemini", model: "gemini-2.0-flash", status: "Active in .env" },
                    { name: "Groq", model: "llama-3.3-70b-versatile", status: "Active in .env" },
                    { name: "OpenRouter", model: "anthropic/claude-3.5-sonnet", status: "Active in .env" },
                    { name: "Cloudflare Workers AI", model: "@cf/meta/llama-3.1-70b-instruct", status: "Active in .env" },
                    { name: "Ollama (Local)", model: "llama3.2:latest", status: "Ready (localhost:11434)" },
                  ].map((prov) => (
                    <div
                      key={prov.name}
                      className="flex items-center justify-between rounded-lg border border-[#303030] bg-[#262626] p-3"
                    >
                      <div>
                        <div className="text-[#F5F5F5] font-medium">{prov.name}</div>
                        <div className="text-[#949494] text-[11px]">Default: {prov.model}</div>
                      </div>
                      <span className="text-[11px] text-[#4CAF74] bg-[#4CAF74]/10 px-2 py-0.5 rounded">
                        {prov.status}
                      </span>
                    </div>
                  ))}
                </div>
              </>
            )}

            {activeTab === "github" && (
              <>
                <div>
                  <h3 className="text-sm font-medium text-[#F5F5F5] mb-1">GitHub Integration</h3>
                  <p className="text-[#949494]">Repository automation via GitHub App or Personal Access Token.</p>
                </div>

                <div className="space-y-3 pt-2">
                  <div className="rounded-lg border border-[#303030] bg-[#262626] p-3 space-y-1">
                    <div className="text-[#F5F5F5] font-medium">Git Data API Commit & Push</div>
                    <p className="text-[11px] text-[#949494]">
                      ORION uses GitHub Git Data API (Blobs, Trees, Commits, Refs) to commit code directly to isolated task branches.
                    </p>
                  </div>

                  <div className="rounded-lg border border-[#303030] bg-[#262626] p-3 space-y-1">
                    <div className="text-[#F5F5F5] font-medium">Draft Pull Requests</div>
                    <p className="text-[11px] text-[#949494]">
                      All code changes open strictly as Draft PRs for human peer review.
                    </p>
                  </div>
                </div>
              </>
            )}

            {activeTab === "security" && (
              <>
                <div>
                  <h3 className="text-sm font-medium text-[#F5F5F5] mb-1">Security & Invariants</h3>
                  <p className="text-[#949494]">Core policy firewall invariants enforced on all tasks.</p>
                </div>

                <div className="space-y-2 pt-2">
                  {[
                    { rule: "R0: No Direct Push", desc: "Direct pushes to main/master/release branches are strictly blocked." },
                    { rule: "R1: No Self-Approval", desc: "Agent is hard-blocked from approving or merging its own pull requests." },
                    { rule: "R2: Path Containment", desc: "Path traversal (../) outside workspace root is blocked and terminated." },
                    { rule: "R3: Tool Sandboxing", desc: "Destructive file mutations are disabled in read-only and plan-only modes." },
                    { rule: "R4: Hash Approvals", desc: "Critical external actions require cryptographically verified human approvals." },
                  ].map((r) => (
                    <div
                      key={r.rule}
                      className="rounded-lg border border-[#303030] bg-[#262626] p-2.5"
                    >
                      <div className="text-[#F5F5F5] font-medium">{r.rule}</div>
                      <div className="text-[#949494] text-[11px]">{r.desc}</div>
                    </div>
                  ))}
                </div>
              </>
            )}
          </div>
        </div>

        {/* Footer */}
        <div className="flex h-12 items-center justify-between px-5 border-t border-[#303030] bg-[#1D1D1D]">
          <span className="text-[11px] text-[#666666] font-mono">ORION v0.3.0 Desktop</span>
          <button
            onClick={onClose}
            className="rounded-lg bg-[#F5F5F5] px-3.5 py-1.5 text-xs font-medium text-[#171717] hover:bg-[#E5E5E5] transition"
          >
            Done
          </button>
        </div>
      </div>
    </div>
  );
}
