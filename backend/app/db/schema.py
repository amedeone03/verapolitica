from __future__ import annotations

import logging
from pathlib import Path

from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine, make_url

from backend.app.core.config import Settings
from backend.app.db.base import Base


logger = logging.getLogger("verapolitica.db")
REPOSITORY_ROOT = Path(__file__).resolve().parents[3]


def is_sqlite(database_url: str) -> bool:
    return make_url(database_url).drivername.startswith("sqlite")


def is_postgresql(database_url: str) -> bool:
    return make_url(database_url).drivername.startswith("postgresql")


def dialect_name(database_url: str) -> str:
    driver = make_url(database_url).drivername
    if driver.startswith("sqlite"):
        return "sqlite"
    if driver.startswith("postgresql"):
        return "postgresql"
    return driver.split("+", 1)[0]


def alembic_config(database_url: str | None = None) -> Config:
    config = Config(str(REPOSITORY_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(REPOSITORY_ROOT / "alembic"))
    if database_url is not None:
        config.set_main_option("sqlalchemy.url", database_url)
    return config


def current_revision(engine: Engine) -> str | None:
    with engine.connect() as connection:
        return MigrationContext.configure(connection).get_current_revision()


def head_revision(database_url: str | None = None) -> str | None:
    return ScriptDirectory.from_config(alembic_config(database_url)).get_current_head()


def schema_is_current(engine: Engine, database_url: str | None = None) -> bool:
    current = current_revision(engine)
    return current is not None and current == head_revision(database_url)


def prepare_sqlite_schema(engine: Engine) -> None:
    """Create missing tables for lightweight SQLite test/demo/local use."""

    Base.metadata.create_all(engine)
    _add_missing_sqlite_columns(engine)
    # Migrations seed the legislature reference table; create_all does not.
    from backend.app.services.archive_service import ArchiveService
    from sqlalchemy.orm import sessionmaker

    ArchiveService(sessionmaker(engine, expire_on_commit=False)).load_legislature_fixture()


# Columns added to existing tables after a local demo database was built.
# create_all creates missing tables but never alters existing ones.
_LATE_SQLITE_COLUMNS = (
    ("editorial_posts", "blocks", "JSON"),
    ("editorial_posts", "classification_code", "VARCHAR(40)"),
    ("politician_proceedings", "category", "VARCHAR(20) NOT NULL DEFAULT 'proceeding'"),
)


def _add_missing_sqlite_columns(engine: Engine) -> None:
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    with engine.begin() as connection:
        for table, column, sql_type in _LATE_SQLITE_COLUMNS:
            if table not in tables:
                continue
            names = {item["name"] for item in inspector.get_columns(table)}
            if column not in names:
                connection.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {column} {sql_type}")
                if (table, column) == ("politician_proceedings", "category"):
                    _backfill_proceeding_category(connection)


def _backfill_proceeding_category(connection) -> None:
    """Same rule as the Alembic migration f3a7c9d21b48, for local SQLite demos."""

    import json

    from backend.app.models import proceeding_category_for

    for row_id, types in connection.exec_driver_sql("SELECT id, proceeding_types FROM politician_proceedings").fetchall():
        values = types if isinstance(types, list) else json.loads(types or "[]")
        category = proceeding_category_for(values).value
        if category != "proceeding":
            connection.exec_driver_sql("UPDATE politician_proceedings SET category = ? WHERE id = ?", (category, row_id))


def prepare_runtime_schema(engine: Engine, settings: Settings) -> None:
    """Keep SQLite create_all for local convenience; never auto-migrate PostgreSQL."""

    if is_sqlite(settings.database_url):
        prepare_sqlite_schema(engine)
        return
    current = current_revision(engine)
    head = head_revision(settings.database_url)
    if current != head:
        logger.warning(
            "database schema revision %s is behind Alembic head %s; "
            "run `alembic upgrade head` before relying on this database",
            current,
            head,
        )


def require_persistent_schema(engine: Engine, settings: Settings) -> None:
    if is_sqlite(settings.database_url):
        prepare_sqlite_schema(engine)
        return
    inspector = inspect(engine)
    if "sources" not in inspector.get_table_names():
        raise RuntimeError(
            "PostgreSQL schema is missing; run `alembic upgrade head` first"
        )
    if not schema_is_current(engine, settings.database_url):
        logger.warning(
            "PostgreSQL schema revision %s is not Alembic head %s",
            current_revision(engine),
            head_revision(settings.database_url),
        )


def schema_health(engine: Engine, settings: Settings) -> dict[str, object]:
    """Public health payload. Never includes connection secrets."""

    database = "ok"
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception:
        database = "error"
    revision: str | None = None
    head: str | None = None
    try:
        revision = current_revision(engine)
        head = head_revision(settings.database_url)
    except Exception:
        logger.debug("schema revision lookup failed", exc_info=True)
    return {
        "status": "ok" if database == "ok" else "degraded",
        "database": database,
        "dialect": dialect_name(settings.database_url),
        "schema_revision": revision,
        "schema_head": head,
        "schema_current": bool(revision and head and revision == head),
        "scheduler_enabled": settings.scheduler_enabled,
    }


def readiness_payload(engine: Engine, settings: Settings) -> tuple[bool, dict[str, object]]:
    """DB connectivity plus schema-at-head when Alembic is in use."""

    payload = schema_health(engine, settings)
    schema_required = is_postgresql(settings.database_url)
    if not schema_required:
        try:
            schema_required = "alembic_version" in inspect(engine).get_table_names()
        except Exception:
            schema_required = False
    ready = payload["database"] == "ok" and (
        bool(payload["schema_current"]) if schema_required else True
    )
    payload["status"] = "ok" if ready else "not_ready"
    payload["ready"] = ready
    return ready, payload
