"""Commit-scoped AST indexer extracting code symbols with provenance (Deliverable P5-01)."""

import ast
import logging
from pathlib import Path
from uuid import UUID

from orion_contracts.intelligence import SymbolIndexEntry

logger = logging.getLogger(__name__)


class RepoIntelligenceIndexer:
    """Extracts code symbols, signatures, and hierarchy from a repository snapshot at an exact commit SHA."""

    def index_directory(
        self,
        directory: Path,
        repo_id: UUID,
        commit_sha: str,
    ) -> list[SymbolIndexEntry]:
        """Recursively parses all Python files under directory without executing code."""
        symbols: list[SymbolIndexEntry] = []
        if not directory.exists():
            logger.warning("Directory does not exist for indexing", extra={"dir": str(directory)})
            return symbols

        for file_path in directory.rglob("*.py"):
            # Skip virtual environments or caches
            if any(part in (".venv", "node_modules", "__pycache__", ".git") for part in file_path.parts):
                continue

            rel_path = str(file_path.relative_to(directory)).replace("\\", "/")
            try:
                content = file_path.read_text(encoding="utf-8", errors="replace")
                file_symbols = self.index_source_code(
                    source_code=content,
                    file_path=rel_path,
                    repo_id=repo_id,
                    commit_sha=commit_sha,
                )
                symbols.extend(file_symbols)
            except Exception as e:
                # Poisoning resilience: corrupted or adversarial files never crash indexer
                logger.warning(
                    "Skipping unparseable or malicious source file",
                    extra={"file": rel_path, "error": str(e)},
                )

        return symbols

    def index_source_code(
        self,
        source_code: str,
        file_path: str,
        repo_id: UUID,
        commit_sha: str,
    ) -> list[SymbolIndexEntry]:
        """Parses AST for a single source file and extracts classes, functions, and docstrings."""
        entries: list[SymbolIndexEntry] = []
        try:
            tree = ast.parse(source_code)
        except SyntaxError:
            logger.debug("Syntax error parsing file for AST indexing", extra={"file": file_path})
            return entries

        lines = source_code.splitlines()

        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                doc = ast.get_docstring(node)
                start_l = getattr(node, "lineno", 1)
                end_l = getattr(node, "end_lineno", start_l)

                sig_line = lines[start_l - 1].strip() if start_l <= len(lines) else ""
                sym_type = "async_function" if isinstance(node, ast.AsyncFunctionDef) else "function"

                entries.append(
                    SymbolIndexEntry(
                        repo_id=repo_id,
                        commit_sha=commit_sha,
                        file_path=file_path,
                        symbol_name=node.name,
                        symbol_type=sym_type,
                        start_line=start_l,
                        end_line=end_l,
                        docstring=doc,
                        signature=sig_line,
                    )
                )

            elif isinstance(node, ast.ClassDef):
                doc = ast.get_docstring(node)
                start_l = getattr(node, "lineno", 1)
                end_l = getattr(node, "end_lineno", start_l)
                sig_line = lines[start_l - 1].strip() if start_l <= len(lines) else ""

                entries.append(
                    SymbolIndexEntry(
                        repo_id=repo_id,
                        commit_sha=commit_sha,
                        file_path=file_path,
                        symbol_name=node.name,
                        symbol_type="class",
                        start_line=start_l,
                        end_line=end_l,
                        docstring=doc,
                        signature=sig_line,
                    )
                )

        return entries
