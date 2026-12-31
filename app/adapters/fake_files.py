"""The in-memory file store, for tests.

Rules: docs/specs/02-interfaces-and-fakes.md.
"""

import hashlib
from typing import Literal

from app import clock
from app.adapters._paths import check_erasable, check_path, check_prefix
from contracts.ports import Area, FileChanged, FileExists, FileInfo, FileMissing


class MemoryFileStore:
    def __init__(self) -> None:
        self._files: dict[tuple[Area, str], tuple[bytes, FileInfo]] = {}

    async def get(self, area: Area, path: str) -> bytes:
        check_path(path)
        if (area, path) not in self._files:
            raise FileMissing(f"{area}/{path}")
        return self._files[area, path][0]

    async def put(
        self,
        area: Area,
        path: str,
        data: bytes,
        *,
        overwrite: bool = False,
        if_match: str | None = None,
    ) -> FileInfo:
        # The check and the write are one step: nothing is awaited between them.
        check_path(path)
        if not overwrite and (area, path) in self._files:
            raise FileExists(f"{area}/{path}")
        if if_match is not None:
            stored = self._files.get((area, path))
            if stored is None or stored[1].etag != if_match:
                raise FileChanged(f"{area}/{path}")
        info = FileInfo(
            area=area,
            path=path,
            size=len(data),
            etag=hashlib.sha256(data).hexdigest(),
            modified_at=clock.to_text(clock.now()),
        )
        self._files[area, path] = (bytes(data), info)
        return info

    async def stat(self, area: Area, path: str) -> FileInfo | None:
        check_path(path)
        stored = self._files.get((area, path))
        return stored[1] if stored else None

    async def list(self, area: Area, prefix: str = "") -> list[FileInfo]:
        check_prefix(prefix)
        found = [
            info
            for (in_area, path), (_, info) in self._files.items()
            if in_area == area and path.startswith(prefix)
        ]
        return sorted(found, key=lambda info: info.path)

    async def delete(self, area: Literal["notes"], path: str) -> None:
        check_erasable(area)
        check_path(path)
        self._files.pop((area, path), None)
