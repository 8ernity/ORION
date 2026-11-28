/** Language detection and display utilities for Monaco Editor & Repository Explorer. */

export function detectMonacoLanguage(filePath: string): string {
  const lower = filePath.toLowerCase();
  const base = lower.split("/").pop() || lower;
  if (base === "dockerfile" || base.startsWith("dockerfile.")) return "dockerfile";
  if (base === "makefile") return "makefile";
  const ext = base.includes(".") ? base.split(".").pop() || "" : "";
  switch (ext) {
    case "ts":
    case "mts":
    case "cts":
      return "typescript";
    case "tsx":
      return "typescript";
    case "js":
    case "mjs":
    case "cjs":
    case "jsx":
      return "javascript";
    case "py":
    case "pyw":
      return "python";
    case "json":
    case "jsonc":
      return "json";
    case "md":
    case "mdx":
      return "markdown";
    case "rs":
      return "rust";
    case "go":
      return "go";
    case "sql":
      return "sql";
    case "css":
    case "scss":
    case "less":
      return "css";
    case "html":
    case "htm":
    case "svg":
      return "html";
    case "yml":
    case "yaml":
      return "yaml";
    case "toml":
    case "ini":
    case "cfg":
      return "ini";
    case "sh":
    case "bash":
    case "zsh":
      return "shell";
    case "ps1":
      return "powershell";
    case "c":
    case "h":
      return "c";
    case "cpp":
    case "cc":
    case "hpp":
      return "cpp";
    case "java":
      return "java";
    case "xml":
      return "xml";
    default:
      return "plaintext";
  }
}

export function formatLanguageLabel(languageId: string): string {
  switch (languageId) {
    case "typescript":
      return "TypeScript";
    case "javascript":
      return "JavaScript";
    case "python":
      return "Python";
    case "json":
      return "JSON";
    case "markdown":
      return "Markdown";
    case "rust":
      return "Rust";
    case "go":
      return "Go";
    case "sql":
      return "SQL";
    case "yaml":
      return "YAML";
    case "shell":
      return "Shell";
    case "powershell":
      return "PowerShell";
    case "dockerfile":
      return "Dockerfile";
    case "css":
      return "CSS";
    case "html":
      return "HTML";
    default:
      return languageId === "plaintext" ? "Plain Text" : languageId.toUpperCase();
  }
}

export function fileBadgeColor(filePath: string): string {
  const lang = detectMonacoLanguage(filePath);
  switch (lang) {
    case "typescript":
      return "text-sky-400";
    case "javascript":
      return "text-amber-300";
    case "python":
      return "text-emerald-400";
    case "rust":
      return "text-orange-400";
    case "json":
      return "text-yellow-400";
    case "markdown":
      return "text-indigo-300";
    case "css":
    case "html":
      return "text-pink-400";
    default:
      return "text-[var(--orion-text-muted)]";
  }
}
