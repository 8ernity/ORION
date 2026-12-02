"""Global test fixtures and environment overrides for ORION test suite."""

import asyncio
import os
import sys
from collections.abc import AsyncGenerator, Generator
from pathlib import Path

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

# Ensure local package sources are on sys.path
ROOT = Path(__file__).resolve().parent.parent
for pkg_path in [
    ROOT / "packages" / "contracts" / "src",
    ROOT / "packages" / "policy" / "src",
    ROOT / "services" / "api" / "src",
    ROOT / "services" / "orchestrator" / "src",
    ROOT / "services" / "worker" / "src",
]:
    if str(pkg_path) not in sys.path:
        sys.path.insert(0, str(pkg_path))

# Override settings for tests
os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
os.environ["GITHUB_WEBHOOK_SECRET"] = "test-secret-123456"
os.environ["ENABLE_SANDBOX_EXECUTION"] = "true"
os.environ["SANDBOX_ADAPTER"] = "local_isolated"
os.environ["ENABLE_GITHUB_WRITE_ACTIONS"] = "false"
# A developer's .env may select github_actions; tests assume the default unless they opt in.
os.environ["ORION_REPAIR_VERIFICATION"] = "sandbox"

# Clear live provider credentials so tests do not make ambient network calls to LLMs
for _k in [
    "OPENROUTER_API_KEY",
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "OPENAI_API_KEY",
    "GROQ_API_KEY",
    "ANTHROPIC_API_KEY",
    "DEEPSEEK_API_KEY",
    "CLOUDFLARE_API_TOKEN",
    "CLOUDFLARE_ACCOUNT_ID",
]:
    os.environ.pop(_k, None)

from orion_api.db.models import Base  # noqa: E402
from orion_api.db.session import get_db  # noqa: E402
from orion_api.main import create_app  # noqa: E402


@pytest.fixture(scope="session")
def event_loop() -> Generator[asyncio.AbstractEventLoop, None, None]:
    """Create an instance of the default event loop for each test case."""
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest_asyncio.fixture
async def test_db_engine() -> AsyncGenerator[AsyncEngine, None]:
    """In-memory SQLite async engine for tests."""
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        echo=False,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture
async def test_session(test_db_engine: AsyncEngine) -> AsyncGenerator[AsyncSession, None]:
    """Provides a fresh transactional database session."""
    session_factory = async_sessionmaker(
        bind=test_db_engine,
        expire_on_commit=False,
        class_=AsyncSession,
    )
    async with session_factory() as session:
        yield session


@pytest_asyncio.fixture
async def client(
    test_db_engine: AsyncEngine, test_session: AsyncSession
) -> AsyncGenerator[AsyncClient, None]:
    """AsyncClient fixture with dependency override for get_db."""
    app = create_app()

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        yield test_session

    app.dependency_overrides[get_db] = override_get_db

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac


@pytest.fixture
def enable_github_writes(monkeypatch: pytest.MonkeyPatch) -> Generator[None, None, None]:
    """Explicitly enables GitHub write actions for the duration of the test."""
    monkeypatch.setenv("ENABLE_GITHUB_WRITE_ACTIONS", "true")
    from orion_api.config import get_settings

    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest_asyncio.fixture
async def auth_client(client: AsyncClient) -> AsyncClient:
    """Logs in as dev user and returns authenticated client with session cookie and CSRF header."""
    login_res = await client.post(
        "/auth/login/dev",
        json={"github_user_id": 12345678, "display_name": "Test Engineer", "role": "admin"},
    )
    assert login_res.status_code == 200
    client.cookies.update(login_res.cookies)
    data = login_res.json()
    if "csrf_token" in data:
        client.headers["X-CSRF-Token"] = data["csrf_token"]
    return client
