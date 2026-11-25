import {
  AppearancePreferences,
  ColorMode,
  DensityChoice,
  FontFamilyChoice,
  FontSizeChoice,
  ThemePresetId,
} from "../types/settings";

export interface ThemePresetDefinition {
  id: ThemePresetId;
  name: string;
  description: string;
  mode: "dark" | "light";
  bg: string;
  rail: string;
  sidebar: string;
  surface: string;
  surfaceHover: string;
  surfaceSelected: string;
  input: string;
  border: string;
  text: string;
  textSecondary: string;
  accent: string;
  accentForeground: string;
}

export const THEME_PRESETS: Record<ThemePresetId, ThemePresetDefinition> = {
  "orion-dark": {
    id: "orion-dark",
    name: "ORION Default Dark",
    description: "Refined dark graphite workspace with ORION emerald accent.",
    mode: "dark",
    bg: "#0F0F11",
    rail: "#131315",
    sidebar: "#171719",
    surface: "#202022",
    surfaceHover: "#29292C",
    surfaceSelected: "#303033",
    input: "#262629",
    border: "#2A2A2D",
    text: "#EDEDED",
    textSecondary: "#99999F",
    accent: "#10A37F",
    accentForeground: "#FFFFFF",
  },
  "orion-light": {
    id: "orion-light",
    name: "ORION Light",
    description: "Crisp daylight palette with soft neutral surfaces.",
    mode: "light",
    bg: "#FFFFFF",
    rail: "#F3F4F6",
    sidebar: "#F7F7F8",
    surface: "#EFEFF1",
    surfaceHover: "#E5E7EB",
    surfaceSelected: "#E0E2E6",
    input: "#FFFFFF",
    border: "#E2E4E9",
    text: "#18181B",
    textSecondary: "#52525B",
    accent: "#10A37F",
    accentForeground: "#FFFFFF",
  },
  "chatgpt-neutral": {
    id: "chatgpt-neutral",
    name: "ChatGPT Neutral",
    description: "Balanced neutral charcoal layout inspired by desktop productivity suites.",
    mode: "dark",
    bg: "#212121",
    rail: "#171717",
    sidebar: "#181818",
    surface: "#2A2A2A",
    surfaceHover: "#323232",
    surfaceSelected: "#383838",
    input: "#2F2F2F",
    border: "#343434",
    text: "#ECECEC",
    textSecondary: "#A1A1AA",
    accent: "#10A37F",
    accentForeground: "#FFFFFF",
  },
  linear: {
    id: "linear",
    name: "Linear Precision",
    description: "Cool obsidian surfaces with subtle indigo-violet highlights.",
    mode: "dark",
    bg: "#0B0C10",
    rail: "#0E1015",
    sidebar: "#11131A",
    surface: "#181B24",
    surfaceHover: "#212531",
    surfaceSelected: "#272C3B",
    input: "#1D212B",
    border: "#252936",
    text: "#F3F4F6",
    textSecondary: "#94A3B8",
    accent: "#5E6AD2",
    accentForeground: "#FFFFFF",
  },
  "github-dark": {
    id: "github-dark",
    name: "GitHub Dark",
    description: "Deep slate canvas tuned for code reviews and security diffs.",
    mode: "dark",
    bg: "#0D1117",
    rail: "#090C10",
    sidebar: "#161B22",
    surface: "#21262D",
    surfaceHover: "#292E36",
    surfaceSelected: "#30363D",
    input: "#161B22",
    border: "#30363D",
    text: "#E6EDF3",
    textSecondary: "#8B949E",
    accent: "#2F81F7",
    accentForeground: "#FFFFFF",
  },
  catppuccin: {
    id: "catppuccin",
    name: "Catppuccin Mocha",
    description: "Warm pastel dark palette with soothing contrast.",
    mode: "dark",
    bg: "#1E1E2E",
    rail: "#11111B",
    sidebar: "#181825",
    surface: "#24273A",
    surfaceHover: "#313244",
    surfaceSelected: "#45475A",
    input: "#292C3C",
    border: "#313244",
    text: "#CDD6F4",
    textSecondary: "#A6ADC8",
    accent: "#A6E3A1",
    accentForeground: "#11111B",
  },
  dracula: {
    id: "dracula",
    name: "Dracula",
    description: "High-contrast dark violet theme for prolonged engineering sessions.",
    mode: "dark",
    bg: "#282A36",
    rail: "#1D1E28",
    sidebar: "#21222C",
    surface: "#303341",
    surfaceHover: "#3B3E50",
    surfaceSelected: "#44475A",
    input: "#343746",
    border: "#44475A",
    text: "#F8F8F2",
    textSecondary: "#B6B8D6",
    accent: "#BD93F9",
    accentForeground: "#1E1F29",
  },
  gruvbox: {
    id: "gruvbox",
    name: "Gruvbox Dark",
    description: "Retro warm earthy dark tones with amber accent.",
    mode: "dark",
    bg: "#1D2021",
    rail: "#17191A",
    sidebar: "#282828",
    surface: "#32302F",
    surfaceHover: "#3C3836",
    surfaceSelected: "#504945",
    input: "#282828",
    border: "#3C3836",
    text: "#EBDBB2",
    textSecondary: "#BDAE93",
    accent: "#B8BB26",
    accentForeground: "#1D2021",
  },
};

export const DEFAULT_APPEARANCE: AppearancePreferences = {
  color_mode: "dark",
  preset: "orion-dark",
  accent_color: "#10A37F",
  background_color: "#0F0F11",
  foreground_color: "#EDEDED",
  font_family: "inter",
  font_size: "md",
  density: "comfortable",
  reduced_motion: false,
  custom_overrides: {},
};

const HEX_COLOR_RE = /^#[0-9A-Fa-f]{6}$/;

export function isValidHexColor(val: string): boolean {
  return HEX_COLOR_RE.test(val);
}

export function relativeLuminance(hex: string): number {
  const clean = isValidHexColor(hex) ? hex : "#0F0F11";
  const r = parseInt(clean.slice(1, 3), 16) / 255;
  const g = parseInt(clean.slice(3, 5), 16) / 255;
  const b = parseInt(clean.slice(5, 7), 16) / 255;
  const toLinear = (c: number) => (c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4));
  return 0.2126 * toLinear(r) + 0.7152 * toLinear(g) + 0.0722 * toLinear(b);
}

export function getContrastRatio(hexA: string, hexB: string): number {
  const lumA = relativeLuminance(hexA);
  const lumB = relativeLuminance(hexB);
  const lighter = Math.max(lumA, lumB);
  const darker = Math.min(lumA, lumB);
  return (lighter + 0.05) / (darker + 0.05);
}

export function pickAccessibleForeground(bgHex: string): string {
  const whiteRatio = getContrastRatio(bgHex, "#FFFFFF");
  const darkRatio = getContrastRatio(bgHex, "#111113");
  return whiteRatio >= darkRatio ? "#FFFFFF" : "#111113";
}

export function validateThemeContrast(bgHex: string, fgHex: string): { valid: boolean; ratio: number; message?: string } {
  if (!isValidHexColor(bgHex) || !isValidHexColor(fgHex)) {
    return { valid: false, ratio: 1, message: "Colors must use 6-digit hex format (e.g. #0F0F11)." };
  }
  const ratio = getContrastRatio(bgHex, fgHex);
  if (ratio < 4.5) {
    return {
      valid: false,
      ratio,
      message: `Contrast ratio ${ratio.toFixed(2)}:1 is below the WCAG AA 4.5:1 threshold.`,
    };
  }
  return { valid: true, ratio };
}

export function resolveEffectiveColorMode(colorMode: ColorMode): "dark" | "light" {
  if (colorMode === "light" || colorMode === "dark") return colorMode;
  if (typeof window !== "undefined" && window.matchMedia?.("(prefers-color-scheme: light)").matches) {
    return "light";
  }
  return "dark";
}

function resolveFontStack(choice: FontFamilyChoice): string {
  switch (choice) {
    case "mono":
      return 'ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", monospace';
    case "system":
      return '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif';
    case "inter":
    default:
      return '"Inter Variable", "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif';
  }
}

function resolveFontSizePx(size: FontSizeChoice): string {
  if (size === "sm") return "13px";
  if (size === "lg") return "16px";
  return "14px";
}

function resolveDensityPad(density: DensityChoice): string {
  if (density === "compact") return "0.65rem";
  if (density === "spacious") return "1.25rem";
  return "0.95rem";
}

export const THEME_STORAGE_KEY = "orion_theme_snapshot";

export function applyThemeToDocument(appearance: AppearancePreferences): void {
  if (typeof document === "undefined") return;
  const preset = THEME_PRESETS[appearance.preset] || THEME_PRESETS["orion-dark"];
  const effectiveMode = resolveEffectiveColorMode(appearance.color_mode);

  // If user chose System or switched color_mode explicitly away from preset's native mode without custom overrides,
  // respect explicit background/foreground unless matching default preset
  let bg = isValidHexColor(appearance.background_color) ? appearance.background_color : preset.bg;
  let fg = isValidHexColor(appearance.foreground_color) ? appearance.foreground_color : preset.text;
  let sidebar = preset.sidebar;
  let rail = preset.rail;
  let surface = preset.surface;
  let surfaceHover = preset.surfaceHover;
  let surfaceSelected = preset.surfaceSelected;
  let input = preset.input;
  let border = preset.border;
  let textSecondary = preset.textSecondary;

  if (effectiveMode === "light" && preset.mode === "dark" && bg === preset.bg) {
    const lightPreset = THEME_PRESETS["orion-light"];
    bg = lightPreset.bg;
    fg = lightPreset.text;
    sidebar = lightPreset.sidebar;
    rail = lightPreset.rail;
    surface = lightPreset.surface;
    surfaceHover = lightPreset.surfaceHover;
    surfaceSelected = lightPreset.surfaceSelected;
    input = lightPreset.input;
    border = lightPreset.border;
    textSecondary = lightPreset.textSecondary;
  } else if (effectiveMode === "dark" && preset.mode === "light" && bg === preset.bg) {
    const darkPreset = THEME_PRESETS["orion-dark"];
    bg = darkPreset.bg;
    fg = darkPreset.text;
    sidebar = darkPreset.sidebar;
    rail = darkPreset.rail;
    surface = darkPreset.surface;
    surfaceHover = darkPreset.surfaceHover;
    surfaceSelected = darkPreset.surfaceSelected;
    input = darkPreset.input;
    border = darkPreset.border;
    textSecondary = darkPreset.textSecondary;
  }

  // Fallback safeguard for unreadable contrast
  if (getContrastRatio(bg, fg) < 4.5) {
    fg = pickAccessibleForeground(bg);
  }

  const accent = isValidHexColor(appearance.accent_color) ? appearance.accent_color : preset.accent;
  const accentFg = pickAccessibleForeground(accent);
  const fontStack = resolveFontStack(appearance.font_family);
  const fontSizePx = resolveFontSizePx(appearance.font_size);
  const densityPad = resolveDensityPad(appearance.density);
  const motionDur = appearance.reduced_motion ? "0ms" : "150ms";

  const root = document.documentElement;
  root.classList.toggle("dark", effectiveMode === "dark");
  root.classList.toggle("light", effectiveMode === "light");
  root.dataset.colorScheme = effectiveMode;
  root.style.colorScheme = effectiveMode;

  const vars: Record<string, string> = {
    "--orion-bg": bg,
    "--orion-rail": rail,
    "--orion-sidebar": sidebar,
    "--orion-surface": surface,
    "--orion-surface-hover": surfaceHover,
    "--orion-surface-selected": surfaceSelected,
    "--orion-input": input,
    "--orion-border": border,
    "--orion-text": fg,
    "--orion-text-secondary": textSecondary,
    "--orion-accent": accent,
    "--orion-accent-foreground": accentFg,
    "--orion-font-family": fontStack,
    "--orion-font-size": fontSizePx,
    "--orion-density-pad": densityPad,
    "--orion-motion-duration": motionDur,
    // Legacy aliases for smooth compatibility across existing styles
    "--bg-primary": bg,
    "--bg-rail": rail,
    "--bg-sidebar": sidebar,
    "--bg-surface": surface,
    "--bg-hover": surfaceHover,
    "--bg-selected": surfaceSelected,
    "--bg-input": input,
    "--border-default": border,
    "--border-subtle": border,
    "--text-primary": fg,
    "--text-secondary": fg,
    "--text-muted": textSecondary,
    "--accent": accent,
  };

  for (const [k, v] of Object.entries(vars)) {
    root.style.setProperty(k, v);
  }
  root.style.backgroundColor = bg;
  if (document.body) {
    document.body.style.backgroundColor = bg;
    document.body.style.color = fg;
    document.body.style.fontFamily = fontStack;
    document.body.style.fontSize = fontSizePx;
  }

  try {
    localStorage.setItem(THEME_STORAGE_KEY, JSON.stringify({ appearance, vars, mode: effectiveMode }));
  } catch {
    // Ignore storage quota errors
  }
}

export function loadCachedAppearance(): AppearancePreferences | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = localStorage.getItem(THEME_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as { appearance?: AppearancePreferences };
    return parsed?.appearance || null;
  } catch {
    return null;
  }
}

export function exportThemeJson(appearance: AppearancePreferences): string {
  return JSON.stringify(
    {
      schema: "orion.theme.v1",
      appearance,
    },
    null,
    2
  );
}

export function parseAndValidateThemeJson(rawJson: string): AppearancePreferences {
  const parsed = JSON.parse(rawJson) as { schema?: string; appearance?: Partial<AppearancePreferences> };
  const candidate = parsed?.appearance || (parsed as unknown as Partial<AppearancePreferences>);
  if (!candidate || typeof candidate !== "object") {
    throw new Error("Invalid theme JSON structure.");
  }
  const preset = candidate.preset && candidate.preset in THEME_PRESETS ? candidate.preset : "orion-dark";
  const bg = candidate.background_color || THEME_PRESETS[preset].bg;
  const fg = candidate.foreground_color || THEME_PRESETS[preset].text;
  const accent = candidate.accent_color || THEME_PRESETS[preset].accent;

  const check = validateThemeContrast(bg, fg);
  if (!check.valid) {
    throw new Error(check.message || "Theme contrast check failed.");
  }
  if (!isValidHexColor(accent)) {
    throw new Error("Invalid hex accent color.");
  }

  return {
    color_mode: candidate.color_mode === "light" || candidate.color_mode === "dark" || candidate.color_mode === "system"
      ? candidate.color_mode
      : THEME_PRESETS[preset].mode,
    preset,
    accent_color: accent,
    background_color: bg,
    foreground_color: fg,
    font_family:
      candidate.font_family === "inter" || candidate.font_family === "system" || candidate.font_family === "mono"
        ? candidate.font_family
        : "inter",
    font_size: candidate.font_size === "sm" || candidate.font_size === "md" || candidate.font_size === "lg" ? candidate.font_size : "md",
    density:
      candidate.density === "compact" || candidate.density === "comfortable" || candidate.density === "spacious"
        ? candidate.density
        : "comfortable",
    reduced_motion: Boolean(candidate.reduced_motion),
    custom_overrides: {},
  };
}
