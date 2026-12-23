"""The fake models: canned replies first, then one rule per call. Stub: S1 builds it.

Canned replies and pattern files are in `models_dir`. Rules:
docs/specs/02-interfaces-and-fakes.md.
"""

from collections.abc import AsyncIterator, Collection, Mapping, Sequence
from pathlib import Path
from typing import Any

from contracts.ports import PersonalDataResult, Role, ShieldResult, StreamItem, StructuredReply

_NOT_BUILT = "S1 builds the fake models"


class FakeModels:
    def __init__(self, models_dir: Path, *, unavailable: Collection[str] = ()) -> None:
        self.models_dir = models_dir
        self.unavailable = frozenset(unavailable)

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        raise NotImplementedError(_NOT_BUILT)

    async def count_tokens(self, text: str) -> int:
        raise NotImplementedError(_NOT_BUILT)

    async def structured(
        self,
        role: Role,
        system: str,
        user: str,
        schema: Mapping[str, Any],
        *,
        images: Sequence[bytes] = (),
    ) -> StructuredReply:
        raise NotImplementedError(_NOT_BUILT)

    def stream_items(
        self, role: Role, system: str, user: str, item_schema: Mapping[str, Any]
    ) -> AsyncIterator[StreamItem]:
        raise NotImplementedError(_NOT_BUILT)

    async def support(self, claim: str, passages: Sequence[str]) -> float:
        raise NotImplementedError(_NOT_BUILT)

    async def shield(self, question: str, documents: Sequence[str] = ()) -> ShieldResult:
        raise NotImplementedError(_NOT_BUILT)

    async def personal_data(self, text: str) -> PersonalDataResult:
        raise NotImplementedError(_NOT_BUILT)
