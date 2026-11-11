"use client";

import React from "react";
import { useParams } from "next/navigation";
import { WorkspaceView } from "../../../components/workspace/workspace-view";

export default function WorkspaceSessionPage() {
  const params = useParams();
  const rawId = params?.sessionId;
  const sessionId = Array.isArray(rawId) ? rawId[0] : (rawId as string);

  return <WorkspaceView initialSessionId={sessionId} />;
}
