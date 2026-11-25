"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { ExternalLink, Loader2, RefreshCw, Unlink } from "lucide-react";
import { api } from "../../../lib/api-client";
import {
  GitHubConnection,
  GitHubHealth,
  GitHubInstallation,
  RepositoryAutomation,
} from "../../../types/contracts";
import { SettingsConfirmDialog, SettingsRow, SettingsSection, SettingsSwitch } from "../SettingsPrimitives";

export function GitHubSettings({ highlightId }: { highlightId?: string | null }) {
  const [health, setHealth] = useState<GitHubHealth | null>(null);
  const [connections, setConnections] = useState<GitHubConnection[]>([]);
  const [installations, setInstallations] = useState<GitHubInstallation[]>([]);
  const [repos, setRepos] = useState<RepositoryAutomation[]>([]);
  const [loading, setLoading] = useState(true);
  const [syncingId, setSyncingId] = useState<string | null>(null);
  const [disconnectId, setDisconnectId] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [h, c, i, r] = await Promise.all([
        api.getGithubHealth().catch(() => null),
        api.listGitHubConnections().catch(() => []),
        api.listGitHubInstallations().catch(() => []),
        api.listAutomationRepositories().catch(() => []),
      ]);
      setHealth(h);
      setConnections(c);
      setInstallations(i);
      setRepos(r);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void loadAll();
    }, 0);
    return () => window.clearTimeout(timer);
  }, [loadAll]);

  const handleSync = async (instId: string) => {
    setSyncingId(instId);
    setMsg(null);
    try {
      const updated = await api.syncInstallationRepositories(instId);
      setMsg({ ok: true, text: `Synchronized ${updated.length} repository record(s) from GitHub.` });
      await loadAll();
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : "Sync failed." });
    } finally {
      setSyncingId(null);
    }
  };

  const handleDisconnect = async () => {
    if (!disconnectId) return;
    const id = disconnectId;
    setDisconnectId(null);
    try {
      await api.disconnectGitHubConnection(id);
      setMsg({ ok: true, text: "GitHub account connection revoked." });
      await loadAll();
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : "Failed to disconnect." });
    }
  };

  const toggleRepoAutomation = async (repo: RepositoryAutomation, enabled: boolean) => {
    setMsg(null);
    try {
      if (enabled) {
        await api.enableRepo(repo.id);
      } else {
        await api.disableRepo(repo.id);
      }
      setMsg({ ok: true, text: `${repo.full_name} automation ${enabled ? "enabled" : "disabled"}.` });
      await loadAll();
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : "Failed to update repository state." });
    }
  };

  if (loading) {
    return (
      <div className="py-8 flex items-center gap-2 text-sm" style={{ color: "var(--orion-text-secondary)" }}>
        <Loader2 className="h-4 w-4 animate-spin" /> Loading GitHub App & repository state...
      </div>
    );
  }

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

      <SettingsSection title="GitHub App & Account" description="Reuses your existing GitHub App installation and token broker.">
        <SettingsRow
          id="github-app-status"
          highlighted={highlightId === "github-app-status"}
          label="GitHub App Health"
          description={health?.message || "Unable to inspect GitHub App health."}
        >
          <div className="flex items-center gap-2">
            <span
              className="rounded-md px-2.5 py-1 text-xs font-medium capitalize"
              style={{
                backgroundColor: health?.status === "connected" ? "rgba(76,175,116,0.14)" : "var(--orion-surface)",
                color: health?.status === "connected" ? "#4CAF74" : "var(--orion-text)",
              }}
            >
              {health?.status || "unknown"}
            </span>
            <Link
              href="/integrations"
              className="inline-flex items-center gap-1 rounded-lg px-3 py-1.5 text-xs font-medium"
              style={{ backgroundColor: "var(--orion-surface)", border: "1px solid var(--orion-border)" }}
            >
              <span>Manage in Integrations</span>
              <ExternalLink className="h-3 w-3" />
            </Link>
          </div>
        </SettingsRow>

        <SettingsRow
          label="Connected GitHub Accounts"
          description={
            connections.length
              ? connections.map((c) => `@${c.github_username} (${c.scope})`).join(", ")
              : "No active GitHub user OAuth connection."
          }
        >
          {connections[0] ? (
            <button
              type="button"
              onClick={() => setDisconnectId(connections[0].id)}
              className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium cursor-pointer"
              style={{ backgroundColor: "var(--orion-surface)", color: "#D96B6B", border: "1px solid var(--orion-border)" }}
            >
              <Unlink className="h-3.5 w-3.5" />
              <span>Disconnect</span>
            </button>
          ) : (
            <Link
              href="/integrations"
              className="rounded-lg px-3 py-1.5 text-xs font-medium"
              style={{ backgroundColor: "var(--orion-accent)", color: "var(--orion-accent-foreground)" }}
            >
              Connect GitHub
            </Link>
          )}
        </SettingsRow>

        <SettingsRow
          label="Installations & Organizations"
          description={`${installations.length} installation(s) linked across ${repos.length} accessible repository record(s).`}
        >
          <div className="flex flex-wrap justify-end gap-2">
            {installations.map((inst) => (
              <button
                key={inst.id}
                type="button"
                disabled={syncingId === inst.id}
                onClick={() => handleSync(inst.id)}
                className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium cursor-pointer disabled:opacity-50"
                style={{ backgroundColor: "var(--orion-surface)", border: "1px solid var(--orion-border)" }}
              >
                <RefreshCw className={`h-3.5 w-3.5 ${syncingId === inst.id ? "animate-spin" : ""}`} />
                <span>Sync {inst.installation_owner || `#${inst.github_installation_id}`}</span>
              </button>
            ))}
          </div>
        </SettingsRow>
      </SettingsSection>

      <SettingsSection title="Repository Enrollment" description="Enable or pause automation workflows per connected repository.">
        {repos.length === 0 ? (
          <div className="py-4 text-[13px]" style={{ color: "var(--orion-text-secondary)" }}>
            No synchronized repositories found. Connect an installation in Integrations or sync above.
          </div>
        ) : (
          repos.map((repo, idx) => (
            <SettingsRow
              key={repo.id}
              id={idx === 0 ? "repo-enrollment" : undefined}
              highlighted={highlightId === "repo-enrollment" && idx === 0}
              label={`${repo.full_name} ${repo.is_private ? "(Private)" : "(Public)"}`}
              description={`Default branch: ${repo.default_branch}${repo.last_synced_at ? ` • Last synced: ${new Date(repo.last_synced_at).toLocaleString()}` : ""}`}
            >
              <SettingsSwitch
                label={`Enable automation for ${repo.full_name}`}
                checked={repo.enabled}
                onChange={(checked) => toggleRepoAutomation(repo, checked)}
              />
            </SettingsRow>
          ))
        )}
      </SettingsSection>

      <SettingsConfirmDialog
        isOpen={Boolean(disconnectId)}
        title="Disconnect GitHub account?"
        message="Revokes your stored GitHub user OAuth token on ORION. Repository App installations remain until uninstalled on GitHub."
        confirmLabel="Disconnect"
        onCancel={() => setDisconnectId(null)}
        onConfirm={handleDisconnect}
      />
    </div>
  );
}
