"""The coverage route. Stub: S4 builds the body (docs/specs/11-lookups.md)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.errors import FORBIDDEN, INVALID, NOT_SIGNED_IN
from app.auth.guards import require_user
from app.models.api import CoverageList, User

router = APIRouter(prefix="/api/coverage", tags=["coverage"])


@router.get("", operation_id="getCoverage", responses={**NOT_SIGNED_IN, **FORBIDDEN, **INVALID})
async def get_coverage(
    sector: Annotated[str | None, Query()] = None,
    rating: Annotated[str | None, Query()] = None,
    analyst: Annotated[str | None, Query()] = None,
    mine: Annotated[bool, Query()] = False,
    user: User = Depends(require_user),
) -> CoverageList:
    raise NotImplementedError("S4 builds the coverage route")
