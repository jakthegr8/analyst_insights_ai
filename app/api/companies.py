"""The company type-ahead route. Stub: S4 builds the body (docs/specs/11-lookups.md)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.errors import FORBIDDEN, INVALID, NOT_SIGNED_IN
from app.auth.guards import require_user
from app.models.api import CompanyOptionList, User

router = APIRouter(prefix="/api/companies", tags=["support"])


@router.get("", operation_id="searchCompanies", responses={**NOT_SIGNED_IN, **FORBIDDEN, **INVALID})
async def search_companies(
    q: Annotated[str, Query(min_length=2, max_length=60)], user: User = Depends(require_user)
) -> CompanyOptionList:
    raise NotImplementedError("S4 builds the type-ahead route")
