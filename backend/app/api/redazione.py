"""Redazione console API (``/redazione/api``).

Every call is made by a named member of the redazione: each member has their
own token (``VERAPOLITICA_REDAZIONE_MEMBERS``), so the log and the approval
rules know who wrote and who verified. The console UI lives at ``/redazione``.
"""

from __future__ import annotations

import hashlib
import secrets
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, HTTPException, Path, Query, Security, status
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from backend.app.api.admin import identity_resolution as identity_admin
from backend.app.api.deps import get_api_settings, get_db_session, get_session_factory
from backend.app.core.config import DEMO_REDAZIONE_MEMBERS, Settings
from backend.app.models import (
    CAP_MAJOR_TOPICS,
    NEWS_CLASSIFICATIONS,
    IdentityResolutionCase,
    IdentityResolutionStatus,
)
from backend.app.schemas import (
    IdentityResolutionDecisionResult,
    IdentityResolutionDetailResponse,
    IdentityResolutionListResponse,
    IdentityResolutionNoteRequest,
    ResolveExistingIdentityRequest,
)
from backend.app.services import IdentityResolutionService
from backend.app.services.redazione import card as card_module
from backend.app.services.redazione import style
from backend.app.services.redazione.news_week import news_week
from backend.app.services.redazione.service import RedazioneError, RedazioneService


router = APIRouter(prefix="/redazione/api", tags=["redazione"])
_bearer = HTTPBearer(auto_error=False)


def _digest(value: str) -> bytes:
    return hashlib.sha256(value.encode("utf-8")).digest()


def current_member(
    settings: Annotated[Settings, Depends(get_api_settings)],
    credentials: Annotated[HTTPAuthorizationCredentials | None, Security(_bearer)],
) -> str:
    members = settings.redazione_member_tokens
    if not members:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "redazione non configurata")
    provided = credentials.credentials if credentials and credentials.scheme.casefold() == "bearer" else ""
    for token, name in members.items():
        if secrets.compare_digest(_digest(provided), _digest(token)):
            return name
    raise HTTPException(
        status.HTTP_401_UNAUTHORIZED,
        "accesso redazione non valido",
        headers={"WWW-Authenticate": "Bearer"},
    )


Member = Annotated[str, Depends(current_member)]


def get_service(
    factory: Annotated[sessionmaker[Session], Depends(get_session_factory)],
    settings: Annotated[Settings, Depends(get_api_settings)],
) -> RedazioneService:
    return RedazioneService(factory, leads=settings.redazione_lead_names)


Service = Annotated[RedazioneService, Depends(get_service)]


def _run(call, *args, **kwargs) -> Any:
    try:
        return call(*args, **kwargs)
    except RedazioneError as error:
        return JSONResponse(
            status_code=error.status_code,
            content={"detail": str(error), "findings": error.findings},
        )


def _create(service: RedazioneService, member: str, payload: dict, call, kind: str, item_id, *args) -> Any:
    """Create an item; a capo squadra who ticks «pubblica subito» publishes it at once.

    ``item_id`` takes the created result and returns the queue id.
    """

    try:
        result = call(*args, payload, member=member)
    except RedazioneError as error:
        return JSONResponse(
            status_code=error.status_code,
            content={"detail": str(error), "findings": error.findings},
        )
    # An admin publishes what they write; «publish_now: false» keeps a draft.
    if payload.get("publish_now") is False or not service.can_self_verify(kind, member):
        return result
    try:
        published = service.publish_own(kind, item_id(result), member=member)
    except RedazioneError as error:
        # Saved, but not publishable yet (e.g. a style error): it stays in the queue.
        return {**result, "published": False, "publish_error": str(error), "publish_findings": error.findings}
    return {**result, "published": True, "summary": published["summary"]}


@router.get("/accesso")
def access(settings: Annotated[Settings, Depends(get_api_settings)]) -> dict:
    """What the sign-in page shows. Demo members are listed only on local demos."""

    members = settings.redazione_member_tokens
    demo = not settings.is_production and members == DEMO_REDAZIONE_MEMBERS
    return {
        "configured": bool(members),
        "demo_members": [{"name": name, "token": token} for token, name in members.items()] if demo else [],
    }


@router.get("/me")
def me(member: Member, settings: Annotated[Settings, Depends(get_api_settings)]) -> dict:
    return {
        "name": member,
        "lead": member in settings.redazione_lead_names,
        "admin": member in settings.redazione_lead_names,
        "admins_named": bool(settings.redazione_lead_names),
        "leads": sorted(settings.redazione_lead_names),
        "members": sorted(set(settings.redazione_member_tokens.values())),
        "demo": not settings.is_production,
    }


@router.get("/panoramica")
def overview(
    member: Member,
    service: Service,
    session: Annotated[Session, Depends(get_db_session)],
) -> Any:
    payload = service.overview(member=member)
    payload["pending_identities"] = session.scalar(
        select(func.count(IdentityResolutionCase.id)).where(
            IdentityResolutionCase.status == IdentityResolutionStatus.PENDING
        )
    ) or 0
    return payload


@router.get("/regole")
def rules(member: Member, service: Service) -> dict:
    return {
        "news_blocks": [
            {
                "key": key,
                "label": label,
                "min": low,
                "max": high,
                "required": key in style.NEWS_REQUIRED_BLOCKS,
            }
            for key, label, low, high in style.NEWS_BLOCKS
        ],
        "news_required_blocks": sorted(style.NEWS_REQUIRED_BLOCKS),
        "news_optional_blocks": sorted(style.NEWS_OPTIONAL_BLOCKS),
        "news_total": list(style.NEWS_TOTAL_WORDS),
        "source_areas": style.SOURCE_AREAS,
        "press_side_variety_scopes": ["national"],
        "loaded_title_words": list(style.LOADED_TITLE_WORDS),
        "judgement_words": list(style.JUDGEMENT_WORDS),
        "unattributed": list(style.UNATTRIBUTED),
        "topics": CAP_MAJOR_TOPICS,
        "news_classifications": [
            {"code": code, "label": label} for code, label in NEWS_CLASSIFICATIONS.items()
        ],
        "proposal_triad": [{"key": key, "label": label} for key, label in style.PROPOSAL_TRIAD],
        "cosa_cambia_by_scope": {
            key: {"label": label, "hint": hint} for key, (label, hint) in style.COSA_CAMBIA_BY_SCOPE.items()
        },
        "news_week": news_week().as_dict(),
        "daily_news_trial": service.daily_news_trial(member=member),
    }


@router.get("/coda")
def queue(member: Member, service: Service) -> Any:
    return _run(service.queue, member=member)


@router.post("/coda/{kind}/{item_id}/approva")
def approve(
    kind: Annotated[str, Path(max_length=20)],
    item_id: Annotated[int, Path(gt=0)],
    member: Member,
    service: Service,
    payload: Annotated[dict, Body()] = {},
) -> Any:
    return _run(
        service.approve,
        kind,
        item_id,
        member=member,
        note=payload.get("note"),
        extra={"classification": payload.get("classification")},
    )


@router.post("/coda/{kind}/{item_id}/rifiuta")
def reject(
    kind: Annotated[str, Path(max_length=20)],
    item_id: Annotated[int, Path(gt=0)],
    member: Member,
    service: Service,
    payload: Annotated[dict, Body()] = {},
) -> Any:
    return _run(service.reject, kind, item_id, member=member, note=payload.get("note") or "")


@router.get("/politici")
def politicians(
    member: Member,
    service: Service,
    q: Annotated[str, Query(max_length=100)] = "",
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
) -> Any:
    del member
    return _run(service.search_politicians, q, limit=limit)


@router.post("/politici")
def propose_politician(member: Member, service: Service, payload: Annotated[dict, Body()]) -> Any:
    return _create(service, member, payload, service.propose_politician, "change", lambda r: r["id"])


@router.get("/politici/{politician_id}")
def scheda(politician_id: Annotated[int, Path(gt=0)], member: Member, service: Service) -> Any:
    return _run(service.scheda, politician_id, member=member)


@router.post("/politici/{politician_id}/blocchi/{kind}")
def save_block(
    politician_id: Annotated[int, Path(gt=0)],
    kind: Annotated[str, Path(max_length=20)],
    member: Member,
    service: Service,
    payload: Annotated[dict, Body()],
) -> Any:
    return _create(service, member, payload, service.save_profile_block, kind, lambda r: r["id"], politician_id, kind)


# Politica attuale: corrections to everything the Politica page shows.
@router.get("/politica")
def politics_console(member: Member, service: Service) -> Any:
    return _run(service.politics_console, member=member)


@router.post("/politica/{key}")
def save_politics_edit(
    key: Annotated[str, Path(pattern=r"^[a-z0-9:_-]{3,120}$")],
    member: Member,
    service: Service,
    payload: Annotated[dict, Body()],
) -> Any:
    return _create(service, member, payload, service.save_politics_edit, "politica", lambda r: r["id"], key)


# Territory schede: Regione, Provincia, Comune. Same flow as a politician's scheda.
TerritoryKindPath = Annotated[str, Path(pattern=r"^(region|province|municipality|municipio)$")]
TerritoryKeyPath = Annotated[str, Path(pattern=r"^[A-Za-z0-9-]{1,16}$")]


@router.get("/territori")
def list_territories(member: Member, service: Service, q: Annotated[str, Query(max_length=80)] = "") -> Any:
    return _run(service.territories.search, q)


@router.get("/territori/{kind}/{key}")
def territory_scheda(kind: TerritoryKindPath, key: TerritoryKeyPath, member: Member, service: Service) -> Any:
    return _run(service.territory_scheda, kind, key, member=member)


@router.get("/territori/{kind}/{key}/immagini")
def territory_images(kind: TerritoryKindPath, key: TerritoryKeyPath, member: Member, service: Service) -> Any:
    del member
    return _run(service.territory_images, kind, key)


@router.post("/territori/{kind}/{key}/blocchi/{block}")
def save_territory_block(
    kind: TerritoryKindPath,
    key: TerritoryKeyPath,
    block: Annotated[str, Path(pattern=r"^[a-z_]{2,20}$")],
    member: Member,
    service: Service,
    payload: Annotated[dict, Body()],
) -> Any:
    return _create(service, member, payload, service.save_territory_block, "territory", lambda r: r["id"], kind, key, block)


@router.post("/contenuti/{kind}/{content_id}/ritira")
def withdraw(
    kind: Annotated[str, Path(max_length=20)],
    content_id: Annotated[int, Path(gt=0)],
    member: Member,
    service: Service,
    payload: Annotated[dict, Body()],
) -> Any:
    return _run(service.request_withdrawal, kind, content_id, reason=payload.get("reason") or "", member=member)


@router.post("/politici/{politician_id}/promesse")
def create_promise(
    politician_id: Annotated[int, Path(gt=0)],
    member: Member,
    service: Service,
    payload: Annotated[dict, Body()],
) -> Any:
    return _create(service, member, payload, service.create_promise, "promise", lambda r: r["draft_id"], politician_id)


@router.post("/promesse/{proposal_id}/stato")
def propose_status(
    proposal_id: Annotated[int, Path(gt=0)],
    member: Member,
    service: Service,
    payload: Annotated[dict, Body()],
) -> Any:
    return _run(service.propose_status, proposal_id, payload, member=member)


@router.post("/promesse/{proposal_id}/classificazione")
def reclassify(
    proposal_id: Annotated[int, Path(gt=0)],
    member: Member,
    service: Service,
    payload: Annotated[dict, Body()],
) -> Any:
    return _run(service.request_reclassification, proposal_id, payload, member=member)


@router.post("/immagini")
def upload_image(member: Member, service: Service, payload: Annotated[dict, Body()]) -> Any:
    return _run(service.upload_image, payload, member=member)


@router.get("/partiti")
def parties(member: Member, service: Service) -> Any:
    del member
    return _run(service.list_parties)


@router.post("/partiti")
def propose_party(member: Member, service: Service, payload: Annotated[dict, Body()]) -> Any:
    return _create(service, member, payload, service.propose_party, "change", lambda r: r["id"])


@router.put("/partiti/{party_id}")
def propose_party_edit(party_id: int, member: Member, service: Service, payload: Annotated[dict, Body()]) -> Any:
    return _create(service, member, payload, service.propose_party_edit, "change", lambda r: r["id"], party_id)


@router.get("/simboli")
def symbols(member: Member, service: Service) -> Any:
    del member
    return _run(service.symbols)


@router.post("/simboli")
def propose_symbol(member: Member, service: Service, payload: Annotated[dict, Body()]) -> Any:
    return _create(service, member, payload, service.propose_symbol, "change", lambda r: r["id"])


@router.get("/card")
def card_options(member: Member) -> dict:
    del member
    return card_module.options()


@router.get("/notizie")
def news_list(member: Member, service: Service) -> Any:
    return _run(service.list_news, member=member)


@router.get("/notizie/{post_id}")
def news_detail(post_id: Annotated[int, Path(gt=0)], member: Member, service: Service) -> Any:
    return _run(service.news, post_id, member=member)


@router.post("/notizie")
def news_create(member: Member, service: Service, payload: Annotated[dict, Body()]) -> Any:
    return _create(service, member, payload, service.save_news, "news", lambda r: r["id"])


@router.put("/notizie/{post_id}")
def news_update(
    post_id: Annotated[int, Path(gt=0)], member: Member, service: Service, payload: Annotated[dict, Body()]
) -> Any:
    return _create(service, member, payload, lambda body, member: service.save_news(body, member=member, post_id=post_id), "news", lambda r: r["id"])


@router.delete("/notizie/{post_id}")
def news_discard(post_id: Annotated[int, Path(gt=0)], member: Member, service: Service) -> Any:
    return _run(service.discard_news, post_id, member=member)


@router.post("/controlla/notizia")
def check_news(member: Member, payload: Annotated[dict, Body()]) -> dict:
    del member
    return {"findings": [item.as_dict() for item in style.news_findings(payload)]}


@router.post("/controlla/{kind}")
def check_block(kind: Annotated[str, Path(max_length=20)], member: Member, payload: Annotated[dict, Body()]) -> dict:
    del member
    if kind == "promise":
        findings = style.promise_findings(payload)
    elif kind == "status":
        findings = style.verdict_findings(payload)
    else:
        findings = style.profile_findings(kind, payload)
    return {"findings": [item.as_dict() for item in findings]}


@router.get("/identita", response_model=IdentityResolutionListResponse)
def list_identities(
    member: Member,
    session: Annotated[Session, Depends(get_db_session)],
    case_status: Annotated[
        IdentityResolutionStatus | None,
        Query(alias="status"),
    ] = None,
    source_key: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> IdentityResolutionListResponse:
    del member
    return identity_admin.list_identity_resolution_cases(
        session,
        case_status=case_status,
        source_key=source_key,
        offset=offset,
        limit=limit,
    )


@router.get("/identita/{case_id}", response_model=IdentityResolutionDetailResponse)
def get_identity(
    case_id: Annotated[int, Path(gt=0)],
    member: Member,
    session: Annotated[Session, Depends(get_db_session)],
    factory: Annotated[sessionmaker[Session], Depends(get_session_factory)],
) -> IdentityResolutionDetailResponse:
    del member
    return identity_admin.get_identity_resolution_case(case_id, session, factory)


@router.post("/identita/{case_id}/collega", response_model=IdentityResolutionDecisionResult)
def resolve_identity_existing(
    case_id: Annotated[int, Path(gt=0)],
    member: Member,
    factory: Annotated[sessionmaker[Session], Depends(get_session_factory)],
    payload: Annotated[ResolveExistingIdentityRequest, Body()],
) -> IdentityResolutionDecisionResult:
    return IdentityResolutionService(factory).resolve_to_existing(
        case_id,
        payload.politician_id,
        reviewer_identity=member,
        note=payload.note,
    )


@router.post("/identita/{case_id}/nuova", response_model=IdentityResolutionDecisionResult)
def resolve_identity_new(
    case_id: Annotated[int, Path(gt=0)],
    member: Member,
    factory: Annotated[sessionmaker[Session], Depends(get_session_factory)],
    payload: Annotated[IdentityResolutionNoteRequest, Body()] = IdentityResolutionNoteRequest(),
) -> IdentityResolutionDecisionResult:
    return IdentityResolutionService(factory).resolve_as_new(
        case_id,
        reviewer_identity=member,
        note=payload.note,
    )


@router.post("/identita/{case_id}/ignora", response_model=IdentityResolutionDecisionResult)
def ignore_identity(
    case_id: Annotated[int, Path(gt=0)],
    member: Member,
    factory: Annotated[sessionmaker[Session], Depends(get_session_factory)],
    payload: Annotated[IdentityResolutionNoteRequest, Body()] = IdentityResolutionNoteRequest(),
) -> IdentityResolutionDecisionResult:
    return IdentityResolutionService(factory).ignore(
        case_id,
        reviewer_identity=member,
        note=payload.note,
    )


@router.get("/archivio/timelines")
def archive_timelines(member: Member, service: Service) -> Any:
    del member
    return _run(service.archive_catalog)


@router.get("/archivio/timelines/{slug}")
def archive_timeline(slug: Annotated[str, Path(pattern=r"^[a-z0-9-]{2,80}$")], member: Member, service: Service) -> Any:
    del member
    return _run(service.archive_detail, slug)


@router.post("/archivio/timelines/{slug}/eventi/{event_index}/verifica")
def archive_verify(
    slug: Annotated[str, Path(pattern=r"^[a-z0-9-]{2,80}$")],
    event_index: Annotated[int, Path(ge=0, le=400)],
    member: Member,
    service: Service,
    payload: Annotated[dict, Body()],
) -> Any:
    return _run(
        service.propose_archive_verification,
        slug,
        event_index,
        official_url=payload.get("official_url") or "",
        official_name=payload.get("official_name") or "",
        member=member,
    )


@router.get("/lavori")
def jobs(
    member: Member,
    service: Service,
    settings: Annotated[Settings, Depends(get_api_settings)],
) -> Any:
    del member
    return service.jobs_status(settings)


@router.get("/registro")
def log(
    member: Member,
    service: Service,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
    politico: Annotated[int | None, Query(gt=0)] = None,
    utente: Annotated[str | None, Query(max_length=200)] = None,
) -> Any:
    del member
    return _run(service.log_entries, limit=limit, offset=offset, politician_id=politico, actor=utente)
