"""The company type-ahead route. Rules: docs/specs/11-lookups.md."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.errors import FORBIDDEN, INVALID, NOT_SIGNED_IN
from app.auth.guards import require_user
from app.facts import lookups
from app.models.api import CompanyOptionList, User
from app.policy.snapshot import current_snapshot

router = APIRouter(prefix="/api/companies", tags=["support"])


@router.get("", operation_id="searchCompanies", responses={**NOT_SIGNED_IN, **FORBIDDEN, **INVALID})
async def search_companies(
    q: Annotated[str, Query(min_length=2, max_length=60)],
    with_reports: Annotated[bool, Query()] = False,
    user: User = Depends(require_user),
) -> CompanyOptionList:
    return CompanyOptionList(
        items=await lookups.company_search(
            current_snapshot(), user.role, q, with_reports=with_reports
        )
    )
