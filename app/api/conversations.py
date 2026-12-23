"""The history routes. Stub: S6 builds the bodies.

Rules: docs/specs/08-turns-and-records.md, "A user sees only their own history".
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Path

from app.api.errors import FORBIDDEN, NOT_FOUND, NOT_SIGNED_IN
from app.auth.guards import require_user
from app.models.api import Conversation, ConversationList, User

router = APIRouter(prefix="/api/conversations", tags=["turns"])

_NOT_BUILT = "S6 builds the conversation routes"


@router.get("", operation_id="listConversations", responses={**NOT_SIGNED_IN, **FORBIDDEN})
async def list_conversations(user: User = Depends(require_user)) -> ConversationList:
    raise NotImplementedError(_NOT_BUILT)


@router.get(
    "/{conversation_id}",
    operation_id="getConversation",
    responses={**NOT_SIGNED_IN, **FORBIDDEN, **NOT_FOUND},
)
async def get_conversation(
    conversation_id: Annotated[str, Path(pattern=r"^[0-9a-f\-]{36}$")],
    user: User = Depends(require_user),
) -> Conversation:
    raise NotImplementedError(_NOT_BUILT)
