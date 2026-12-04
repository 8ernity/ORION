import asyncio
from logging.config import fileConfig

from alembic import context
from orion_api.config import get_settings, normalize_database_url
from orion_api.db.models import Base
from sqlalchemy import pool, text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    settings = get_settings()
    url = normalize_database_url(settings.database_url)
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def _ensure_postgres_alembic_version_width(connection: Connection) -> None:
    """Widen alembic_version.version_num on PostgreSQL so revision IDs > 32 chars fit."""
    if connection.dialect.name != "postgresql":
        return
    connection.execute(
        text(
            "CREATE TABLE IF NOT EXISTS alembic_version ("
            "version_num VARCHAR(128) NOT NULL, "
            "CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)"
            ")"
        )
    )
    connection.execute(
        text(
            "DO $$ BEGIN "
            "IF EXISTS ("
            "  SELECT 1 FROM information_schema.columns "
            "  WHERE table_schema = current_schema() "
            "    AND table_name = 'alembic_version' "
            "    AND column_name = 'version_num' "
            "    AND character_maximum_length IS NOT NULL "
            "    AND character_maximum_length < 128"
            ") THEN "
            "  ALTER TABLE alembic_version ALTER COLUMN version_num TYPE VARCHAR(128); "
            "END IF; "
            "END $$;"
        )
    )


def do_run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        _ensure_postgres_alembic_version_width(connection)
        context.run_migrations()


async def run_async_migrations() -> None:
    settings = get_settings()
    config_section = config.get_section(config.config_ini_section, {})
    config_section["sqlalchemy.url"] = normalize_database_url(settings.database_url)

    connectable = async_engine_from_config(
        config_section,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
