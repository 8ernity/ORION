"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { ArrowLeft } from "lucide-react";
import {
  isValidSectionId,
  SETTINGS_CATEGORIES,
  SettingsSectionId,
} from "./SettingsRegistry";
import { SettingsSidebar } from "./SettingsSidebar";
import { AccountSettings } from "./pages/AccountSettings";
import { AgentSettings } from "./pages/AgentSettings";
import { AppearanceSettings } from "./pages/AppearanceSettings";
import { AuditLogSettings } from "./pages/AuditLogSettings";
import { DataSettings } from "./pages/DataSettings";
import { DeviceStorageSettings } from "./pages/DeviceStorageSettings";
import { GeneralSettings } from "./pages/GeneralSettings";
import { GitHubSettings } from "./pages/GitHubSettings";
import { KeyboardSettings } from "./pages/KeyboardSettings";
import { ModelSettings } from "./pages/ModelSettings";
import { MonitoringSettings } from "./pages/MonitoringSettings";
import { NotificationSettings } from "./pages/NotificationSettings";
import { PersonalizationSettings } from "./pages/PersonalizationSettings";
import { ProfileSettings } from "./pages/ProfileSettings";
import { SandboxSettings } from "./pages/SandboxSettings";
import { UsageBillingSettings } from "./pages/UsageBillingSettings";

const SECTION_COMPONENTS: Record<
  SettingsSectionId,
  React.ComponentType<{ highlightId?: string | null }>
> = {
  profile: ProfileSettings,
  account: AccountSettings,
  general: GeneralSettings,
  appearance: AppearanceSettings,
  notifications: NotificationSettings,
  personalization: PersonalizationSettings,
  shortcuts: KeyboardSettings,
  github: GitHubSettings,
  agents: AgentSettings,
  monitoring: MonitoringSettings,
  sandbox: SandboxSettings,
  models: ModelSettings,
  data: DataSettings,
  storage: DeviceStorageSettings,
  audit: AuditLogSettings,
  usage: UsageBillingSettings,
};

export function SettingsPage() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const contentScrollRef = useRef<HTMLDivElement>(null);

  const rawSection = searchParams.get("section");
  const highlightId = searchParams.get("highlight");
  const activeSection: SettingsSectionId = isValidSectionId(rawSection) ? rawSection : "general";

  // Mobile (< 768px): show navigation list first unless a specific section was opened
  const [mobileShowDetail, setMobileShowDetail] = useState<boolean>(() => Boolean(rawSection));

  useEffect(() => {
    if (rawSection && isValidSectionId(rawSection)) {
      setMobileShowDetail(true);
    }
  }, [rawSection]);

  const activeCategoryMeta = useMemo(
    () => SETTINGS_CATEGORIES.find((c) => c.id === activeSection) ?? SETTINGS_CATEGORIES[2],
    [activeSection]
  );

  const ActiveComponent = SECTION_COMPONENTS[activeSection] ?? GeneralSettings;

  const handleSelectSection = useCallback(
    (section: SettingsSectionId, nextHighlightId?: string) => {
      const params = new URLSearchParams();
      params.set("section", section);
      if (nextHighlightId) {
        params.set("highlight", nextHighlightId);
      }
      setMobileShowDetail(true);
      router.push(`/settings?${params.toString()}`);
      if (!nextHighlightId && contentScrollRef.current) {
        contentScrollRef.current.scrollTop = 0;
      }
    },
    [router]
  );

  const handleBackToWorkspace = useCallback(() => {
    let returnTarget = "/";
    try {
      const stored = sessionStorage.getItem("orion_last_non_settings_url");
      if (stored && !stored.startsWith("/settings")) {
        returnTarget = stored;
      }
    } catch {
      // Ignore storage failures
    }
    router.push(returnTarget);
  }, [router]);

  // Smooth-scroll to highlighted control when navigating from search or deep links
  useEffect(() => {
    if (!highlightId) return;
    const timer = window.setTimeout(() => {
      const target =
        document.getElementById(`setting-${highlightId}`) ??
        document.getElementById(highlightId);
      if (target) {
        target.scrollIntoView({ behavior: "smooth", block: "center" });
      }
    }, 60);
    return () => window.clearTimeout(timer);
  }, [highlightId, activeSection]);

  return (
    <div
      className="flex h-full w-full overflow-hidden"
      style={{
        backgroundColor: "var(--orion-bg)",
        color: "var(--orion-text)",
      }}
    >
      {/* Region B — Settings Navigation Sidebar */}
      <div
        className={`${
          mobileShowDetail ? "hidden md:flex" : "flex w-full md:w-auto"
        } h-full shrink-0`}
      >
        <SettingsSidebar
          activeSection={activeSection}
          onSelectSection={handleSelectSection}
          onBackToWorkspace={handleBackToWorkspace}
        />
      </div>

      {/* Region C — Settings Content Workspace */}
      <section
        aria-label={activeCategoryMeta.label}
        ref={contentScrollRef}
        className={`${
          mobileShowDetail ? "flex" : "hidden md:flex"
        } flex-1 h-full min-w-0 flex-col overflow-y-auto`}
      >
        {/* Mobile Back to Categories Bar */}
        <div
          className="md:hidden flex items-center justify-between px-4 py-3 border-b shrink-0"
          style={{
            borderColor: "var(--orion-border)",
            backgroundColor: "var(--orion-surface)",
          }}
        >
          <button
            type="button"
            onClick={() => setMobileShowDetail(false)}
            className="inline-flex items-center gap-1.5 text-[13px] font-medium cursor-pointer"
            style={{ color: "var(--orion-text)" }}
          >
            <ArrowLeft className="h-4 w-4" />
            All Settings
          </button>
          <button
            type="button"
            onClick={handleBackToWorkspace}
            className="text-[12px] cursor-pointer"
            style={{ color: "var(--orion-text-secondary)" }}
          >
            Done
          </button>
        </div>

        <div className="w-full max-w-[860px] mx-auto px-5 sm:px-8 py-7 sm:py-9">
          <header
            className="pb-5 mb-6 border-b"
            style={{ borderColor: "var(--orion-border)" }}
          >
            <h2 className="text-[22px] font-semibold tracking-tight leading-snug">
              {activeCategoryMeta.label}
            </h2>
            <p
              className="mt-1 text-[13.5px] leading-relaxed"
              style={{ color: "var(--orion-text-secondary)" }}
            >
              {activeCategoryMeta.description}
            </p>
          </header>

          <ActiveComponent highlightId={highlightId} />
        </div>
      </section>
    </div>
  );
}
