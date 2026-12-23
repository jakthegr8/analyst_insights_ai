"""The in-memory file store, for tests. Stub: S1 builds it.

Rules: docs/specs/02-interfaces-and-fakes.md.
"""

from contracts.ports import Area, FileInfo

_NOT_BUILT = "S1 builds the in-memory file store"


class MemoryFileStore:
    def __init__(self) -> None:
        pass

    async def get(self, area: Area, path: str) -> bytes:
        raise NotImplementedError(_NOT_BUILT)

    async def put(self, area: Area, path: str, data: bytes, *, overwrite: bool = False) -> FileInfo:
        raise NotImplementedError(_NOT_BUILT)

    async def stat(self, area: Area, path: str) -> FileInfo | None:
        raise NotImplementedError(_NOT_BUILT)

    async def list(self, area: Area, prefix: str = "") -> list[FileInfo]:
        raise NotImplementedError(_NOT_BUILT)
