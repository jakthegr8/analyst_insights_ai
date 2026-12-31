"""The local folder file store, for a running application.

One folder per area under `root`. Rules: docs/specs/02-interfaces-and-fakes.md.

shortcut: on a disk that ignores letter case (macOS), two paths that differ only in case are
one file. Use another store when such paths are needed.
"""

import asyncio
import contextlib
import fcntl
import os
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from app import clock
from app.adapters._paths import check_erasable, check_path, check_prefix
from contracts.ports import Area, FileChanged, FileExists, FileInfo, FileMissing, Unavailable

# What the system raises for a path that names no file: nothing there, a file in the
# place of a folder, or a folder.
_NO_FILE = (FileNotFoundError, NotADirectoryError, IsADirectoryError)


async def _in_thread[T](call: Callable[[], T]) -> T:
    try:
        return await asyncio.to_thread(call)
    except OSError as fault:
        raise Unavailable(f"The local folder store failed: {type(fault).__name__}") from fault


class LocalFolderFileStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    async def get(self, area: Area, path: str) -> bytes:
        check_path(path)

        def read() -> bytes:
            try:
                return (self.root / area / path).read_bytes()
            except _NO_FILE as fault:
                raise FileMissing(f"{area}/{path}") from fault

        return await _in_thread(read)

    async def put(
        self,
        area: Area,
        path: str,
        data: bytes,
        *,
        overwrite: bool = False,
        if_match: str | None = None,
    ) -> FileInfo:
        check_path(path)
        return await _in_thread(lambda: self._write(area, path, data, overwrite, if_match))

    @contextmanager
    def _only_replacer(self) -> Iterator[None]:
        """One replacement at a time, over every process on this machine."""
        folder = os.open(self.root / ".tmp", os.O_RDONLY)
        try:
            fcntl.flock(folder, fcntl.LOCK_EX)
            yield
        finally:
            os.close(folder)  # this also ends the lock

    def _write(
        self, area: Area, path: str, data: bytes, overwrite: bool, if_match: str | None
    ) -> FileInfo:
        target = self.root / area / path
        target.parent.mkdir(parents=True, exist_ok=True)
        # Outside the areas, so that `list` never shows a file that is half written.
        temporary_folder = self.root / ".tmp"
        temporary_folder.mkdir(exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=temporary_folder, delete=False) as file:
            temporary = Path(file.name)
            try:
                file.write(data)
                file.flush()
                os.fsync(file.fileno())
                if overwrite:
                    with self._only_replacer():
                        if if_match is not None and (
                            not target.is_file() or self._info(area, target).etag != if_match
                        ):
                            raise FileChanged(f"{area}/{path}")
                        temporary.replace(target)
                else:
                    # A rename replaces a file that exists. A link fails, in one atomic step.
                    try:
                        os.link(temporary, target)
                    except FileExistsError as fault:
                        raise FileExists(f"{area}/{path}") from fault
            finally:
                temporary.unlink(missing_ok=True)
        return self._info(area, target)

    async def stat(self, area: Area, path: str) -> FileInfo | None:
        check_path(path)

        def look() -> FileInfo | None:
            file = self.root / area / path
            return self._info(area, file) if file.is_file() else None

        return await _in_thread(look)

    async def list(self, area: Area, prefix: str = "") -> list[FileInfo]:
        check_prefix(prefix)

        def look() -> list[FileInfo]:
            folder = self.root / area
            found = [
                self._info(area, file)
                for file in (folder / prefix.rpartition("/")[0]).rglob("*")
                if file.relative_to(folder).as_posix().startswith(prefix) and file.is_file()
            ]
            return sorted(found, key=lambda info: info.path)

        return await _in_thread(look)

    async def delete(self, area: Literal["notes"], path: str) -> None:
        check_erasable(area)
        check_path(path)

        def erase() -> None:
            with contextlib.suppress(*_NO_FILE):
                (self.root / area / path).unlink()

        await _in_thread(erase)

    def _info(self, area: Area, file: Path) -> FileInfo:
        stat = file.stat()
        return FileInfo(
            area=area,
            path=file.relative_to(self.root / area).as_posix(),
            size=stat.st_size,
            # No hash of the content: `list` would read every file. Each `put` makes a new
            # file, and an edit by hand sets the time.
            etag=f"{stat.st_ino:x}-{stat.st_mtime_ns:x}-{stat.st_size:x}",
            modified_at=clock.to_text(datetime.fromtimestamp(stat.st_mtime, UTC)),
        )
