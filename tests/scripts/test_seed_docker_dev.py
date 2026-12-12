from sqlalchemy import select

from backend.app.core.config import get_settings
from backend.app.db.base import Base
from backend.app.db.session import create_db_engine, create_session_factory
from backend.app.models import EditorialPost, EditorialPostStatus
from scripts.seed_docker_dev import SEED_TITLE, SeedSafetyError, seed_docker_dev


def test_seed_docker_dev_is_idempotent_and_publishes(tmp_path, monkeypatch):
    db = tmp_path / "seed.db"
    monkeypatch.setenv("VERAPOLITICA_ENV", "development")
    monkeypatch.setenv("VERAPOLITICA_DATABASE_URL", f"sqlite:///{db}")
    monkeypatch.setenv("VERAPOLITICA_RAW_STORAGE_PATH", str(tmp_path / "raw"))
    get_settings.cache_clear()

    engine = create_db_engine(f"sqlite:///{db}")
    Base.metadata.create_all(engine)
    engine.dispose()

    first = seed_docker_dev()
    second = seed_docker_dev()
    assert first["status"] == "seeded"
    assert second["status"] == "skipped"

    factory = create_session_factory(create_db_engine(f"sqlite:///{db}"))
    with factory() as session:
        post = session.scalar(select(EditorialPost).where(EditorialPost.title == SEED_TITLE))
        assert post is not None
        assert post.status is EditorialPostStatus.PUBLISHED
        assert post.created_by != post.reviewed_by
    get_settings.cache_clear()


def test_seed_docker_dev_refuses_production(monkeypatch):
    import pytest

    monkeypatch.setenv("VERAPOLITICA_ENV", "production")
    get_settings.cache_clear()
    try:
        with pytest.raises(SeedSafetyError, match="production"):
            seed_docker_dev()
    finally:
        monkeypatch.delenv("VERAPOLITICA_ENV", raising=False)
        get_settings.cache_clear()
