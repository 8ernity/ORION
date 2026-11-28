"use client";

import React from "react";
import { IDEWorkspaceShell } from "../ide/IDEWorkspaceShell";

interface WorkspaceViewProps {
  initialSessionId?: string;
  viewMode?: "chat" | "work";
  onTabChange?: (tab: "chat" | "work") => void;
}

export function WorkspaceView({
  initialSessionId,
  viewMode = "work",
  onTabChange,
}: WorkspaceViewProps) {
  return (
    <IDEWorkspaceShell
      initialSessionId={initialSessionId}
      viewMode={viewMode}
      onTabChange={onTabChange}
    />
  );
}
