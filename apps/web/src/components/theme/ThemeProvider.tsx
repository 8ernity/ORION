"use client";

import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "../../lib/api-client";
import {
  applyThemeToDocument,
  DEFAULT_APPEARANCE,
  loadCachedAppearance,
} from "../../lib/theme";
import {
  AppearancePreferences,
  UserPreferencesData,
} from "../../types/settings";
import { useAuth } from "../auth/AuthProvider";

interface ThemeContextValue {
  preferences: UserPreferencesData | null;
  version: number;
  appearance: AppearancePreferences;
  shortcuts: Record<string, string>;
  loadingPreferences: boolean;
  savingError: string | null;
  previewAppearance: (next: AppearancePreferences) => void;
  commitUserPreferences: (patch: Record<string, unknown>) => Promise<UserPreferencesData>;
  refreshPreferences: () => Promise<void>;
  refreshShortcuts: () => Promise<void>;
}

const DEFAULT_USER_PREFS: UserPreferencesData = {
  general: {
    default_mode: "chat",
    default_workspace_id: null,
    default_repo_id: null,
    language: "en",
    timestamp_format: "relative",
    auto_save_editor: true,
    restore_last_session: true,
    confirm_destructive: true,
    default_execution_location: "hosted",
  },
  appearance: DEFAULT_APPEARANCE,
  personalization: {
    custom_instructions: "",
    coding_languages: ["Python", "TypeScript"],
    framework_conventions: "",
    coding_style: "clean_modular",
    test_before_change: true,
    response_verbosity: "balanced",
    reasoning_effort: "medium",
    default_model: "",
    model_fallback_order: ["openrouter", "cloudflare", "gemini", "groq"],
  },
  data_retention: {
    retention_days: 90,
    archive_inactive_days: 30,
    include_reasoning_in_exports: true,
  },
};

const ThemeContext = createContext<ThemeContextValue>({
  preferences: DEFAULT_USER_PREFS,
  version: 1,
  appearance: DEFAULT_APPEARANCE,
  shortcuts: {},
  loadingPreferences: false,
  savingError: null,
  previewAppearance: () => {},
  commitUserPreferences: async () => DEFAULT_USER_PREFS,
  refreshPreferences: async () => {},
  refreshShortcuts: async () => {},
});

export function useSettingsTheme() {
  return useContext(ThemeContext);
}

function matchesShortcutCombo(e: KeyboardEvent, combo: string): boolean {
  if (!combo) return false;
  const parts = combo.toLowerCase().split("+").map((p) => p.trim());
  const keyPart = parts[parts.length - 1];
  const needsMod = parts.includes("mod") || parts.includes("ctrl") || parts.includes("cmd");
  const needsAlt = parts.includes("alt");
  const needsShift = parts.includes("shift");

  if (needsMod !== (e.ctrlKey || e.metaKey)) return false;
  if (needsAlt !== e.altKey) return false;
  if (needsShift !== e.shiftKey) return false;

  const pressed = e.key.toLowerCase();
  if (keyPart === "arrowup") return pressed === "arrowup";
  if (keyPart === "arrowdown") return pressed === "arrowdown";
  return pressed === keyPart;
}

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const { user } = useAuth();
  const router = useRouter();
  const [preferences, setPreferences] = useState<UserPreferencesData>(DEFAULT_USER_PREFS);
  const [version, setVersion] = useState<number>(1);
  const [appearance, setAppearance] = useState<AppearancePreferences>(() => {
    return loadCachedAppearance() || DEFAULT_APPEARANCE;
  });
  const [shortcuts, setShortcuts] = useState<Record<string, string>>({});
  const [loadingPreferences, setLoadingPreferences] = useState(false);
  const [savingError, setSavingError] = useState<string | null>(null);
  const committedPrefsRef = useRef<UserPreferencesData>(DEFAULT_USER_PREFS);
  const versionRef = useRef<number>(1);

  useEffect(() => {
    applyThemeToDocument(appearance);
  }, [appearance]);

  // Listen for OS light/dark changes when color_mode === "system"
  useEffect(() => {
    if (appearance.color_mode !== "system" || typeof window === "undefined") return;
    const mq = window.matchMedia("(prefers-color-scheme: light)");
    const handler = () => applyThemeToDocument(appearance);
    mq.addEventListener("change", handler);
    return () => mq.removeEventListener("change", handler);
  }, [appearance]);

  const refreshPreferences = useCallback(async () => {
    if (!user) return;
    setLoadingPreferences(true);
    try {
      const env = await api.getUserPreferences();
      setPreferences(env.preferences);
      committedPrefsRef.current = env.preferences;
      setVersion(env.version);
      versionRef.current = env.version;
      if (env.preferences?.appearance) {
        setAppearance(env.preferences.appearance);
        applyThemeToDocument(env.preferences.appearance);
      }
    } catch {
      // Keep local defaults if backend unavailable
    } finally {
      setLoadingPreferences(false);
    }
  }, [user]);

  const refreshShortcuts = useCallback(async () => {
    if (!user) return;
    try {
      const res = await api.getMyShortcuts();
      setShortcuts(res.bindings);
    } catch {
      // Ignore initial failure
    }
  }, [user]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void refreshPreferences();
      void refreshShortcuts();
    }, 0);
    return () => window.clearTimeout(timer);
  }, [refreshPreferences, refreshShortcuts]);

  const previewAppearance = useCallback((next: AppearancePreferences) => {
    setAppearance(next);
    applyThemeToDocument(next);
  }, []);

  const commitUserPreferences = useCallback(
    async (patch: Record<string, unknown>): Promise<UserPreferencesData> => {
      setSavingError(null);
      const prev = committedPrefsRef.current;
      try {
        const res = await api.updateUserPreferences(patch, versionRef.current);
        setPreferences(res.preferences);
        committedPrefsRef.current = res.preferences;
        setVersion(res.version);
        versionRef.current = res.version;
        if (res.preferences?.appearance) {
          setAppearance(res.preferences.appearance);
          applyThemeToDocument(res.preferences.appearance);
        }
        return res.preferences;
      } catch (err: unknown) {
        // Restore committed value on failure (optimistic rollback)
        setPreferences(prev);
        if (prev.appearance) {
          setAppearance(prev.appearance);
          applyThemeToDocument(prev.appearance);
        }
        const msg = err instanceof Error ? err.message : "Failed to save preferences";
        setSavingError(msg);
        throw err;
      }
    },
    []
  );

  // Global keyboard shortcut dispatcher
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      const isEditing =
        target?.tagName === "INPUT" ||
        target?.tagName === "TEXTAREA" ||
        target?.isContentEditable;

      if (matchesShortcutCombo(e, shortcuts.open_settings || "Mod+,")) {
        e.preventDefault();
        if (typeof window !== "undefined" && !window.location.pathname.startsWith("/settings")) {
          sessionStorage.setItem("orion_last_non_settings_url", window.location.pathname + window.location.search);
        }
        router.push("/settings?section=general");
        return;
      }

      if (matchesShortcutCombo(e, shortcuts.open_command_palette || "Mod+K")) {
        e.preventDefault();
        window.dispatchEvent(new CustomEvent("orion:open-search"));
        return;
      }

      if (isEditing && !e.ctrlKey && !e.metaKey && !e.altKey) return;

      if (matchesShortcutCombo(e, shortcuts.new_task || "Alt+N")) {
        e.preventDefault();
        window.dispatchEvent(new CustomEvent("orion:new-task"));
        router.push("/");
      } else if (matchesShortcutCombo(e, shortcuts.search_repositories || "Alt+R")) {
        e.preventDefault();
        router.push("/repositories");
      } else if (matchesShortcutCombo(e, shortcuts.open_approval_queue || "Alt+A")) {
        e.preventDefault();
        router.push("/mission-control?tab=approvals");
      } else if (matchesShortcutCombo(e, shortcuts.toggle_sidebar || "Mod+B")) {
        e.preventDefault();
        window.dispatchEvent(new CustomEvent("orion:toggle-sidebar"));
      } else if (matchesShortcutCombo(e, shortcuts.switch_chat_work || "Alt+M")) {
        e.preventDefault();
        window.dispatchEvent(new CustomEvent("orion:toggle-mode"));
      } else if (matchesShortcutCombo(e, shortcuts.open_repo_explorer || "Alt+E")) {
        e.preventDefault();
        router.push("/workspace");
      } else if (matchesShortcutCombo(e, shortcuts.navigate_sessions_prev || "Alt+ArrowUp")) {
        e.preventDefault();
        window.dispatchEvent(new CustomEvent("orion:navigate-session", { detail: { delta: -1 } }));
      } else if (matchesShortcutCombo(e, shortcuts.navigate_sessions_next || "Alt+ArrowDown")) {
        e.preventDefault();
        window.dispatchEvent(new CustomEvent("orion:navigate-session", { detail: { delta: 1 } }));
      } else if (matchesShortcutCombo(e, shortcuts.focus_prompt_editor || "Alt+/")) {
        e.preventDefault();
        const textarea = document.querySelector<HTMLTextAreaElement>("textarea");
        if (textarea) {
          textarea.focus();
        } else {
          router.push("/");
        }
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [router, shortcuts]);

  return (
    <ThemeContext.Provider
      value={{
        preferences,
        version,
        appearance,
        shortcuts,
        loadingPreferences,
        savingError,
        previewAppearance,
        commitUserPreferences,
        refreshPreferences,
        refreshShortcuts,
      }}
    >
      {children}
    </ThemeContext.Provider>
  );
}
