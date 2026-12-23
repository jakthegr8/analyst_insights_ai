"""The local folder file store, for a running application. Stub: S1 builds it.

One folder per area under `root`. Rules: docs/specs/02-interfaces-and-fakes.md.
"""

from pathlib import Path

from contracts.ports import Area, FileInfo

_NOT_BUILT = "S1 builds the local folder file store"


class LocalFolderFileStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    async def get(self, area: Area, path: str) -> bytes:
        raise NotImplementedError(_NOT_BUILT)

    async def put(self, area: Area, path: str, data: bytes, *, overwrite: bool = False) -> FileInfo:
        raise NotImplementedError(_NOT_BUILT)

    async def stat(self, area: Area, path: str) -> FileInfo | None:
        raise NotImplementedError(_NOT_BUILT)

    async def list(self, area: Area, prefix: str = "") -> list[FileInfo]:
        raise NotImplementedError(_NOT_BUILT)
