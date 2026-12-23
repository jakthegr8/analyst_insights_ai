"""The "my names" routes. Stub: S4 builds the bodies (docs/specs/11-lookups.md)."""

from fastapi import APIRouter, Depends

from app.api.errors import FORBIDDEN, INVALID, NOT_SIGNED_IN
from app.auth.guards import require_user
from app.models.api import MyList, MyListRequest, User

router = APIRouter(prefix="/api/my-list", tags=["coverage"])

_NOT_BUILT = "S4 builds the my-list routes"


@router.get("", operation_id="getMyList", responses={**NOT_SIGNED_IN, **FORBIDDEN})
async def get_my_list(user: User = Depends(require_user)) -> MyList:
    raise NotImplementedError(_NOT_BUILT)


@router.put("", operation_id="putMyList", responses={**NOT_SIGNED_IN, **FORBIDDEN, **INVALID})
async def put_my_list(body: MyListRequest, user: User = Depends(require_user)) -> MyList:
    raise NotImplementedError(_NOT_BUILT)
