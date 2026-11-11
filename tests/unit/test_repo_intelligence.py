"""Unit tests for AST indexing, provenance search, and multi-tenant isolation (Deliverable P5-01)."""

from uuid import uuid4

from orion_orchestrator.intelligence.indexer import RepoIntelligenceIndexer
from orion_orchestrator.intelligence.search import ProvenanceSearchEngine


def test_ast_indexer_extracts_symbols_and_docstrings() -> None:
    """Verifies that functions, async functions, classes, and docstrings are parsed accurately."""
    indexer = RepoIntelligenceIndexer()
    repo_id = uuid4()
    commit_sha = "abc1234" * 5

    sample_code = '''"""Module docstring."""

class Calculator:
    """Calculator class for arithmetic operations."""

    def add(self, a: int, b: int) -> int:
        """Adds two integers."""
        return a + b

async def fetch_remote_data(url: str) -> str:
    """Async data fetcher."""
    return "data"
'''

    symbols = indexer.index_source_code(
        source_code=sample_code,
        file_path="src/calc.py",
        repo_id=repo_id,
        commit_sha=commit_sha,
    )

    assert len(symbols) == 3

    # Find class
    calc_cls = next(s for s in symbols if s.symbol_name == "Calculator")
    assert calc_cls.symbol_type == "class"
    assert "Calculator class" in (calc_cls.docstring or "")

    # Find sync method
    add_fn = next(s for s in symbols if s.symbol_name == "add")
    assert add_fn.symbol_type == "function"
    assert "Adds two integers" in (add_fn.docstring or "")

    # Find async function
    fetch_fn = next(s for s in symbols if s.symbol_name == "fetch_remote_data")
    assert fetch_fn.symbol_type == "async_function"
    assert "Async data fetcher" in (fetch_fn.docstring or "")


def test_ast_indexer_poisoning_resilience() -> None:
    """Corrupted syntax or malicious inputs return empty list without crashing."""
    indexer = RepoIntelligenceIndexer()
    malformed_code = "def broken_func(a, : return invalid syntax !!!"

    symbols = indexer.index_source_code(
        source_code=malformed_code,
        file_path="src/corrupted.py",
        repo_id=uuid4(),
        commit_sha="badsha123",
    )
    assert symbols == []


def test_provenance_search_engine_and_tenant_isolation() -> None:
    """Search matches symbols within tenant scope and strictly blocks cross-tenant access."""
    indexer = RepoIntelligenceIndexer()
    search = ProvenanceSearchEngine()

    repo_a = uuid4()
    repo_b = uuid4()
    sha_1 = "sha_alpha_1"
    sha_2 = "sha_beta_2"

    code_a = "def process_payment(amount: float) -> bool:\n    '''Handles billing.'''\n    return True\n"
    code_b = "def process_secret_payroll(employee_id: int) -> float:\n    return 100.0\n"

    syms_a = indexer.index_source_code(code_a, "billing.py", repo_a, sha_1)
    syms_b = indexer.index_source_code(code_b, "payroll.py", repo_b, sha_2)

    search.register_symbols(repo_a, sha_1, syms_a)
    search.register_symbols(repo_b, sha_2, syms_b)

    # Search in repo A
    results_a = search.search_symbols(repo_id=repo_a, commit_sha=sha_1, query="payment")
    assert len(results_a) == 1
    assert results_a[0].symbol.symbol_name == "process_payment"

    # Cross-tenant query: querying repo A for repo B's secret payroll symbol returns empty
    cross_tenant_res = search.search_symbols(repo_id=repo_a, commit_sha=sha_1, query="payroll")
    assert len(cross_tenant_res) == 0

    # Querying repo B with repo A's SHA returns empty
    sha_mismatch_res = search.search_symbols(repo_id=repo_b, commit_sha=sha_1, query="payroll")
    assert len(sha_mismatch_res) == 0

    # Exact lookup in repo A
    exact = search.get_symbol_by_name(repo_a, sha_1, "process_payment")
    assert exact is not None
    assert exact.symbol_name == "process_payment"
