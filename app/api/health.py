"""The liveness check."""

from fastapi import APIRouter

from app.models.api import Health
from app.policy.snapshot import SnapshotStale, current_snapshot

router = APIRouter(tags=["support"])


@router.get("/healthz", operation_id="getHealth")
async def get_health() -> Health:
    try:
        current_snapshot()
    except SnapshotStale:
        return Health(status="degraded")
    return Health(status="ok")
