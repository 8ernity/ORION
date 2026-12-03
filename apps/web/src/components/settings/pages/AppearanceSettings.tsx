"use client";

import React, { useRef, useState } from "react";
import { Download, RotateCcw, Upload } from "lucide-react";
import {
  DEFAULT_APPEARANCE,
  exportThemeJson,
  parseAndValidateThemeJson,
  THEME_PRESETS,
  validateThemeContrast,
} from "../../../lib/theme";
import {
  AppearancePreferences,
  ColorMode,
  DensityChoice,
  FontFamilyChoice,
  FontSizeChoice,
  ThemePresetId,
} from "../../../types/settings";
import { useSettingsTheme } from "../../theme/ThemeProvider";
import {
  SettingsColorPicker,
  SettingsRow,
  SettingsSection,
  SettingsSelect,
  SettingsSwitch,
} from "../SettingsPrimitives";

export function AppearanceSettings({ highlightId }: { highlightId?: string | null }) {
  const { appearance, previewAppearance, commitUserPreferences } = useSettingsTheme();
  const [notice, setNotice] = useState<{ ok: boolean; text: string } | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const commitAppearance = async (next: AppearancePreferences, message = "Appearance updated.") => {
    setNotice(null);
    const check = validateThemeContrast(next.background_color, next.foreground_color);
    if (!check.valid) {
      setNotice({ ok: false, text: check.message || "Unreadable color contrast rejected." });
      return;
    }
    previewAppearance(next);
    try {
      await commitUserPreferences({ appearance: next });
      setNotice({ ok: true, text: message });
    } catch (err) {
      setNotice({ ok: false, text: err instanceof Error ? err.message : "Failed to save theme." });
    }
  };

  const applyPreset = (presetId: ThemePresetId) => {
    const p = THEME_PRESETS[presetId];
    const next: AppearancePreferences = {
      ...appearance,
      preset: presetId,
      color_mode: p.mode,
      background_color: p.bg,
      foreground_color: p.text,
      accent_color: p.accent,
    };
    void commitAppearance(next, `Applied preset "${p.name}".`);
  };

  const handleExport = () => {
    const json = exportThemeJson(appearance);
    const blob = new Blob([json], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `orion-theme-${appearance.preset}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleImportFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const text = await file.text();
      const imported = parseAndValidateThemeJson(text);
      await commitAppearance(imported, "Imported and validated custom theme JSON.");
    } catch (err) {
      setNotice({ ok: false, text: err instanceof Error ? err.message : "Invalid theme file." });
    } finally {
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  };

  const contrastInfo = validateThemeContrast(appearance.background_color, appearance.foreground_color);

  return (
    <div>
      {notice && (
        <div
          className="mb-4 rounded-lg px-3.5 py-2 text-[13px]"
          style={{
            backgroundColor: notice.ok ? "rgba(76, 175, 116, 0.12)" : "rgba(217, 107, 107, 0.14)",
            color: notice.ok ? "#4CAF74" : "#D96B6B",
          }}
        >
          {notice.text}
        </div>
      )}

      <SettingsSection title="Color Mode & Presets" description="Instant preview across chat, security, CI monitor, and desktop windows.">
        <SettingsRow
          id="color-mode"
          highlighted={highlightId === "color-mode"}
          label="Color Mode"
          description="Switch between Light, Dark, or follow your OS preference."
        >
          <SettingsSelect
            ariaLabel="Color mode"
            value={appearance.color_mode}
            onChange={(val) =>
              commitAppearance({ ...appearance, color_mode: val as ColorMode })
            }
            options={[
              { value: "dark", label: "Dark" },
              { value: "light", label: "Light" },
              { value: "system", label: "System" },
            ]}
          />
        </SettingsRow>

        <SettingsRow
          id="theme-presets"
          highlighted={highlightId === "theme-presets"}
          label="Theme Presets"
          description="Select an immutable curated palette or customize individual colors below."
          vertical
        >
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5 pt-1">
            {(Object.keys(THEME_PRESETS) as ThemePresetId[]).map((id) => {
              const p = THEME_PRESETS[id];
              const active = appearance.preset === id;
              return (
                <button
                  key={id}
                  type="button"
                  onClick={() => applyPreset(id)}
                  className="text-left rounded-xl p-2.5 transition cursor-pointer focus:outline-none focus-visible:ring-2"
                  style={{
                    backgroundColor: p.bg,
                    color: p.text,
                    border: active ? `2px solid ${p.accent}` : `1px solid ${p.border}`,
                  }}
                >
                  <div className="flex items-center justify-between gap-2 mb-2">
                    <span className="text-[12.5px] font-medium truncate">{p.name}</span>
                    <span
                      className="h-3 w-3 rounded-full shrink-0"
                      style={{ backgroundColor: p.accent }}
                    />
                  </div>
                  <div className="flex items-center gap-1.5">
                    <span className="h-2.5 flex-1 rounded" style={{ backgroundColor: p.sidebar }} />
                    <span className="h-2.5 flex-1 rounded" style={{ backgroundColor: p.surface }} />
                    <span className="h-2.5 w-6 rounded" style={{ backgroundColor: p.accent }} />
                  </div>
                </button>
              );
            })}
          </div>
        </SettingsRow>
      </SettingsSection>

      <SettingsSection
        title="Custom Colors & Contrast"
        description={`Current foreground/background contrast: ${contrastInfo.ratio.toFixed(2)}:1 (minimum 4.5:1 required).`}
      >
        <SettingsRow
          id="custom-colors"
          highlighted={highlightId === "custom-colors"}
          label="Accent Color"
          description="Primary highlight color for active switches, badges, and actions."
        >
          <SettingsColorPicker
            label="Accent color"
            value={appearance.accent_color}
            onChange={(hex) =>
              commitAppearance({ ...appearance, accent_color: hex })
            }
          />
        </SettingsRow>

        <SettingsRow label="Background Color" description="Main application canvas background.">
          <SettingsColorPicker
            label="Background color"
            value={appearance.background_color}
            onChange={(hex) =>
              commitAppearance({ ...appearance, background_color: hex })
            }
          />
        </SettingsRow>

        <SettingsRow label="Foreground Text Color" description="Primary body and heading text color.">
          <SettingsColorPicker
            label="Foreground color"
            value={appearance.foreground_color}
            onChange={(hex) =>
              commitAppearance({ ...appearance, foreground_color: hex })
            }
          />
        </SettingsRow>
      </SettingsSection>

      <SettingsSection title="Typography, Density & Motion" description="Bundled Inter font and interface spacing.">
        <SettingsRow
          id="typography-density"
          highlighted={highlightId === "typography-density"}
          label="Font Family"
          description="Inter is bundled directly for consistent Web and Desktop rendering."
        >
          <SettingsSelect
            ariaLabel="Font family"
            value={appearance.font_family}
            onChange={(val) =>
              commitAppearance({ ...appearance, font_family: val as FontFamilyChoice })
            }
            options={[
              { value: "inter", label: "Inter (Default)" },
              { value: "system", label: "System UI" },
              { value: "mono", label: "Monospace" },
            ]}
          />
        </SettingsRow>

        <SettingsRow label="Font Size" description="Base scale for UI labels and conversations.">
          <SettingsSelect
            ariaLabel="Font size"
            value={appearance.font_size}
            onChange={(val) =>
              commitAppearance({ ...appearance, font_size: val as FontSizeChoice })
            }
            options={[
              { value: "sm", label: "Small (13px)" },
              { value: "md", label: "Medium (14px)" },
              { value: "lg", label: "Large (16px)" },
            ]}
          />
        </SettingsRow>

        <SettingsRow label="Interface Density" description="Adjust vertical padding in sidebars and panels.">
          <SettingsSelect
            ariaLabel="Interface density"
            value={appearance.density}
            onChange={(val) =>
              commitAppearance({ ...appearance, density: val as DensityChoice })
            }
            options={[
              { value: "compact", label: "Compact" },
              { value: "comfortable", label: "Comfortable" },
              { value: "spacious", label: "Spacious" },
            ]}
          />
        </SettingsRow>

        <SettingsRow label="Reduced Motion" description="Minimize UI transitions and animations.">
          <SettingsSwitch
            label="Reduced motion"
            checked={appearance.reduced_motion}
            onChange={(checked) =>
              commitAppearance({ ...appearance, reduced_motion: checked })
            }
          />
        </SettingsRow>
      </SettingsSection>

      <SettingsSection title="Import, Export & Reset" description="Back up or share custom theme definitions.">
        <SettingsRow
          id="theme-json"
          highlighted={highlightId === "theme-json"}
          label="Theme JSON Preset"
          description="Export current theme or import a validated JSON file."
        >
          <div className="flex flex-wrap items-center gap-2">
            <input
              ref={fileInputRef}
              type="file"
              accept="application/json,.json"
              className="hidden"
              onChange={handleImportFile}
            />
            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium cursor-pointer"
              style={{
                backgroundColor: "var(--orion-surface)",
                border: "1px solid var(--orion-border)",
              }}
            >
              <Upload className="h-3.5 w-3.5" />
              <span>Import JSON</span>
            </button>
            <button
              type="button"
              onClick={handleExport}
              className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium cursor-pointer"
              style={{
                backgroundColor: "var(--orion-surface)",
                border: "1px solid var(--orion-border)",
              }}
            >
              <Download className="h-3.5 w-3.5" />
              <span>Export JSON</span>
            </button>
            <button
              type="button"
              onClick={() => commitAppearance(DEFAULT_APPEARANCE, "Restored ORION Default Dark theme.")}
              className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium cursor-pointer"
              style={{
                backgroundColor: "var(--orion-surface)",
                border: "1px solid var(--orion-border)",
              }}
            >
              <RotateCcw className="h-3.5 w-3.5" />
              <span>Restore Default</span>
            </button>
          </div>
        </SettingsRow>
      </SettingsSection>
    </div>
  );
}
