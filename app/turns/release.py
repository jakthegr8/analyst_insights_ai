"""The release of a block (decision D-07).

`release_block` is the only way a block leaves the application: the block is
added to the turn first, and its event goes to the stream second. Rules:
docs/specs/08-turns-and-records.md.
"""

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any

from app.models.answer import Block, Turn

# Sends one event of the stream of a turn: the event name and its data, as the
# schema `StreamEvent` of the API description gives them.
Emit = Callable[[str, Mapping[str, Any]], Awaitable[None]]


@dataclass
class LiveTurn:
    """A running turn: what is shown so far, and the way to its event stream."""

    shown: Turn
    emit: Emit


async def release_block(turn: LiveTurn, block: Block) -> None:
    """Add a checked block to the turn, then send its `block` event."""
    turn.shown.blocks.append(block)
    await turn.emit("block", block.as_json())
