import { describe, expect, it } from "vitest";
import { parseDesktopRoute } from "./router";
import {
  detectMonacoLanguage,
  formatLanguageLabel,
} from "@web/components/ide/editorLanguages";

describe("ORION IDE Workspace & Language Utilities", () => {
  it("parses /workspace routes cleanly for dedicated IDE mode", () => {
    expect(parseDesktopRoute("/workspace")).toMatchObject({ name: "workspace" });
    expect(parseDesktopRoute("/workspace/sess-123")).toMatchObject({
      name: "workspace",
      sessionId: "sess-123",
    });
  });

  it("maps 15+ source file extensions to Monaco languages accurately", () => {
    const cases: [string, string, string][] = [
      ["src/app.ts", "typescript", "TypeScript"],
      ["components/Button.tsx", "typescript", "TypeScript"],
      ["services/main.py", "python", "Python"],
      ["Cargo.toml", "ini", "INI"],
      ["src/lib.rs", "rust", "Rust"],
      ["cmd/server.go", "go", "Go"],
      ["schema.sql", "sql", "SQL"],
      ["Dockerfile", "dockerfile", "Dockerfile"],
      ["README.md", "markdown", "Markdown"],
      [".github/workflows/ci.yml", "yaml", "YAML"],
      ["scripts/build.ps1", "powershell", "PowerShell"],
      ["scripts/deploy.sh", "shell", "Shell"],
      ["package.json", "json", "JSON"],
    ];
    for (const [path, lang, label] of cases) {
      expect(detectMonacoLanguage(path)).toBe(lang);
      expect(formatLanguageLabel(lang)).toBe(label);
    }
  });
});
