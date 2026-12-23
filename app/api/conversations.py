"""The history routes.

Rules: docs/specs/08-turns-and-records.md, "A user sees only their own history".
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Path

from app import clock
from app.api.errors import FORBIDDEN, NOT_FOUND, NOT_SIGNED_IN, ApiError
from app.auth.guards import require_user
from app.models.api import Conversation, ConversationList, ConversationSummary, User
from app.records import history, store

router = APIRouter(prefix="/api/conversations", tags=["turns"])

_TITLE_CHARS = 80


@router.get("", operation_id="listConversations", responses={**NOT_SIGNED_IN, **FORBIDDEN})
async def list_conversations(user: User = Depends(require_user)) -> ConversationList:
    items = []
    for turns in store.conversations_of(user.user_key):
        # A conversation of summaries has no question: the report number stands for it.
        question = next((turn.question for turn in turns if turn.question), None)
        items.append(
            ConversationSummary(
                conversation_id=turns[0].conversation_id,
                title=(question or turns[0].document_id or "")[:_TITLE_CHARS],
                started_at=clock.to_text(turns[0].created_at),
                turn_count=len(turns),
            )
        )
    return ConversationList(items=items)


@router.get(
    "/{conversation_id}",
    operation_id="getConversation",
    responses={**NOT_SIGNED_IN, **FORBIDDEN, **NOT_FOUND},
)
async def get_conversation(
    conversation_id: Annotated[str, Path(pattern=r"^[0-9a-f\-]{36}$")],
    user: User = Depends(require_user),
) -> Conversation:
    turns = store.conversation(conversation_id)
    if not turns or turns[0].user_key != user.user_key:
        raise ApiError(404, "not_found")
    return Conversation(conversation_id=conversation_id, turns=await history.read_turns(turns))
