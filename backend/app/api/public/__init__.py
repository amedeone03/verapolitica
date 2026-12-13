from fastapi import APIRouter

from backend.app.api.public.civic import (
    glossary_router,
    referendums_router,
    voting_guides_router,
)
from backend.app.api.public.archive import router as archive_router
from backend.app.api.public.feed import media_router, router as feed_router
from backend.app.api.public.municipalities import router as municipalities_router
from backend.app.api.public.organizations import (
    groups_router,
    parties_router,
)
from backend.app.api.public.politicians import router as politicians_router
from backend.app.api.public.portraits import router as portraits_router
from backend.app.api.public.proposals import router as proposals_router
from backend.app.api.public.regions import router as regions_router
from backend.app.api.public.scorecards import router as scorecards_router
from backend.app.api.public.ask import router as ask_router
from backend.app.api.public.search import router as search_router
from backend.app.api.public.site import router as site_router
from backend.app.api.public.territories import router as territories_router
from backend.app.api.public.parliament import router as parliament_router
from backend.app.api.public.topics import router as topics_router
from backend.app.api.public.acts import router as acts_router


router = APIRouter()
router.include_router(ask_router)
router.include_router(site_router)
router.include_router(feed_router)
router.include_router(media_router)
router.include_router(archive_router)
router.include_router(search_router)
router.include_router(portraits_router)
router.include_router(politicians_router)
router.include_router(topics_router)
router.include_router(acts_router)
router.include_router(proposals_router)
router.include_router(scorecards_router)
router.include_router(regions_router)
router.include_router(territories_router)
router.include_router(parliament_router)
router.include_router(municipalities_router)
router.include_router(groups_router)
router.include_router(parties_router)
router.include_router(referendums_router)
router.include_router(voting_guides_router)
router.include_router(glossary_router)

__all__ = ["router"]
