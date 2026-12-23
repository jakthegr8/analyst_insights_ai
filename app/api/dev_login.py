"""The development sign-in route. Stub: S2 builds the body.

The handler itself replies 404 unless every condition of
docs/specs/03-accounts-and-sessions.md holds. No setting turns the route on.
"""

from typing import Annotated

from fastapi import APIRouter, Query, Request
from fastapi.responses import RedirectResponse

from app.api.errors import NOT_FOUND

router = APIRouter(tags=["support"])


@router.get(
    "/dev/login",
    operation_id="devLogin",
    status_code=303,
    response_class=RedirectResponse,
    responses={303: {"description": "Signed in. Redirects to `next`."}, **NOT_FOUND},
)
async def dev_login(
    request: Request,
    as_: Annotated[str, Query(alias="as", min_length=1, max_length=64)],
    next: Annotated[str, Query()] = "/",
) -> RedirectResponse:
    raise NotImplementedError("S2 builds the development sign-in route")
