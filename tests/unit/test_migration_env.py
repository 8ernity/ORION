"""Tests for Alembic PostgreSQL version column widening in infra/migrations/env.py."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

from alembic.config import Config
from alembic.script import ScriptDirectory

REPO_ROOT = Path(__file__).resolve().parents[2]
ENV_PATH = REPO_ROOT / "infra" / "migrations" / "env.py"


def _load_env_module():
    fake_context = MagicMock()
    fake_context.config = SimpleNamespace(config_file_name=None)
    fake_context.is_offline_mode.return_value = True
    spec = importlib.util.spec_from_file_location("orion_migrations_env_test", ENV_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    import alembic

    orig_context = alembic.context
    alembic.context = fake_context  # type: ignore[misc]
    try:
        spec.loader.exec_module(module)
    finally:
        alembic.context = orig_context  # type: ignore[misc]
    return module


def test_ensure_postgres_alembic_version_width_skips_sqlite() -> None:
    module = _load_env_module()
    conn = MagicMock()
    conn.dialect.name = "sqlite"

    module._ensure_postgres_alembic_version_width(conn)

    conn.execute.assert_not_called()


def test_ensure_postgres_alembic_version_width_widens_postgresql() -> None:
    module = _load_env_module()
    conn = MagicMock()
    conn.dialect.name = "postgresql"

    module._ensure_postgres_alembic_version_width(conn)

    sql_statements = [str(call.args[0]) for call in conn.execute.call_args_list]
    assert len(sql_statements) == 2
    assert "CREATE TABLE IF NOT EXISTS alembic_version" in sql_statements[0]
    assert "VARCHAR(128)" in sql_statements[0]
    assert "ALTER TABLE alembic_version ALTER COLUMN version_num TYPE VARCHAR(128)" in sql_statements[1]


def test_all_alembic_revisions_fit_within_widened_column() -> None:
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "infra" / "migrations"))
    scripts = list(ScriptDirectory.from_config(cfg).walk_revisions())
    assert scripts
    assert all(len(script.revision) <= 128 for script in scripts)
    assert any(len(script.revision) > 32 for script in scripts)
