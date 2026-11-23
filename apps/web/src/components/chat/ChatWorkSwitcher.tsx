"use client";

import React from "react";

interface ChatWorkSwitcherProps {
  mode: "chat" | "work";
  onChange: (mode: "chat" | "work") => void;
}

export function ChatWorkSwitcher({ mode, onChange }: ChatWorkSwitcherProps) {
  return (
    <div
      role="tablist"
      aria-label="Conversation mode"
      className="inline-flex items-center rounded-full border p-0.5"
      style={{
        backgroundColor: "var(--orion-surface)",
        borderColor: "var(--orion-border)",
      }}
    >
      {(["chat", "work"] as const).map((tab) => {
        const active = mode === tab;
        return (
          <button
            key={tab}
            type="button"
            role="tab"
            aria-selected={active}
            onClick={() => onChange(tab)}
            className="rounded-full px-4 py-1 text-[12.5px] font-medium transition duration-150 cursor-pointer focus:outline-none focus-visible:ring-2"
            style={
              active
                ? {
                    backgroundColor: "var(--orion-surface-selected)",
                    color: "var(--orion-text)",
                  }
                : { color: "var(--orion-text-secondary)" }
            }
          >
            {tab === "chat" ? "Chat" : "Work"}
          </button>
        );
      })}
    </div>
  );
}
