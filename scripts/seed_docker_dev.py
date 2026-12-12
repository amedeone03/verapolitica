"""Seed a minimal published feed item for local Docker development.

Idempotent. Refuses production. Used by ``compose.dev.yaml`` after migrations
so collaborators see content on ``/app/`` without the unified-demo SQLite path.

    python -m scripts.seed_docker_dev
"""

from __future__ import annotations

from sqlalchemy import select

from backend.app.core.config import AppEnvironment, configured_environment, get_settings
from backend.app.db.session import create_db_engine, create_session_factory
from backend.app.models import EditorialPost, EditorialPostStatus, FeedScope
from backend.app.schemas.feed import Citation, EditorialPostRequest
from backend.app.services.editorial_service import EditorialService

SEED_TITLE = "Benvenuti su VeraPolitica (ambiente Docker locale)"
SEED_BODY = (
    "Questo è un post di prova creato automaticamente per lo stack Docker di "
    "sviluppo. Il database locale parte vuoto dopo le migrazioni; questo "
    "elemento riempie il feed così puoi aprire /app/ e verificare che tutto "
    "funzioni. Puoi pubblicare altre notizie dalla redazione."
)
SEED_AUTHOR = "Redattore demo"
SEED_REVIEWER = "Verificatore demo"
SEED_URL = "https://www.governo.it/"


class SeedSafetyError(RuntimeError):
    pass


def seed_docker_dev() -> dict[str, object]:
    if configured_environment() is AppEnvironment.PRODUCTION:
        raise SeedSafetyError("seed_docker_dev refuses VERAPOLITICA_ENV=production")

    settings = get_settings()
    engine = create_db_engine(settings.database_url)
    factory = create_session_factory(engine)
    try:
        with factory() as session:
            existing = session.scalar(
                select(EditorialPost.id).where(EditorialPost.title == SEED_TITLE).limit(1)
            )
            if existing is not None:
                return {"status": "skipped", "reason": "already_seeded", "post_id": existing}

        service = EditorialService(factory)
        created = service.create(
            EditorialPostRequest(
                title=SEED_TITLE,
                body=SEED_BODY,
                scope=FeedScope.NATIONAL,
                citations=(Citation(title="Governo italiano", url=SEED_URL),),
            ),
            author=SEED_AUTHOR,
        )
        published = service.publish(created.id, reviewer=SEED_REVIEWER)
        return {
            "status": "seeded",
            "post_id": published.id,
            "title": published.title,
            "feed_status": published.status.value,
        }
    finally:
        engine.dispose()


def main() -> None:
    report = seed_docker_dev()
    print(report)


if __name__ == "__main__":
    main()
