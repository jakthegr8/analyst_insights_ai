"""The routes of the quarterly results. Rules: docs/specs/17-results.md."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.errors import FORBIDDEN, INVALID, NOT_FOUND, NOT_SIGNED_IN, RESTRICTED
from app.api.reports import DocumentId, as_replies
from app.auth.guards import require_user
from app.facts import results
from app.models.api import ResultsDetail, ResultsSeason, User
from app.policy.snapshot import current_snapshot

router = APIRouter(prefix="/api/results", tags=["results"])


@router.get("", operation_id="listResults", responses={**NOT_SIGNED_IN, **FORBIDDEN, **INVALID})
async def list_results(
    quarter: Annotated[str | None, Query(pattern=r"^[0-9]{4}-Q[1-4]$")] = None,
    mine: Annotated[bool, Query()] = False,
    user: User = Depends(require_user),
) -> ResultsSeason:
    return await results.season(current_snapshot(), user.role, user, quarter=quarter, mine=mine)


@router.get(
    "/{document_id}",
    operation_id="getResults",
    responses={**NOT_SIGNED_IN, **RESTRICTED, **NOT_FOUND},
)
async def get_results(document_id: DocumentId, user: User = Depends(require_user)) -> ResultsDetail:
    with as_replies():
        return results.detail(current_snapshot(), user.role, document_id)
