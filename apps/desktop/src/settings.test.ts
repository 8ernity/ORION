import { describe, expect, it } from "vitest";
import { parseDesktopRoute } from "./router";
import {
  DEFAULT_APPEARANCE,
  THEME_PRESETS,
  exportThemeJson,
  parseAndValidateThemeJson,
  validateThemeContrast,
} from "@web/lib/theme";
import {
  SETTINGS_CATEGORIES,
  SETTINGS_SEARCH_INDEX,
  isValidSectionId,
} from "@web/components/settings/SettingsRegistry";

describe("ORION Settings Engine & Routing", () => {
  it("routes /settings cleanly in desktop shell", () => {
    expect(parseDesktopRoute("/settings?section=appearance")).toMatchObject({
      name: "settings",
      queryParams: { section: "appearance" },
    });
    expect(parseDesktopRoute("/")).toMatchObject({ name: "dashboard" });
  });

  it("exposes all 16 unique settings categories and searchable entries", () => {
    expect(SETTINGS_CATEGORIES.length).toBe(16);
    const ids = new Set(SETTINGS_CATEGORIES.map((c) => c.id));
    expect(ids.size).toBe(16);
    expect(isValidSectionId("appearance")).toBe(true);
    expect(isValidSectionId("nonexistent")).toBe(false);
    expect(SETTINGS_SEARCH_INDEX.length).toBeGreaterThanOrEqual(25);
  });

  it("validates WCAG contrast for all presets and rejects unreadable custom combinations", () => {
    for (const preset of Object.values(THEME_PRESETS)) {
      const check = validateThemeContrast(preset.bg, preset.text);
      expect(check.valid).toBe(true);
    }
    const lowContrast = validateThemeContrast("#FFFFFF", "#F8F8F8");
    expect(lowContrast.valid).toBe(false);
  });

  it("exports and imports validated theme JSON with strict schema checks", () => {
    const exported = exportThemeJson(DEFAULT_APPEARANCE);
    const parsed = parseAndValidateThemeJson(exported);
    expect(parsed.preset).toBe(DEFAULT_APPEARANCE.preset);

    expect(() =>
      parseAndValidateThemeJson(
        JSON.stringify({
          background_color: "#111111",
          foreground_color: "#151515",
        })
      )
    ).toThrow(/contrast/i);
  });
});
