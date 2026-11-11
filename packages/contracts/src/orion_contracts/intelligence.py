"""Domain contracts for repository intelligence, AST indexing, and search (Deliverable P5-01)."""

from uuid import UUID

from pydantic import BaseModel, Field


class SymbolIndexEntry(BaseModel):
    """Indexed code symbol (function, class, or method) with provenance."""

    repo_id: UUID
    commit_sha: str
    file_path: str
    symbol_name: str
    symbol_type: str  # "function", "class", "async_function"
    start_line: int
    end_line: int
    docstring: str | None = None
    signature: str | None = None


class ProvenanceSearchResult(BaseModel):
    """Search match with verifiable commit and file provenance."""

    symbol: SymbolIndexEntry
    snippet: str
    score: float = 1.0


class TechnicalDebtFinding(BaseModel):
    """Detected dead code, unused imports, or hygiene issue."""

    file_path: str
    line: int
    rule_id: str
    description: str
    severity: str  # "info", "low", "medium", "high"
    fix_available: bool = False
    proposed_content: str | None = None


class ChangelogEntry(BaseModel):
    """Source-grounded changelog entry linked to commit or PR."""

    pr_number: int | None = None
    commit_sha: str
    category: str  # "feat", "fix", "chore", "docs", "security"
    description: str
    impact: str
    verified_files: list[str] = Field(default_factory=list)
