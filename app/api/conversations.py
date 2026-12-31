"""The history routes.

Rules: docs/specs/08-turns-and-records.md, "A user sees only their own history".
"""

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, Path

from app import clock
from app.api.errors import FORBIDDEN, NOT_FOUND, NOT_SIGNED_IN
from app.auth.guards import require_user
from app.errors import ApiError
from app.facts import lookups
from app.models.api import Conversation, ConversationList, ConversationSummary, User
from app.notes import turns as note_turns
from app.policy.snapshot import SnapshotStale, current_snapshot
from app.records import history, store
from app.turns import runner

router = APIRouter(prefix="/api/conversations", tags=["turns"])

ConversationId = Annotated[str, Path(pattern=r"^[0-9a-f\-]{36}$")]

_TITLE_CHARS = 80


def _report_titles(user: User) -> dict[str, str]:
    """The titles of the reports that the user may see now: a title can name a closed company."""
    try:
        snapshot = current_snapshot()
    except SnapshotStale:
        return {}  # the numbers of the reports stand for them
    return {row.document_id: row.title for row in lookups.listed_reports(snapshot, user.role)}


@router.get("", operation_id="listConversations", responses={**NOT_SIGNED_IN, **FORBIDDEN})
async def list_conversations(user: User = Depends(require_user)) -> ConversationList:
    items = []
    reports_by_id = _report_titles(user)
    conversations = [
        (turns, next((turn for turn in turns if turn.question or turn.notes_file), None))
        for turns in store.conversations_of(user.user_key)
    ]
    # The question of a turn on the notes is in a file of its own. All are read at the same time:
    # one after the other, the first list after a start waited for each file.
    files = [first.notes_file for _, first in conversations if first and first.notes_file]
    questions = dict(
        zip(files, await asyncio.gather(*map(note_turns.question, files)), strict=True)
    )
    for turns, first in conversations:
        if first and first.notes_file:
            title = questions[first.notes_file] or "A question on your notes"
        elif first:
            title = f"Search: {first.question}" if first.searched else first.question or ""
        else:  # only summaries: the report stands for them
            number = turns[0].document_id or ""
            title = f"Summary: {reports_by_id.get(number, number)}"
        reports = [turn.document_id for turn in turns if turn.question and turn.document_id]
        items.append(
            ConversationSummary(
                conversation_id=turns[0].conversation_id,
                title=title[:_TITLE_CHARS],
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
    return Conversation(
        conversation_id=conversation_id,
        turns=turns,
        ratings=store.ratings_of(turn.turn_id for turn in turns),
    )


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
