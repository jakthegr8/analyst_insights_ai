"""The development sign-in route.

The handler itself replies 404 unless every condition of
docs/specs/03-accounts-and-sessions.md holds. No setting turns the route on.
"""

import ipaddress
import os
import re
from typing import Annotated

from fastapi import APIRouter, Query, Request
from fastapi.responses import RedirectResponse

from app.api.errors import NOT_FOUND
from app.auth import accounts
from app.auth.guards import start_session
from app.errors import ApiError
from app.models.input import Account

router = APIRouter(tags=["support"])

# A hosting platform sets one of these. The Azure phase confirms the list.
HOSTING_VARIABLES = (
    "WEBSITE_SITE_NAME",
    "WEBSITE_INSTANCE_ID",
    "CONTAINER_APP_NAME",
    "KUBERNETES_SERVICE_HOST",
)
PROXY_HEADERS = ("forwarded", "via", "x-real-ip")  # and each that starts with `x-forwarded-`
# `creator_id` of the accounts of `fixtures/store/`. The account tool writes another value.
# A proxy that adds no header cannot be seen here, so no real account may sign in this way.
SAMPLE_CREATOR = "fixture"
_LOCAL_HOST = re.compile(r"(localhost|127\.0\.0\.1|\[::1\])(:[0-9]+)?", re.IGNORECASE)


def _is_loopback(address: str) -> bool:
    try:
        return ipaddress.ip_address(address).is_loopback
    except ValueError:
        return False


async def sample_account(request: Request, name: str) -> Account | None:
    """The sample account that may be used with no password: only on this machine, or None."""
    on_this_machine = (
        request.client is not None
        and _is_loopback(request.client.host)
        and _LOCAL_HOST.fullmatch(request.headers.get("host", "")) is not None
        and not any(
            name in PROXY_HEADERS or name.startswith("x-forwarded-") for name in request.headers
        )
        and not any(name in os.environ for name in HOSTING_VARIABLES)
    )
    if not on_this_machine:
        return None
    account = await accounts.by_name(name)
    if (
        account is None
        or account.creator_id != SAMPLE_CREATOR
        or account.status != "active"
        or accounts.is_locked(account)
    ):
        return None
    return account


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
    # The framework has decoded `next` once.
    if not next.startswith("/") or next.startswith(("//", "/\\")):
        raise ApiError(404, "not_found")
    account = await sample_account(request, as_)
    if account is None:
        raise ApiError(404, "not_found")
    reply = RedirectResponse(next, status_code=303)
    await start_session(reply, account, must_change_password=False)
    return reply
