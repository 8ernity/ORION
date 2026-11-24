"use client";

import React, { useEffect, useState } from "react";
import { Check, Loader2 } from "lucide-react";
import { api } from "../../../lib/api-client";
import { AccountProfile } from "../../../types/settings";
import { useAuth } from "../../auth/AuthProvider";
import { SettingsRow, SettingsSection } from "../SettingsPrimitives";

export function ProfileSettings({ highlightId }: { highlightId?: string | null }) {
  const { refreshUser } = useAuth();
  const [profile, setProfile] = useState<AccountProfile | null>(null);
  const [displayName, setDisplayName] = useState("");
  const [avatarUrl, setAvatarUrl] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [feedback, setFeedback] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => {
    let mounted = true;
    api
      .getMyProfile()
      .then((p) => {
        if (!mounted) return;
        setProfile(p);
        setDisplayName(p.display_name || "");
        setAvatarUrl(p.avatar_url || "");
      })
      .catch((err) => {
        if (mounted) setFeedback({ ok: false, text: err instanceof Error ? err.message : "Failed to load profile." });
      })
      .finally(() => {
        if (mounted) setLoading(false);
      });
    return () => {
      mounted = false;
    };
  }, []);

  const handleSave = async () => {
    setFeedback(null);
    setSaving(true);
    try {
      const updated = await api.updateMyProfile({
        display_name: displayName.trim(),
        avatar_url: avatarUrl.trim() || null,
      });
      setProfile(updated);
      await refreshUser();
      setFeedback({ ok: true, text: "Profile updated." });
    } catch (err) {
      setFeedback({ ok: false, text: err instanceof Error ? err.message : "Failed to update profile." });
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return (
      <div className="flex items-center gap-2 py-8 text-sm" style={{ color: "var(--orion-text-secondary)" }}>
        <Loader2 className="h-4 w-4 animate-spin" /> Loading account profile...
      </div>
    );
  }

  return (
    <div>
      {feedback && (
        <div
          className="mb-4 rounded-lg px-3.5 py-2 text-[13px]"
          style={{
            backgroundColor: feedback.ok ? "rgba(76, 175, 116, 0.12)" : "rgba(217, 107, 107, 0.14)",
            color: feedback.ok ? "#4CAF74" : "#D96B6B",
            border: `1px solid ${feedback.ok ? "rgba(76, 175, 116, 0.35)" : "rgba(217, 107, 107, 0.35)"}`,
          }}
        >
          {feedback.text}
        </div>
      )}

      <SettingsSection title="Identity" description="Your personal profile across ORION Web and Desktop.">
        <SettingsRow
          id="display-name"
          highlighted={highlightId === "display-name"}
          label="Avatar Preview & URL"
          description="HTTPS avatar image URL (SVG URLs and arbitrary schemes are blocked)."
        >
          <div className="flex items-center gap-3">
            <div
              className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-xs font-semibold overflow-hidden"
              style={{ backgroundColor: "var(--orion-accent)", color: "var(--orion-accent-foreground)" }}
            >
              {avatarUrl && avatarUrl.startsWith("https://") ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={avatarUrl} alt={displayName} className="h-full w-full object-cover" />
              ) : (
                (displayName || "OR").slice(0, 2).toUpperCase()
              )}
            </div>
            <input
              type="url"
              value={avatarUrl}
              onChange={(e) => setAvatarUrl(e.target.value)}
              placeholder="https://..."
              className="w-56 rounded-lg px-3 py-1.5 text-[13px] focus:outline-none"
              style={{
                backgroundColor: "var(--orion-input)",
                color: "var(--orion-text)",
                border: "1px solid var(--orion-border)",
              }}
            />
          </div>
        </SettingsRow>

        <SettingsRow
          label="Display Name"
          description="Shown in sidebar, session attribution, and approval logs."
        >
          <div className="flex items-center gap-2">
            <input
              type="text"
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              className="w-52 rounded-lg px-3 py-1.5 text-[13px] focus:outline-none"
              style={{
                backgroundColor: "var(--orion-input)",
                color: "var(--orion-text)",
                border: "1px solid var(--orion-border)",
              }}
            />
            <button
              type="button"
              disabled={saving || !displayName.trim()}
              onClick={handleSave}
              className="inline-flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 text-[13px] font-medium cursor-pointer disabled:opacity-50"
              style={{
                backgroundColor: "var(--orion-accent)",
                color: "var(--orion-accent-foreground)",
              }}
            >
              {saving ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Check className="h-3.5 w-3.5" />}
              <span>Save</span>
            </button>
          </div>
        </SettingsRow>

        <SettingsRow
          label="Email Address"
          description="Managed by your identity provider; cannot be changed by editing profile fields."
        >
          <span className="text-[13px] font-mono" style={{ color: "var(--orion-text-secondary)" }}>
            {profile?.email || "Not set"}
          </span>
        </SettingsRow>
      </SettingsSection>

      <SettingsSection title="Authentication & Workspaces" description="Verified identity links and workspace roles.">
        <SettingsRow
          id="linked-accounts"
          highlighted={highlightId === "linked-accounts"}
          label="Primary Sign-In Provider"
          description="Authoritative identity source for this ORION account."
        >
          <span className="rounded-md px-2.5 py-1 text-xs font-medium uppercase" style={{ backgroundColor: "var(--orion-surface)" }}>
            {profile?.sign_in_provider || "local"}
          </span>
        </SettingsRow>

        <SettingsRow
          label="Linked Accounts"
          description="Connected OAuth and authentication providers."
        >
          <div className="flex items-center gap-2 text-xs">
            {profile?.linked_providers?.length ? (
              profile.linked_providers.map((p) => (
                <span
                  key={p}
                  className="rounded-md px-2.5 py-1 capitalize"
                  style={{
                    backgroundColor: "var(--orion-surface)",
                    border: "1px solid var(--orion-border)",
                  }}
                >
                  {p === "github" && profile.github_username ? `GitHub (@${profile.github_username})` : p}
                </span>
              ))
            ) : (
              <span style={{ color: "var(--orion-text-secondary)" }}>None linked</span>
            )}
          </div>
        </SettingsRow>

        <SettingsRow
          label="Workspace Memberships"
          description="Workspaces and RBAC roles assigned to your account."
        >
          <div className="flex flex-wrap justify-end gap-1.5">
            {profile?.workspaces?.map((ws) => (
              <span
                key={ws.workspace_id}
                className="rounded-md px-2.5 py-1 text-xs"
                style={{
                  backgroundColor: "var(--orion-surface)",
                  border: "1px solid var(--orion-border)",
                }}
              >
                {ws.workspace_name} ({ws.role})
              </span>
            ))}
          </div>
        </SettingsRow>

        <SettingsRow label="Account Created" description="Initial ORION user registration timestamp.">
          <span className="text-[13px]" style={{ color: "var(--orion-text-secondary)" }}>
            {profile?.created_at ? new Date(profile.created_at).toLocaleString() : "—"}
          </span>
        </SettingsRow>
      </SettingsSection>
    </div>
  );
}
