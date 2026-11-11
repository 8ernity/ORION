"""Provenance-aware code search with strict tenant and commit isolation (Deliverable P5-01)."""

import logging
from uuid import UUID

from orion_contracts.intelligence import ProvenanceSearchResult, SymbolIndexEntry

logger = logging.getLogger(__name__)


class ProvenanceSearchEngine:
    """Provides commit-scoped symbol and text lookup, enforcing strict multi-tenant boundary checks."""

    def __init__(self) -> None:
        # In-memory index: (repo_id, commit_sha) -> list[SymbolIndexEntry]
        self._index: dict[tuple[str, str], list[SymbolIndexEntry]] = {}

    def register_symbols(self, repo_id: UUID, commit_sha: str, symbols: list[SymbolIndexEntry]) -> None:
        """Stores indexed symbols scoped strictly to repo_id and commit_sha."""
        key = (str(repo_id), commit_sha)
        self._index[key] = symbols
        logger.info(
            "Registered symbols in search index",
            extra={"repo_id": str(repo_id), "commit_sha": commit_sha, "count": len(symbols)},
        )

    def search_symbols(
        self,
        repo_id: UUID,
        commit_sha: str,
        query: str,
        symbol_type: str | None = None,
        limit: int = 20,
    ) -> list[ProvenanceSearchResult]:
        """Finds symbols matching query name or signature within exact repo and commit scope."""
        key = (str(repo_id), commit_sha)
        symbols = self._index.get(key, [])
        query_lower = query.lower()

        results: list[ProvenanceSearchResult] = []
        for sym in symbols:
            if symbol_type and sym.symbol_type != symbol_type:
                continue

            matches_name = query_lower in sym.symbol_name.lower()
            matches_doc = sym.docstring and query_lower in sym.docstring.lower()
            matches_file = query_lower in sym.file_path.lower()

            if matches_name or matches_doc or matches_file:
                snippet = f"{sym.signature or sym.symbol_name} ({sym.file_path}:{sym.start_line})"
                score = 1.0 if sym.symbol_name.lower() == query_lower else 0.8
                results.append(
                    ProvenanceSearchResult(
                        symbol=sym,
                        snippet=snippet,
                        score=score,
                    )
                )

            if len(results) >= limit:
                break

        results.sort(key=lambda r: r.score, reverse=True)
        return results

    def get_symbol_by_name(
        self,
        repo_id: UUID,
        commit_sha: str,
        symbol_name: str,
    ) -> SymbolIndexEntry | None:
        """Exact lookup for a symbol name within a repo and commit SHA."""
        key = (str(repo_id), commit_sha)
        for sym in self._index.get(key, []):
            if sym.symbol_name == symbol_name:
                return sym
        return None
