"""Demo static assets are optional (absent from the Docker image)."""

from pathlib import Path

from backend.app.core.config import Settings
from backend.app import main as main_module


def test_create_app_boots_when_demo_ui_directory_is_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(
        main_module,
        "DEMO_UI_DIRECTORY",
        tmp_path / "missing-frontend-demo",
    )
    app = main_module.create_app(
        Settings(
            env="development",
            database_url=f"sqlite:///{tmp_path / 'app.db'}",
            raw_storage_path=tmp_path / "raw",
            enable_demo_ui=True,
        )
    )
    mounted = {getattr(route, "name", None) for route in app.routes}
    assert "demo-ui" not in mounted
    assert "public-ui" in mounted
    assert "redazione-ui" in mounted
