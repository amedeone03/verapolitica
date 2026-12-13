"""Public parliamentary acts API (Milestone 2)."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy.orm import Session

from backend.app.api.deps import get_db_session
from backend.app.schemas.api_contracts import ParliamentaryActDetail, ParliamentaryActList
from backend.app.services.public_parliamentary_act_service import (
    PublicParliamentaryActService,
)


router = APIRouter(prefix="/acts", tags=["acts"])


@router.get("", response_model=ParliamentaryActList)
def list_acts(
    session: Annotated[Session, Depends(get_db_session)],
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> ParliamentaryActList:
    """List editorially approved Camera/Senato acts (never promises or drafts)."""

    return PublicParliamentaryActService(session).list(offset=offset, limit=limit)


@router.get("/{act_id}", response_model=ParliamentaryActDetail)
def get_act(
    act_id: Annotated[int, Path(gt=0)],
    session: Annotated[Session, Depends(get_db_session)],
) -> ParliamentaryActDetail:
    act = PublicParliamentaryActService(session).get(act_id)
    if act is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="act not found",
        )
    return act
