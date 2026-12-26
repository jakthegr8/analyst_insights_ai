"""The brief route. Rules: docs/specs/11-lookups.md."""

from fastapi import APIRouter, Depends

from app.api.errors import FORBIDDEN, NOT_SIGNED_IN
from app.auth.guards import require_user
from app.facts import brief
from app.models.api import Brief, User
from app.policy.snapshot import current_snapshot

router = APIRouter(prefix="/api/brief", tags=["coverage"])


@router.get("", operation_id="getBrief", responses={**NOT_SIGNED_IN, **FORBIDDEN})
async def get_brief(user: User = Depends(require_user)) -> Brief:
    return await brief.brief(current_snapshot(), user)
