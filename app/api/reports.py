"""The report routes. Stub: S4 builds the bodies (docs/specs/11-lookups.md)."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response

from app.api.errors import FORBIDDEN, INVALID, NOT_FOUND, NOT_SIGNED_IN, RESTRICTED
from app.auth.guards import require_user
from app.models.api import ReportDetail, ReportFacets, ReportList, User
from app.models.base import ResearchArea

router = APIRouter(prefix="/api/reports", tags=["reports"])

DocumentId = Annotated[str, Path(pattern=r"^[A-Za-z0-9_\-]{1,64}$")]

_NOT_BUILT = "S4 builds the report routes"


@router.get("", operation_id="listReports", responses={**NOT_SIGNED_IN, **FORBIDDEN, **INVALID})
async def list_reports(
    company: Annotated[str | None, Query()] = None,
    research_area: Annotated[ResearchArea | None, Query()] = None,
    doc_kind: Annotated[str | None, Query()] = None,
    sector: Annotated[str | None, Query()] = None,
    region: Annotated[str | None, Query()] = None,
    analyst: Annotated[str | None, Query()] = None,
    published_from: Annotated[date | None, Query()] = None,
    published_to: Annotated[date | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
    user: User = Depends(require_user),
) -> ReportList:
    raise NotImplementedError(_NOT_BUILT)


# Before `/{document_id}`: the first route that matches takes the request.
@router.get("/facets", operation_id="getReportFacets", responses={**NOT_SIGNED_IN, **FORBIDDEN})
async def get_report_facets(user: User = Depends(require_user)) -> ReportFacets:
    raise NotImplementedError(_NOT_BUILT)


@router.get(
    "/{document_id}",
    operation_id="getReport",
    responses={**NOT_SIGNED_IN, **RESTRICTED, **NOT_FOUND},
)
async def get_report(document_id: DocumentId, user: User = Depends(require_user)) -> ReportDetail:
    raise NotImplementedError(_NOT_BUILT)


@router.get(
    "/{document_id}/file",
    operation_id="getReportFile",
    response_class=Response,
    responses={
        200: {
            "description": "The PDF of the live version.",
            "content": {"application/pdf": {"schema": {"type": "string", "format": "binary"}}},
        },
        **NOT_SIGNED_IN,
        **RESTRICTED,
        **NOT_FOUND,
    },
)
async def get_report_file(document_id: DocumentId, user: User = Depends(require_user)) -> Response:
    raise NotImplementedError(_NOT_BUILT)
