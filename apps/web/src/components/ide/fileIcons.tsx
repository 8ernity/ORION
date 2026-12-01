"use client";

import React from "react";
import {
  Braces,
  ChevronDown,
  ChevronRight,
  Code2,
  Container,
  Database,
  File,
  FileArchive,
  FileCode2,
  FileImage,
  FileSpreadsheet,
  FileText,
  Folder,
  FolderOpen,
  GitBranch,
  Lock,
  Settings,
  SlidersHorizontal,
  Terminal,
} from "lucide-react";

export function FolderTreeGlyph({
  open,
  name,
}: {
  open: boolean;
  name?: string;
}) {
  const lower = (name || "").toLowerCase();
  const folderColor =
    lower === "docs" || lower === "documentation"
      ? "text-[#519ABA]"
      : lower === "src" || lower === "apps" || lower === "services" || lower === "app"
        ? "text-[#7EA8BE]"
        : lower === "tests" || lower === "test"
          ? "text-[#4CAF74]"
          : lower === "scripts" || lower === "config" || lower === "infra"
            ? "text-[#D7BA7D]"
            : lower === ".venv" || lower === "node_modules" || lower.startsWith("__") || lower.startsWith(".")
              ? "text-[#6A6A6A]"
              : "text-[#858585]";

  return (
    <span className="inline-flex items-center gap-1 shrink-0">
      {open ? (
        <ChevronDown className="w-3.5 h-3.5 text-[#858585] shrink-0" />
      ) : (
        <ChevronRight className="w-3.5 h-3.5 text-[#858585] shrink-0" />
      )}
      {open ? (
        <FolderOpen className={`w-4 h-4 ${folderColor} shrink-0`} strokeWidth={1.65} />
      ) : (
        <Folder className={`w-4 h-4 ${folderColor} shrink-0`} strokeWidth={1.65} />
      )}
    </span>
  );
}

export function FileTypeIcon({
  path,
  className = "w-4 h-4 shrink-0",
}: {
  path: string;
  className?: string;
}) {
  const base = (path.split("/").pop() || path).toLowerCase();
  const ext = base.includes(".") ? base.split(".").pop() || "" : "";

  if (base === "dockerfile" || base.startsWith("dockerfile.") || base === "docker-compose.yml" || base === "docker-compose.yaml") {
    return <Container className={`${className} text-[#2496ED]`} />;
  }
  if (base.startsWith(".git")) {
    return <GitBranch className={`${className} text-[#F14C4C]`} />;
  }
  if (base.startsWith(".env") || base.endsWith(".lock") || base === "package-lock.json" || base === "uv.lock" || base === "cargo.lock") {
    return <Lock className={`${className} text-[#858585]`} />;
  }

  switch (ext) {
    case "py":
    case "pyw":
      return <FileCode2 className={`${className} text-[#4B8BBE]`} />;
    case "ts":
    case "mts":
    case "cts":
      return (
        <span
          aria-hidden="true"
          className="inline-flex items-center justify-center w-4 h-4 rounded-[2px] text-[9px] font-bold leading-none tracking-tighter text-[#3178C6] shrink-0"
        >
          TS
        </span>
      );
    case "tsx":
    case "jsx":
      return <Code2 className={`${className} text-[#61DAFB]`} />;
    case "js":
    case "mjs":
    case "cjs":
      return (
        <span
          aria-hidden="true"
          className="inline-flex items-center justify-center w-4 h-4 rounded-[2px] text-[9px] font-bold leading-none tracking-tighter text-[#D7BA7D] shrink-0"
        >
          JS
        </span>
      );
    case "json":
    case "jsonc":
      return <Braces className={`${className} text-[#D7BA7D]`} />;
    case "md":
    case "mdx":
      return <FileText className={`${className} text-[#519ABA]`} />;
    case "yml":
    case "yaml":
    case "toml":
    case "ini":
    case "cfg":
    case "conf":
      return <SlidersHorizontal className={`${className} text-[#C586C0]`} />;
    case "css":
    case "scss":
    case "less":
      return <Code2 className={`${className} text-[#42A5F5]`} />;
    case "html":
    case "htm":
    case "xml":
      return <Code2 className={`${className} text-[#E37933]`} />;
    case "rs":
      return <Settings className={`${className} text-[#DEA584]`} />;
    case "go":
      return <FileCode2 className={`${className} text-[#00ADD8]`} />;
    case "sql":
    case "db":
    case "sqlite":
      return <Database className={`${className} text-[#D7BA7D]`} />;
    case "csv":
    case "tsv":
      return <FileSpreadsheet className={`${className} text-[#4CAF74]`} />;
    case "sh":
    case "bash":
    case "zsh":
    case "ps1":
    case "bat":
    case "cmd":
      return <Terminal className={`${className} text-[#4CAF74]`} />;
    case "png":
    case "jpg":
    case "jpeg":
    case "gif":
    case "webp":
    case "svg":
    case "ico":
      return <FileImage className={`${className} text-[#C586C0]`} />;
    case "zip":
    case "tar":
    case "gz":
    case "7z":
      return <FileArchive className={`${className} text-[#858585]`} />;
    case "txt":
    case "log":
    case "rst":
      return <FileText className={`${className} text-[#858585]`} />;
    default:
      return <File className={`${className} text-[#858585]`} />;
  }
}
