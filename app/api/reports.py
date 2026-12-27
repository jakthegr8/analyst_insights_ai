"""The report routes. Rules: docs/specs/11-lookups.md."""

import hashlib
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Path, Query, Response

from app.api.errors import FORBIDDEN, INVALID, NOT_FOUND, NOT_SIGNED_IN, RESTRICTED
from app.auth.guards import require_user
from app.errors import ApiError
from app.facts import lookups
from app.models.api import ReportDetail, ReportFacets, ReportList, User
from app.models.base import ResearchArea
from app.policy.snapshot import current_snapshot
from app.ports import ports
from contracts.ports import FileMissing

router = APIRouter(prefix="/api/reports", tags=["reports"])

DocumentId = Annotated[str, Path(pattern=r"^[A-Za-z0-9_\-]{1,64}$")]
_FILE_TAG = {
    "ETag": {"description": "The SHA-256 of the file, in quotes.", "schema": {"type": "string"}}
}


@contextmanager
def _as_replies() -> Iterator[None]:
    try:
        yield
    except lookups.ReportNotFound as error:
        raise ApiError(404, "not_found") from error
    except lookups.ReportRestricted as error:
        raise ApiError(403, "restricted") from error


@router.get("", operation_id="listReports", responses={**NOT_SIGNED_IN, **FORBIDDEN, **INVALID})
async def list_reports(
    company: Annotated[str | None, Query()] = None,
    research_area: Annotated[ResearchArea | None, Query()] = None,
    doc_kind: Annotated[str | None, Query()] = None,
    report_reason: Annotated[str | None, Query()] = None,
    sector: Annotated[str | None, Query()] = None,
    industry: Annotated[str | None, Query()] = None,
    subject: Annotated[str | None, Query()] = None,
    frequency: Annotated[str | None, Query()] = None,
    series: Annotated[str | None, Query()] = None,
    region: Annotated[str | None, Query()] = None,
    analyst: Annotated[str | None, Query()] = None,
    name: Annotated[str | None, Query(max_length=100)] = None,
    published_from: Annotated[date | None, Query()] = None,
    published_to: Annotated[date | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
    user: User = Depends(require_user),
) -> ReportList:
    return await lookups.report_list(
        current_snapshot(),
        user.role,
        company=company,
        research_area=research_area,
        doc_kind=doc_kind,
        report_reason=report_reason,
        sector=sector,
        industry=industry,
        subject=subject,
        frequency=frequency,
        series=series,
        region=region,
        analyst=analyst,
        name=name,
        published_from=published_from,
        published_to=published_to,
        page=page,
        page_size=page_size,
    )


# Before `/{document_id}`: the first route that matches takes the request.
@router.get("/facets", operation_id="getReportFacets", responses={**NOT_SIGNED_IN, **FORBIDDEN})
async def get_report_facets(user: User = Depends(require_user)) -> ReportFacets:
    return await lookups.report_facets(current_snapshot(), user.role)


@router.get(
    "/{document_id}",
    operation_id="getReport",
    responses={**NOT_SIGNED_IN, **RESTRICTED, **NOT_FOUND},
)
async def get_report(document_id: DocumentId, user: User = Depends(require_user)) -> ReportDetail:
    with _as_replies():
        return await lookups.report_detail(current_snapshot(), user.role, document_id)


@router.get(
    "/{document_id}/file",
    operation_id="getReportFile",
    response_class=Response,
    responses={
        200: {
            "description": "The PDF of the live version.",
            "headers": _FILE_TAG,
            "content": {"application/pdf": {"schema": {"type": "string", "format": "binary"}}},
        },
        304: {
            "description": "The file is the one that `If-None-Match` names. No body.",
            "headers": _FILE_TAG,
        },
        **NOT_SIGNED_IN,
        **RESTRICTED,
        **NOT_FOUND,
    },
)
async def get_report_file(
    document_id: DocumentId,
    if_none_match: Annotated[str | None, Header(alias="If-None-Match")] = None,
    user: User = Depends(require_user),
) -> Response:
    with _as_replies():
        report = lookups.readable_report(current_snapshot(), user.role, document_id)
    tag = f'"{report.file_hash}"'
    # A page that names this tag holds the file that was loaded: the store is not read for it.
    if any(name.strip().removeprefix("W/") == tag for name in (if_none_match or "").split(",")):
        return Response(status_code=304, headers={"ETag": tag, "Cache-Control": "no-store"})
    try:
        content = await ports().files.get("raw", f"reports/{report.document_id}.pdf")
    except FileMissing as error:
        raise ApiError(404, "not_found") from error
    # The screens above are those of the file that was loaded, so no other file is sent.
    # shortcut: a replaced file cannot be opened until it is loaded. Run the loader directly
    # after a file is replaced.
    if hashlib.sha256(content).hexdigest() != report.file_hash:
        raise ApiError(404, "not_found")
    return Response(
        content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": "inline",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
            "ETag": tag,
        },
    )
