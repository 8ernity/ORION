"use client";

import React, { useEffect, useState } from "react";
import { Info, Loader2 } from "lucide-react";
import { api } from "../../../lib/api-client";
import { UsageSummary } from "../../../types/settings";
import { SettingsRow, SettingsSection } from "../SettingsPrimitives";

export function UsageBillingSettings({ highlightId }: { highlightId?: string | null }) {
  const [usage, setUsage] = useState<UsageSummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api
      .getUsageSummary()
      .then(setUsage)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load usage summary."))
      .finally(() => setLoading(false));
  }, []);

  if (loading) {
    return (
      <div className="py-8 flex items-center gap-2 text-sm" style={{ color: "var(--orion-text-secondary)" }}>
        <Loader2 className="h-4 w-4 animate-spin" /> Loading measured usage...
      </div>
    );
  }

  if (error || !usage) {
    return (
      <div
        className="my-4 rounded-lg px-3.5 py-2.5 text-[13px]"
        style={{ backgroundColor: "rgba(217, 107, 107, 0.14)", color: "#D96B6B" }}
      >
        {error || "Usage metrics are unavailable right now."}
      </div>
    );
  }

  return (
    <div>
      <div
        className="mb-4 flex items-start gap-2.5 rounded-lg px-3.5 py-2.5 text-[12.5px]"
        style={{ backgroundColor: "var(--orion-surface)", border: "1px solid var(--orion-border)" }}
      >
        <Info className="h-4 w-4 shrink-0 mt-0.5" style={{ color: "var(--orion-accent)" }} />
        <span style={{ color: "var(--orion-text-secondary)" }}>{usage.notice}</span>
      </div>

      <SettingsSection title="Measured Activity" description="Actual execution metrics recorded in your workspace database.">
        <SettingsRow
          id="usage-summary"
          highlighted={highlightId === "usage-summary"}
          label="Tasks & Execution Runs"
          description="Autonomous tasks and execution attempts across your workspaces."
        >
          <span className="font-mono text-[13px]">
            {usage.tasks_total} tasks / {usage.runs_total} runs
          </span>
        </SettingsRow>

        <SettingsRow label="Security Scans Executed" description="Total continuous and manual scans persisted.">
          <span className="font-mono text-[13px]">{usage.security_scans_total}</span>
        </SettingsRow>

        <SettingsRow label="Conversations & Messages" description="Interactive sessions and recorded turns.">
          <span className="font-mono text-[13px]">
            {usage.sessions_total} sessions / {usage.messages_total} messages
          </span>
        </SettingsRow>

        <SettingsRow label="Measured Run Cost" description="Sum of recorded provider cost estimates attached to autonomous runs.">
          <span className="font-mono text-[13px]">${usage.measured_cost_usd.toFixed(4)}</span>
        </SettingsRow>

        <SettingsRow label="Workspace AI Budget Cap" description="Configured target cap in Autonomous Agents settings.">
          <span className="font-mono text-[13px]">
            {usage.budget_limit_usd !== null && usage.budget_limit_usd !== undefined
              ? `$${usage.budget_limit_usd.toFixed(2)}`
              : "Not configured"}
          </span>
        </SettingsRow>

        <SettingsRow label="Token Consumption Ledger" description="Per-user aggregate token telemetry.">
          <span className="text-xs" style={{ color: "var(--orion-text-secondary)" }}>
            {usage.token_usage_tracked ? "Tracked" : "Not persisted per account (only run-level cost recorded)"}
          </span>
        </SettingsRow>
      </SettingsSection>

      <SettingsSection title="Billing & Plan" description="Payment and subscription integration status.">
        <SettingsRow label="Subscription & Payment Methods" description="No billing processor is enabled on this deployment.">
          <span className="rounded-md px-2.5 py-1 text-xs" style={{ backgroundColor: "var(--orion-surface)", color: "var(--orion-text-secondary)" }}>
            Not Enabled
          </span>
        </SettingsRow>
      </SettingsSection>
    </div>
  );
}
