"""Keeps the search service awake, so that the first question does not wait for it.

After a pause the first search takes some seconds and the next ones about 0.3 s
(docs/specs/15-azure-adapters.md). `app/main.py` starts this for the real search service only.
"""

import asyncio

from app.auth import sessions
from app.log import log_fault
from app.ports import ports
from contracts.ports import SearchQuery, Unavailable

_EVERY_S = 180
_LOOK_S = 1  # how soon after a sign-in the search starts, when nobody was signed in
_WORDS = "outlook"

_task: asyncio.Task[None] | None = None


async def _search() -> None:
    """One search as a question makes it, but for the ranker: it costs money for each search,
    and it was fast after a search without it (measured on 2026-12-28)."""
    try:
        (vector,) = await ports().models.embed([_WORDS])
        await ports().search.query(SearchQuery(text=_WORDS, vector=vector, use_ranker=False))
    except Unavailable:
        pass  # a question meets the same fault, and tells the user
    except Exception as fault:  # the next round must still come
        log_fault(fault)


async def _watch() -> None:
    while True:
        await _search()
        await asyncio.sleep(_EVERY_S)
        while not sessions.any_open():
            await asyncio.sleep(_LOOK_S)


def startup() -> None:
    """Called by `app/main.py` at start. The start does not wait for the first search."""
    global _task
    _task = asyncio.create_task(_watch())


async def shutdown() -> None:
    global _task
    if _task:
        _task.cancel()
        await asyncio.gather(_task, return_exceptions=True)
    _task = None
