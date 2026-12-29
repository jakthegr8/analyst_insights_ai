"""The "my names" routes. Rules: docs/specs/11-lookups.md."""

import asyncio

from fastapi import APIRouter, Depends

from app.api.errors import FORBIDDEN, INVALID, NOT_SIGNED_IN
from app.auth.guards import require_user
from app.errors import ApiError
from app.facts import lookups
from app.models.api import MyList, MyListRequest, User
from app.models.input import UserList
from app.policy.snapshot import current_snapshot
from app.ports import ports

router = APIRouter(prefix="/api/my-list", tags=["coverage"])
# One write at a time: two writes of one user are kept in the order in which the store took them.
_write_lock = asyncio.Lock()


@router.get("", operation_id="getMyList", responses={**NOT_SIGNED_IN, **FORBIDDEN})
async def get_my_list(user: User = Depends(require_user)) -> MyList:
    keys = await lookups.my_company_keys(current_snapshot(), user.role, user)
    editable = not lookups.follows_coverage(user)
    return MyList(editable=editable, companies=lookups.company_options(keys))


@router.put("", operation_id="putMyList", responses={**NOT_SIGNED_IN, **FORBIDDEN, **INVALID})
async def put_my_list(body: MyListRequest, user: User = Depends(require_user)) -> MyList:
    current_snapshot()  # nothing is read or written on a stale snapshot
    if lookups.follows_coverage(user):
        raise ApiError(403, "list_not_editable")
    keys = list(dict.fromkeys(body.company_keys))
    companies = lookups.company_options(keys)
    if len(companies) != len(keys):
        raise ApiError(422, "invalid_request")
    content = UserList(company_keys=keys).model_dump_json().encode()
    async with _write_lock:
        try:
            await ports().files.put("facts", lookups.user_list_path(user), content, overwrite=True)
        except BaseException:
            # The store may hold the new list although its reply was lost: the next use reads it.
            lookups.forget_my_company_keys(user)
            raise
        lookups.keep_my_company_keys(user, keys)
    return MyList(editable=True, companies=companies)
