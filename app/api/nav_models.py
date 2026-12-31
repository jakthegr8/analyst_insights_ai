"""The routes of the NAV models. Rules: docs/specs/19-notes-and-drafts.md."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Response

from app import clock
from app.api.errors import (
    CONFLICT,
    FORBIDDEN,
    INVALID,
    NOT_FOUND,
    NOT_SIGNED_IN,
    NOTES_CLOSED,
    RATE_LIMITED,
    UNAVAILABLE,
)
from app.api.notes import company_of
from app.auth.guards import require_user
from app.errors import ApiError
from app.models.api import User
from app.models.notes import (
    InputChange,
    ModelChange,
    ModelDetail,
    ModelInput,
    ModelList,
    ModelRequest,
    ModelSummary,
    NavModel,
)
from app.notes import cost, excel, nav, proposals, store
from app.policy.snapshot import current_snapshot
from app.settings import settings
from app.turns import limits
from contracts.ports import Unavailable

router = APIRouter(prefix="/api/models", tags=["notes"])

ModelId = Annotated[str, Path(pattern=r"^M[0-9a-f]{32}$")]
_ONE = {**NOT_SIGNED_IN, **NOTES_CLOSED, **NOT_FOUND}


def _detail(model: NavModel) -> ModelDetail:
    return ModelDetail(model=model, waiting=nav.waiting(model), result=nav.result(model))


def _summary(model: NavModel) -> ModelSummary:
    restricted = current_snapshot().is_restricted(model.company.company_key)
    result = None if restricted else nav.result(model)
    return ModelSummary(
        model_id=model.model_id,
        name=model.name,
        company=model.company,
        currency=model.currency,
        changed_at=model.changed_at,
        waiting=len(nav.waiting(model)),
        nav_per_share=result.nav_per_share if result else None,
        restricted=restricted,
    )


@router.get(
    "", operation_id="listModels", responses={**NOT_SIGNED_IN, **FORBIDDEN, **NOT_FOUND}
)
async def list_models(user: User = Depends(require_user)) -> ModelList:
    held = store.readable(user)
    models = sorted(held.models.values(), key=lambda model: model.changed_at, reverse=True)
    return ModelList(items=[_summary(model) for model in models])


@router.post("", operation_id="createModel", status_code=201, responses={**_ONE, **INVALID})
async def create_model(body: ModelRequest, user: User = Depends(require_user)) -> ModelDetail:
    held = store.writable(user)
    company = company_of(body.company_key)
    name, metal = " ".join(body.name.split()), " ".join(body.metal.split())
    if company is None or not name or not metal:
        raise ApiError(422, "invalid_request")
    store.check_open(company.company_key)
    now = clock.to_text(clock.now())
    model = NavModel(
        model_id=store.new_id("M"),
        version=1,
        name=name,
        company=company,
        currency=body.currency,
        metal=metal,
        unit=body.unit,
        first_year=body.first_year,
        years=body.years,
        inputs=nav.blank_inputs(),
        refused=[],
        created_at=now,
        changed_at=now,
    )
    await store.save_model(held, model)
    return _detail(model)


@router.get("/{model_id}", operation_id="getModel", responses=_ONE)
async def get_model(model_id: ModelId, user: User = Depends(require_user)) -> ModelDetail:
    model = store.model_of(store.readable(user), model_id)
    store.check_open(model.company.company_key)
    return _detail(model)


def _changed(one: ModelInput, change: InputChange, years: int) -> ModelInput:
    if (change.values is None) == (change.proposal is None):
        raise ApiError(422, "invalid_request")
    if change.proposal is not None:
        if change.proposal >= len(one.proposals):
            raise ApiError(422, "invalid_request")
        chosen = one.proposals[change.proposal]
        # Nothing waits any more: an input with proposals asks the owner to choose.
        return one.model_copy(
            update={
                "values": chosen.values,
                "state": "approved",
                "source": chosen.source,
                "proposals": [],
            }
        )
    values = change.values or []
    if not nav.is_valid(one.name, values, years):
        raise ApiError(422, "invalid_request")
    state = "blank" if all(value is None for value in values) else "typed"
    return one.model_copy(
        update={"values": values, "state": state, "source": None, "proposals": []}
    )


@router.put("/{model_id}", operation_id="updateModel", responses={**_ONE, **CONFLICT, **INVALID})
async def update_model(
    model_id: ModelId, body: ModelChange, user: User = Depends(require_user)
) -> ModelDetail:
    held = store.writable(user)
    async with held.lock:
        model = store.model_of(held, model_id)
        store.check_open(model.company.company_key)
        if body.version != model.version:
            raise ApiError(409, "changed_meanwhile")
        name = model.name if body.name is None else " ".join(body.name.split())
        changes = {change.name: change for change in body.inputs}
        if not name or len(changes) != len(body.inputs):
            raise ApiError(422, "invalid_request")
        inputs = [
            _changed(one, changes[one.name], model.years) if one.name in changes else one
            for one in model.inputs
        ]
        changed = model.model_copy(
            update={
                "version": model.version + 1,
                "name": name,
                "inputs": inputs,
                "changed_at": clock.to_text(clock.now()),
            }
        )
        await store.save_model(held, changed)
    return _detail(changed)


@router.delete("/{model_id}", operation_id="deleteModel", status_code=204, responses=_ONE)
async def delete_model(model_id: ModelId, user: User = Depends(require_user)) -> None:
    """The model of a restricted company can be deleted as well."""
    held = store.writable(user)
    async with held.lock:
        store.model_of(held, model_id)
        await store.remove(held, "models", model_id)


@router.post(
    "/{model_id}/proposals",
    operation_id="proposeInputs",
    responses={**_ONE, **RATE_LIMITED, **UNAVAILABLE},
)
async def propose_inputs(model_id: ModelId, user: User = Depends(require_user)) -> ModelDetail:
    held = store.writable(user)
    model = store.model_of(held, model_id)
    store.check_open(model.company.company_key)
    if limits.spent_today() >= settings.cost_cap_usd_per_day:
        raise store.day_limit()
    store.take_run(held.owner, "proposals", settings.notes_proposals_per_day)
    try:
        changed, usage = await proposals.update(held, model_id)
    except Unavailable:
        raise ApiError(503, "service_problem") from None
    cost.add(usage)
    if changed is None:
        raise ApiError(404, "not_found")
    return _detail(changed)


@router.get(
    "/{model_id}/workbook",
    operation_id="getModelWorkbook",
    response_class=Response,
    responses={
        200: {
            "description": "The file.",
            "content": {excel.MEDIA_TYPE: {"schema": {"type": "string", "format": "binary"}}},
        },
        **_ONE,
        **CONFLICT,
    },
)
async def get_model_workbook(model_id: ModelId, user: User = Depends(require_user)) -> Response:
    model = store.model_of(store.readable(user), model_id)
    store.check_open(model.company.company_key)
    result = nav.result(model)
    if result is None:
        raise ApiError(409, "inputs_wait", inputs=nav.waiting(model))
    return Response(
        excel.workbook(model, result),
        media_type=excel.MEDIA_TYPE,
        headers={"Content-Disposition": 'attachment; filename="nav-model.xlsx"'},
    )
