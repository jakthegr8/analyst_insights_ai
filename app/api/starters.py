"""The starters route (docs/specs/07-suggestions.md)."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query

from app.api.errors import FORBIDDEN, INVALID, NOT_SIGNED_IN
from app.auth.guards import require_user
from app.errors import ApiError
from app.models.api import StarterList, User
from app.suggestions import engine

router = APIRouter(prefix="/api/starters", tags=["support"])


@router.get("", operation_id="listStarters", responses={**NOT_SIGNED_IN, **FORBIDDEN, **INVALID})
async def list_starters(
    screen: Annotated[Literal["ask", "report", "coverage"], Query()],
    document_id: Annotated[str | None, Query(pattern=r"^[A-Za-z0-9_\-]{1,64}$")] = None,
    user: User = Depends(require_user),
) -> StarterList:
    if screen == "report" and document_id is None:
        raise ApiError(422, "invalid_request")
    return StarterList(items=await engine.starters(user, screen, document_id))
