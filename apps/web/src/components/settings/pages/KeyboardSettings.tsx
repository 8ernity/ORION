"use client";

import React, { useEffect, useMemo, useState } from "react";
import { RotateCcw, Search } from "lucide-react";
import { api } from "../../../lib/api-client";
import { useSettingsTheme } from "../../theme/ThemeProvider";
import { SettingsRow, SettingsSection } from "../SettingsPrimitives";

const ACTION_META: { id: string; label: string; desc: string }[] = [
  { id: "new_task", label: "New Task / Conversation", desc: "Clear composer and start a fresh bound session." },
  { id: "open_settings", label: "Open Settings", desc: "Open the full Settings workspace." },
  { id: "search_repositories", label: "Search Repositories", desc: "Jump to repository search and connections." },
  { id: "switch_chat_work", label: "Switch Chat / Work Mode", desc: "Toggle between discussion and autonomous execution." },
  { id: "open_command_palette", label: "Open Command Palette", desc: "Quickly jump between ORION views." },
  { id: "open_repo_explorer", label: "Open Repository Explorer", desc: "Inspect pinned repository files." },
  { id: "navigate_sessions_prev", label: "Previous Session", desc: "Move to the previous conversation." },
  { id: "navigate_sessions_next", label: "Next Session", desc: "Move to the next conversation." },
  { id: "focus_prompt_editor", label: "Focus Prompt Editor", desc: "Focus the main composer input." },
  { id: "toggle_sidebar", label: "Toggle Sidebar", desc: "Collapse or expand the secondary sidebar." },
  { id: "open_approval_queue", label: "Open Approval Queue", desc: "Review pending human approvals in Mission Control." },
];

function formatKeyEvent(e: KeyboardEvent): string | null {
  const key = e.key;
  if (["Control", "Shift", "Alt", "Meta"].includes(key)) return null;
  const parts: string[] = [];
  if (e.ctrlKey || e.metaKey) parts.push("Mod");
  if (e.altKey) parts.push("Alt");
  if (e.shiftKey) parts.push("Shift");
  const normalizedKey = key.length === 1 ? key.toUpperCase() : key;
  parts.push(normalizedKey);
  return parts.join("+");
}

export function KeyboardSettings({ highlightId }: { highlightId?: string | null }) {
  const { refreshShortcuts } = useSettingsTheme();
  const [bindings, setBindings] = useState<Record<string, string>>({});
  const [version, setVersion] = useState(1);
  const [filter, setFilter] = useState("");
  const [recordingId, setRecordingId] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => {
    void api
      .getMyShortcuts()
      .then((res) => {
        setBindings(res.bindings);
        setVersion(res.version);
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (!recordingId) return;
    const onKeyDown = async (e: KeyboardEvent) => {
      e.preventDefault();
      e.stopPropagation();
      if (e.key === "Escape") {
        setRecordingId(null);
        return;
      }
      const combo = formatKeyEvent(e);
      if (!combo) return;
      const targetId = recordingId;
      setRecordingId(null);
      setMsg(null);
      try {
        const res = await api.updateMyShortcuts({ [targetId]: combo }, version);
        setBindings(res.bindings);
        setVersion(res.version);
        await refreshShortcuts();
        setMsg({ ok: true, text: `Updated shortcut to ${combo}.` });
      } catch (err) {
        setMsg({ ok: false, text: err instanceof Error ? err.message : "Failed to save shortcut." });
      }
    };
    window.addEventListener("keydown", onKeyDown, true);
    return () => window.removeEventListener("keydown", onKeyDown, true);
  }, [recordingId, version, refreshShortcuts]);

  const filtered = useMemo(() => {
    const q = filter.trim().toLowerCase();
    if (!q) return ACTION_META;
    return ACTION_META.filter(
      (a) =>
        a.label.toLowerCase().includes(q) ||
        a.desc.toLowerCase().includes(q) ||
        (bindings[a.id] || "").toLowerCase().includes(q)
    );
  }, [filter, bindings]);

  const handleReset = async () => {
    setMsg(null);
    try {
      const res = await api.resetMyShortcuts();
      setBindings(res.bindings);
      setVersion(res.version);
      await refreshShortcuts();
      setMsg({ ok: true, text: "Restored default keyboard shortcuts." });
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : "Failed to reset shortcuts." });
    }
  };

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

      <div className="mb-4 flex items-center justify-between gap-3">
        <div className="relative flex-1 max-w-sm">
          <Search
            className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5"
            style={{ color: "var(--orion-text-secondary)" }}
          />
          <input
            type="text"
            placeholder="Filter shortcuts..."
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            className="w-full rounded-lg pl-8 pr-3 py-1.5 text-[13px] focus:outline-none"
            style={{
              backgroundColor: "var(--orion-input)",
              color: "var(--orion-text)",
              border: "1px solid var(--orion-border)",
            }}
          />
        </div>
        <button
          type="button"
          onClick={handleReset}
          className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium cursor-pointer"
          style={{ backgroundColor: "var(--orion-surface)", border: "1px solid var(--orion-border)" }}
        >
          <RotateCcw className="h-3.5 w-3.5" />
          <span>Reset to Defaults</span>
        </button>
      </div>

      <SettingsSection
        title="Command Bindings"
        description="Click a shortcut pill and press a new key combination. Reserved browser/OS shortcuts (e.g., Ctrl+W, Ctrl+R, Alt+F4) and duplicates are blocked."
      >
        {filtered.map((item, idx) => {
          const isRecording = recordingId === item.id;
          return (
            <SettingsRow
              key={item.id}
              id={idx === 0 ? "shortcut-bindings" : undefined}
              highlighted={highlightId === "shortcut-bindings" && idx === 0}
              label={item.label}
              description={item.desc}
            >
              <button
                type="button"
                onClick={() => setRecordingId(isRecording ? null : item.id)}
                className="rounded-lg px-3 py-1.5 text-xs font-mono cursor-pointer transition"
                style={{
                  backgroundColor: isRecording ? "var(--orion-accent)" : "var(--orion-surface)",
                  color: isRecording ? "var(--orion-accent-foreground)" : "var(--orion-text)",
                  border: "1px solid var(--orion-border)",
                }}
              >
                {isRecording ? "Press keys (Esc cancels)..." : bindings[item.id] || "Unassigned"}
              </button>
            </SettingsRow>
          );
        })}
      </SettingsSection>
    </div>
  );
}
