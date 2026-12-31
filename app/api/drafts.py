"""The routes of the report drafts. Rules: docs/specs/19-notes-and-drafts.md."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Response

from app.api.errors import (
    CONFLICT,
    FORBIDDEN,
    INVALID,
    NOT_FOUND,
    NOT_SIGNED_IN,
    NOTES_CLOSED,
    RATE_LIMITED,
)
from app.auth.guards import require_user
from app.errors import ApiError
from app.models.api import User
from app.models.notes import Draft, DraftDetail, DraftList, DraftRequest, DraftSummary
from app.notes import drafts, nav, store, word
from app.notes.store import Shelf
from app.policy.snapshot import current_snapshot
from app.settings import settings
from app.turns import limits

router = APIRouter(prefix="/api/drafts", tags=["notes"])

DraftId = Annotated[str, Path(pattern=r"^D[0-9a-f]{32}$")]
_ONE = {**NOT_SIGNED_IN, **NOTES_CLOSED, **NOT_FOUND}


def _model_changed(held: Shelf, draft: Draft) -> bool:
    """Whether the model gives another result now. A new name is no change, a deleted one is."""
    model = held.models.get(draft.model.model_id)
    return model is None or nav.result(model) != draft.result


def _summary(held: Shelf, draft: Draft) -> DraftSummary:
    company = draft.model.company
    return DraftSummary(
        draft_id=draft.draft_id,
        model_id=draft.model.model_id,
        model_name=draft.model.name,
        company=company,
        created_at=draft.created_at,
        status=draft.status,
        model_changed=_model_changed(held, draft),
        restricted=current_snapshot().is_restricted(company.company_key),
    )


@router.get("", operation_id="listDrafts", responses={**NOT_SIGNED_IN, **FORBIDDEN, **NOT_FOUND})
async def list_drafts(user: User = Depends(require_user)) -> DraftList:
    held = store.readable(user)
    newest = sorted(held.drafts.values(), key=lambda draft: draft.created_at, reverse=True)
    return DraftList(items=[_summary(held, draft) for draft in newest])


@router.post(
    "",
    operation_id="createDraft",
    status_code=202,
    responses={**_ONE, **CONFLICT, **INVALID, **RATE_LIMITED},
)
async def create_draft(body: DraftRequest, user: User = Depends(require_user)) -> DraftSummary:
    held = store.writable(user)
    model = store.model_of(held, body.model_id)
    store.check_open(model.company.company_key)
    result = nav.result(model)
    if result is None:
        raise ApiError(409, "inputs_wait", inputs=nav.waiting(model))
    if limits.spent_today() >= settings.cost_cap_usd_per_day:
        raise store.day_limit()
    store.take_run(held.owner, "drafts", settings.notes_drafts_per_day)
    return _summary(held, await drafts.start(held, user, model, result))


@router.get("/{draft_id}", operation_id="getDraft", responses=_ONE)
async def get_draft(draft_id: DraftId, user: User = Depends(require_user)) -> DraftDetail:
    held = store.readable(user)
    draft = store.draft_of(held, draft_id)
    store.check_open(draft.model.company.company_key)
    return DraftDetail(draft=draft, model_changed=_model_changed(held, draft))


@router.delete("/{draft_id}", operation_id="deleteDraft", status_code=204, responses=_ONE)
async def delete_draft(draft_id: DraftId, user: User = Depends(require_user)) -> None:
    held = store.writable(user)
    async with held.lock:
        store.draft_of(held, draft_id)
        await store.remove(held, "drafts", draft_id)


@router.get(
    "/{draft_id}/file",
    operation_id="getDraftFile",
    response_class=Response,
    responses={
        200: {
            "description": "The file.",
            "content": {word.MEDIA_TYPE: {"schema": {"type": "string", "format": "binary"}}},
        },
        **_ONE,
    },
)
async def get_draft_file(draft_id: DraftId, user: User = Depends(require_user)) -> Response:
    draft = store.draft_of(store.readable(user), draft_id)
    store.check_open(draft.model.company.company_key)
    if draft.status != "ready":
        raise ApiError(404, "not_found")
    return Response(
        word.document(draft),
        media_type=word.MEDIA_TYPE,
        headers={"Content-Disposition": 'attachment; filename="draft.docx"'},
    )
