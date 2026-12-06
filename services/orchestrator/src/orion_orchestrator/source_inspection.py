"""Bounded, credential-safe source inspection helpers used by the agent runtime."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from orion_api.services.repository_source import RepositorySourceError
from orion_worker.security_scanner import sanitize_secret_text

CODE_SUFFIXES = {".py", ".ts", ".tsx", ".js", ".jsx", ".rs", ".go", ".java", ".rb", ".php", ".cs"}
IGNORED = {".git", "node_modules", ".venv", "__pycache__", ".next", "dist", "build"}


def sensitive_path(path: str) -> bool:
    parts = path.replace("\\", "/").lower().split("/")
    return any(
        p.startswith(".env")
        or p in {"secrets", "credentials", "orion.db"}
        or "private_key" in p
        or "id_rsa" in p
        or p.endswith((".pem", ".key", ".p12", ".pfx"))
        for p in parts
    )


def file_page(result: dict[str, Any], offset: int = 0, limit: int = 4000) -> dict[str, Any]:
    content = str(result["content"])
    content = re.sub(
        r"-----BEGIN [^-]*PRIVATE KEY-----.*?-----END [^-]*PRIVATE KEY-----",
        lambda m: "\n".join("[REDACTED PRIVATE KEY]" for _ in m.group().splitlines()),
        content,
        flags=re.S,
    )
    content = sanitize_secret_text(content)
    if offset < 0 or offset > len(content) or not 1 <= limit <= 4000:
        raise RepositorySourceError(
            "INVALID_SOURCE_RANGE", "Use offset >= 0 and limit between 1 and 4000.", 400
        )
    end = min(offset + limit, len(content))
    return {
        **{k: v for k, v in result.items() if k != "content"},
        "content": content[offset:end],
        "offset": offset,
        "end_offset": end,
        "start_line": content.count("\n", 0, offset) + 1,
        "end_line": content.count("\n", 0, end) + 1,
        "total_characters": len(content),
        "next_offset": end if end < len(content) else None,
        "range_basis": "redacted_text",
    }


def source_candidates(paths: list[str], prompt: str, previous: list[str]) -> list[str]:
    terms = set(re.findall(r"[a-z_]{4,}", prompt.lower())) | {"auth", "security", "routes", "main", "server"}
    dep_intent = bool(
        re.search(r"\b(dependenc(?:y|ies)|lockfiles?|package(?:-lock)?|npm|pip|sca|cve|upgrade)\b", prompt, re.I)
    )
    exclude_workflows = bool(
        re.search(r"without\s+(?:editing|touching|modifying).{0,30}workflows?|application/dependency\s+files\s+only", prompt, re.I)
    )
    safe = [p for p in paths if not sensitive_path(p) and not (set(Path(p).parts) & IGNORED)]

    def score(p: str) -> tuple[int, str]:
        p_norm = p.replace("\\", "/").lower()
        name = Path(p_norm).name
        value = 20 if Path(p).suffix in CODE_SUFFIXES else 0
        if dep_intent and name in {"package.json", "requirements.txt", "requirements-dev.txt", "pyproject.toml"}:
            value += 40
        elif dep_intent and name in {"package-lock.json", "requirements.lock"}:
            value += 14
        value += 12 if p in previous else 0
        value += sum(3 for term in terms if term in p_norm)
        if exclude_workflows and ".github/workflows/" in p_norm:
            value -= 30
        value -= 25 if "test" in p_norm or p.endswith(".d.ts") else 0
        return -value, p

    return sorted(safe, key=score)


def search_source(root: Path, args: dict[str, Any]) -> dict[str, Any]:
    query = str(args.get("query", ""))
    if not query or len(query) > 200:
        raise RepositorySourceError(
            "INVALID_SEARCH_QUERY", "Search query must contain 1 to 200 characters.", 400
        )
    regex = bool(args.get("regex", True))
    # Repetition/backreferences/lookarounds are deliberately excluded: model-provided
    # patterns must not cause catastrophic backtracking on untrusted repository text.
    if regex and (re.search(r"[()*+?{}]", query) or re.search(r"\\[1-9]", query)):
        raise RepositorySourceError(
            "UNSUPPORTED_SEARCH_REGEX",
            "Use literals, alternatives (a|b), character classes or anchors; use regex=false for literal punctuation.",
            400,
        )
    try:
        pattern = re.compile(query if regex else re.escape(query))
    except re.error as exc:
        raise RepositorySourceError("INVALID_SEARCH_REGEX", "Invalid search expression.", 400) from exc
    root = root.resolve()
    target = (root / str(args.get("path", "."))).resolve()
    if not target.is_relative_to(root):
        raise RepositorySourceError("INVALID_SOURCE_PATH", "Search path escapes the sandbox.", 400)
    if not target.exists():
        raise RepositorySourceError("SOURCE_FILE_NOT_FOUND", "Search subtree does not exist.", 404)
    matches: list[dict[str, Any]] = []
    scanned: list[str] = []
    skipped = 0
    for p in sorted(target.rglob("*")) if target.is_dir() else [target]:
        rel = p.relative_to(root).as_posix()
        if not p.is_file() or p.is_symlink() or not p.resolve().is_relative_to(root):
            continue
        if sensitive_path(rel) or set(p.relative_to(root).parts) & IGNORED:
            continue
        if len(scanned) >= 2000 or len(matches) >= 30:
            return {"matches": matches, "files_searched": scanned, "skipped": skipped, "truncated": True}
        try:
            if p.stat().st_size > 512 * 1024:
                skipped += 1
                continue
            content = p.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            skipped += 1
            continue
        scanned.append(rel)
        for line_number, line in enumerate(content.splitlines(), 1):
            if pattern.search(line[:8000]):
                matches.append(
                    {
                        "path": rel,
                        "line": line_number,
                        "location": f"{rel}:{line_number}",
                        "text": sanitize_secret_text(line)[:300],
                    }
                )
                if len(matches) >= 30:
                    break
    return {
        "matches": matches,
        "files_searched": scanned,
        "skipped": skipped,
        "truncated": len(matches) >= 30,
    }
