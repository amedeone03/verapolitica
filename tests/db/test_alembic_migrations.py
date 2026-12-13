from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import inspect

from backend.app.db.base import Base
from backend.app.db.schema import (
    alembic_config,
    current_revision,
    head_revision,
)
from backend.app.models import Source  # noqa: F401 — register metadata

from tests.db.conftest import EXPECTED_TABLES, constraint_names, migrate_sqlite

# Shared trunk through topics (M1).
ALEMBIC_LINEAR = (
    "1864a1eb302a",
    "b7c4e2a91f10",
    "c8d5f3b02a21",
    "d1a7e5b94c30",
    "e2b8f6c03d41",
    "f3c9a7d14e52",
    "a4d8c1e7f310",
    "b9e3d2f41a60",
    "c2f4e8a17b93",
    "d5a9c3e81f07",
    "e8c2b4d05a16",
    "a1f6c9d27e48",
    "f3a7c9d21b48",
    "b4e1d7c93a52",
    "c6f2a8e15d34",
    "g4e8c1a92b70",
    "h5b2c9d84e01",
)

# Sibling heads after M1: M2 parliamentary spine + M3 news classification.
ALEMBIC_BRANCH_PARENTS = {
    "i6c3d0e95f12": "h5b2c9d84e01",
    "i7d4e1f06a23": "h5b2c9d84e01",
}

ALEMBIC_MERGE = "j8f5a2b16c34"
# Post-merge linear trunk (Milestone 5+).
ALEMBIC_POST_MERGE = ("k9a6b3c27d45", "l0c8e5f49a67")
ALEMBIC_HEAD = ALEMBIC_POST_MERGE[-1]


def test_alembic_chain_is_linear_single_head():
    script = ScriptDirectory.from_config(alembic_config())
    assert script.get_heads() == [ALEMBIC_HEAD]
    assert script.get_base() == ALEMBIC_LINEAR[0]

    for index, revision_id in enumerate(ALEMBIC_LINEAR):
        revision = script.get_revision(revision_id)
        expected_down = ALEMBIC_LINEAR[index - 1] if index else None
        assert revision.down_revision == expected_down

    for revision_id, parent in ALEMBIC_BRANCH_PARENTS.items():
        revision = script.get_revision(revision_id)
        assert revision.down_revision == parent

    merge = script.get_revision(ALEMBIC_MERGE)
    assert set(merge.down_revision) == set(ALEMBIC_BRANCH_PARENTS)

    post_merge = (ALEMBIC_MERGE, *ALEMBIC_POST_MERGE)
    for index, revision_id in enumerate(ALEMBIC_POST_MERGE):
        revision = script.get_revision(revision_id)
        assert revision.down_revision == post_merge[index]


def test_alembic_upgrade_creates_current_schema(tmp_path):
    url, engine, _factory = migrate_sqlite(tmp_path)
    try:
        tables = set(inspect(engine).get_table_names())
        assert EXPECTED_TABLES <= tables
        assert "alembic_version" in tables
        assert current_revision(engine) == head_revision(url)
        assert current_revision(engine) is not None
        names = constraint_names(engine, "ingestion_job_runs")
        assert "uq_ingestion_job_runs_running_name" in names
        politician_ids = constraint_names(engine, "politician_source_identifiers")
        assert "uq_politician_source_identifiers_source_value" in politician_ids
        municipality_checks = constraint_names(engine, "municipalities")
        assert "ck_municipalities_istat_code" in municipality_checks
        proposal_ids = constraint_names(engine, "proposal_source_identifiers")
        assert "uq_proposal_source_identity" in proposal_ids
        editorial_columns = {
            column["name"] for column in inspect(engine).get_columns("editorial_posts")
        }
        assert "classification_code" in editorial_columns
    finally:
        engine.dispose()


def test_alembic_downgrade_and_reupgrade(tmp_path):
    url, engine, _factory = migrate_sqlite(tmp_path)
    cfg = alembic_config(url)
    try:
        command.downgrade(cfg, "b7c4e2a91f10")
        assert current_revision(engine) == "b7c4e2a91f10"
        assert "pledge_assessments" not in inspect(engine).get_table_names()
        assert "politicians" in inspect(engine).get_table_names()
        assert "referendums" not in inspect(engine).get_table_names()
        municipality_columns = {
            column["name"] for column in inspect(engine).get_columns("municipalities")
        }
        assert "search_primary" in municipality_columns
        command.upgrade(cfg, "head")
        assert current_revision(engine) == head_revision(url)
        assert EXPECTED_TABLES <= set(inspect(engine).get_table_names())
        municipality_columns = {
            column["name"] for column in inspect(engine).get_columns("municipalities")
        }
        assert "search_primary" in municipality_columns
        editorial_columns = {
            column["name"] for column in inspect(engine).get_columns("editorial_posts")
        }
        assert "classification_code" in editorial_columns
    finally:
        engine.dispose()


def test_migrated_schema_matches_sqlalchemy_metadata(tmp_path):
    _url, engine, _factory = migrate_sqlite(tmp_path)
    try:
        migrated = set(inspect(engine).get_table_names()) - {"alembic_version"}
        modeled = set(Base.metadata.tables)
        assert modeled == migrated
    finally:
        engine.dispose()
