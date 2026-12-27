"""The history routes.

Rules: docs/specs/08-turns-and-records.md, "A user sees only their own history".
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Path

from app import clock
from app.api.errors import FORBIDDEN, NOT_FOUND, NOT_SIGNED_IN
from app.auth.guards import require_user
from app.errors import ApiError
from app.models.api import Conversation, ConversationList, ConversationSummary, User
from app.records import history, store
from app.turns import runner

router = APIRouter(prefix="/api/conversations", tags=["turns"])

ConversationId = Annotated[str, Path(pattern=r"^[0-9a-f\-]{36}$")]

_TITLE_CHARS = 80


@router.get("", operation_id="listConversations", responses={**NOT_SIGNED_IN, **FORBIDDEN})
async def list_conversations(user: User = Depends(require_user)) -> ConversationList:
    items = []
    for turns in store.conversations_of(user.user_key):
        # A conversation of summaries has no question: the report number stands for it.
        question = next((turn.question for turn in turns if turn.question), None)
        reports = [turn.document_id for turn in turns if turn.question and turn.document_id]
        items.append(
            ConversationSummary(
                conversation_id=turns[0].conversation_id,
                title=(question or turns[0].document_id or "")[:_TITLE_CHARS],
                started_at=clock.to_text(turns[0].created_at),
                turn_count=len(turns),
                document_id=reports[-1] if reports else None,
            )
        )
    return ConversationList(items=items)


@router.get(
    "/{conversation_id}",
    operation_id="getConversation",
    responses={**NOT_SIGNED_IN, **FORBIDDEN, **NOT_FOUND},
)
async def get_conversation(
    conversation_id: ConversationId,
    user: User = Depends(require_user),
) -> Conversation:
    recorded = store.conversation(conversation_id)
    held = runner.without_record(conversation_id)
    if not runner.owns_conversation(user.user_key, conversation_id):
        raise ApiError(404, "not_found")
    # Taken before the wait for the files: a turn that ends in that time is given as it was.
    unrecorded = [runner.shown_now(turn) for turn in held]
    for turn in unrecorded:
        if turn.status == "running":  # its stream gives the content, and screens it at the end
            turn.blocks, turn.sources, turn.facts, turn.suggestions = [], [], [], []
            turn.source_line = turn.checks = None
    turns = await history.read_turns(recorded) + unrecorded
    turns.sort(key=lambda turn: clock.from_text(turn.created_at))
    return Conversation(conversation_id=conversation_id, turns=turns)


@router.delete(
    "/{conversation_id}",
    operation_id="deleteConversation",
    status_code=204,
    responses={**NOT_SIGNED_IN, **FORBIDDEN, **NOT_FOUND},
)
async def delete_conversation(
    conversation_id: ConversationId, user: User = Depends(require_user)
) -> None:
    """The user does not see the conversation any more. Its records are kept."""
    if not runner.owns_conversation(user.user_key, conversation_id):
        raise ApiError(404, "not_found")
    await store.hide_conversation(conversation_id, user.user_key)
