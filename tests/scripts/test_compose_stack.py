from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def test_compose_is_production_like_and_scheduler_is_opt_in():
    compose = (ROOT / "compose.yaml").read_text(encoding="utf-8")
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    dockerignore = (ROOT / ".dockerignore").read_text(encoding="utf-8")

    assert "env_file:" in compose
    assert ".env.production" in compose
    assert "compose.dev.yaml" in compose
    assert "python -m alembic upgrade head" in compose
    assert "python -m scripts.run_web" in compose
    assert "127.0.0.1:8000:8000" in compose
    assert "verapolitica_raw:/var/lib/verapolitica/raw" in compose
    assert "profiles:" in compose
    assert '"scheduler"' in compose or "- scheduler" in compose
    assert "--reload" not in compose
    assert "prepare_demo" not in compose
    assert "ollama" not in compose.casefold()
    assert "qwen" not in compose.casefold()

    assert "USER verapolitica" in dockerfile
    assert 'CMD ["python", "-m", "scripts.run_web"]' in dockerfile
    assert "/health/live" in dockerfile
    assert "/var/lib/verapolitica/raw" in dockerfile
    assert "COPY data /app/data" in dockerfile
    assert "chown -R verapolitica:verapolitica /app" not in dockerfile
    assert "privileged" not in compose
    assert "docker.sock" not in compose
    assert "5432:5432" not in compose

    ignored = {
        line.strip()
        for line in dockerignore.splitlines()
        if line.strip() and not line.strip().startswith("#")
    }
    assert "frontend/demo" in dockerignore
    assert "tests" in dockerignore
    assert ".env.*" in dockerignore
    assert "data" not in ignored
    assert "data/unified_demo" in ignored
    assert "data/fixtures/archive/legislatures.json" not in ignored
    assert "data/fixtures" not in ignored


def test_dev_compose_is_development_and_cross_platform():
    compose = (ROOT / "compose.dev.yaml").read_text(encoding="utf-8")
    example = (ROOT / ".env.docker.example").read_text(encoding="utf-8")
    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    docs = (ROOT / "docs" / "local_docker.md").read_text(encoding="utf-8")

    assert "VERAPOLITICA_ENV: development" in compose
    assert ".env.production" not in compose
    assert "python -m alembic upgrade head" in compose
    assert "python -m scripts.seed_docker_dev" in compose
    assert "python -m scripts.run_web" in compose
    assert "127.0.0.1:8000:8000" in compose
    assert "127.0.0.1:5432:5432" in compose
    assert "verapolitica_dev_pg" in compose
    assert "VERAPOLITICA_ENABLE_DEMO_UI" in compose
    assert "required: false" in compose
    assert "profiles:" not in compose
    assert "prepare_demo" not in compose
    assert "--reload" not in compose

    assert "VERAPOLITICA_ENV=development" in example
    assert "!.env.docker.example" in gitignore
    assert "compose.dev.yaml" in docs
    assert "PowerShell" in docs
    assert "5432" in docs



def test_production_compose_helper_requires_env_file(tmp_path, monkeypatch):
    script = ROOT / "scripts" / "run_production_compose.sh"
    assert script.is_file()
    text = script.read_text(encoding="utf-8")
    assert ".env.production" in text
    assert "docker compose --env-file" in text
    assert "production_deployment.md" in text
    assert "run_demo" not in text

