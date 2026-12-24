"""Fixtures of the fetch tool: a stand-in for Microsoft Graph and for the download host.

No test of this folder calls Microsoft Graph. The tool gets `Drive` as its transport, its token
and its wait, and `Drive` records every request. The loader of the tests that run it after the
tool is the one of `tests/loading/`, with its doubles.
"""

import contextlib
import itertools
import json
import re
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qs, quote, unquote, urlsplit

import pytest

from app.adapters.sharepoint import fetch
from app.adapters.sharepoint.graph import Graph, Reply
from app.ports import Ports
from app.ports import ports as current_ports
from tests.loading.conftest import seams, world

__all__ = ["seams", "world"]

API = "https://graph.microsoft.com/v1.0"
DRIVE_ID = "b!sample-drive"
DRIVE = f"{API}/drives/b%21sample-drive"
LIST = "children?$select=id,name,size,cTag,folder,file,malware"  # the end of a list call
DOWNLOADS = "https://downloads.example"  # the host of the download addresses
TOKEN = "sample-token-0a1b2c3d"
PAGE = 200  # the items of one page of the list call
PDF = b"%PDF-1.7 a sample report"
JOBS = ("records", "fetches/")  # the area and the folder of the job files


@dataclass
class File:
    id: str
    content: bytes
    version: int = 1
    malware: bool | None = False  # None: the item has the property with the value null
    size: int | None = None  # what the list call states, when not the length of the content

    @property
    def ctag(self) -> str:
        return f'"c:{{{self.id}}},{self.version}"'


@dataclass(frozen=True)
class Request:
    method: str
    url: str
    headers: Mapping[str, str]
    limit: int


@dataclass
class _Plan:
    part: str
    after: int
    result: Reply | BaseException


def listing(*items: dict[str, Any], next_link: str | None = None) -> Reply:
    """The reply to a list call with these drive items."""
    page: dict[str, Any] = {"value": list(items)}
    if next_link:
        page["@odata.nextLink"] = next_link
    return Reply(200, json.dumps(page).encode())


class Drive:
    """A document library in memory: the transport, the token and the wait of the tool."""

    def __init__(self) -> None:
        # By the path in the library, such as `Reports/2025/RPT000123.pdf`.
        self.files: dict[str, File] = {}
        self.folders = {"Reports"}  # the folders that exist with no file in them
        self.requests: list[Request] = []
        self.waits: list[float] = []
        self._plans: list[_Plan] = []
        self._numbers = itertools.count(1)
        self._folder_ids: dict[str, str] = {}

    # --- what a test does to the library ------------------------------------------

    def put(self, path: str, content: bytes = PDF, **options: Any) -> File:
        """Add a file, or change its content: the item keeps its identifier, the `cTag` changes."""
        file = self.files.get(path)
        if file:
            file.content, file.version = content, file.version + 1
        else:
            file = self.files[path] = File(f"01ITEM{next(self._numbers):04d}", content)
        for name, value in options.items():
            setattr(file, name, value)
        return file

    def rename(self, path: str, new_path: str) -> None:
        """A new name changes no content: the identifier and the `cTag` stay."""
        self.files[new_path] = self.files.pop(path)

    def remove(self, path: str) -> None:
        del self.files[path]

    def plan(self, part: str, result: Reply | BaseException, after: int = 0) -> None:
        """The request number `after` + 1 whose address holds `part` gets `result`, once."""
        self._plans.append(_Plan(part, after, result))

    def sent(self, part: str) -> list[Request]:
        """The requests whose address holds `part`."""
        return [request for request in self.requests if part in request.url]

    # --- what the tool calls --------------------------------------------------------

    async def token(self) -> str:
        return TOKEN

    async def wait(self, seconds: float) -> None:
        self.waits.append(seconds)

    async def get(self, url: str, headers: Mapping[str, str], limit: int) -> Reply:
        self.requests.append(Request("GET", url, dict(headers), limit))
        for plan in self._plans:
            if plan.part in url:
                if plan.after:
                    plan.after -= 1
                    break
                self._plans.remove(plan)
                if isinstance(plan.result, BaseException):
                    raise plan.result
                return plan.result
        return self._reply(url, headers.get("Authorization"), limit)

    # --- the replies of the two hosts -------------------------------------------------

    def _reply(self, url: str, token: str | None, limit: int) -> Reply:
        address = urlsplit(url)
        if url.startswith(f"{DOWNLOADS}/download/"):
            file = self._file(unquote(address.path.rpartition("/")[2]))
            if token or file is None:
                # The address is signed, and a token has no place on this host.
                return Reply(400 if token else 404)
            return Reply(200, file.content[:limit])
        if not url.startswith(f"{DRIVE}/"):
            return Reply(404)
        if token != f"Bearer {TOKEN}":
            return Reply(401)
        rest = address.path.removeprefix(urlsplit(DRIVE).path)  # still percent-encoded
        if match := re.fullmatch(r"/items/([^/]+)/content", rest):
            file = self._file(unquote(match[1]))
            if file is None:
                return Reply(404)
            signed = f"{DOWNLOADS}/download/{quote(file.id, safe='')}?tempauth=sample"
            return Reply(302, location=signed)
        folder: str | None
        if rest == "/root/children":
            folder = ""
        elif match := re.fullmatch(r"/root:/(.+):/children", rest):
            folder = unquote(match[1])
        elif match := re.fullmatch(r"/items/([^/]+)/children", rest):
            folder = self._folder_ids.get(unquote(match[1]))
        else:
            return Reply(404)
        if folder is None or not self._exists(folder):
            return Reply(404)
        query = parse_qs(address.query)
        asked = query.get("$select", [""])[0]
        children = self._children(folder)
        if asked:  # as Microsoft Graph does: an item has the properties that the call names
            names = asked.split(",")
            children = [{name: one[name] for name in names if name in one} for one in children]
        start = int(query.get("$skiptoken", ["0"])[0])
        select = f"$select={asked}&" if asked else ""
        next_link = f"{url.partition('?')[0]}?{select}$skiptoken={start + PAGE}"
        more = start + PAGE < len(children)
        page = listing(*children[start : start + PAGE], next_link=next_link if more else None)
        return Reply(200, page.body[:limit])

    def _file(self, item_id: str) -> File | None:
        return next((file for file in self.files.values() if file.id == item_id), None)

    def _exists(self, folder: str) -> bool:
        paths = (*self.files, *(f"{held}/" for held in self.folders))
        return not folder or any(path.startswith(f"{folder}/") for path in paths)

    def _children(self, folder: str) -> list[dict[str, Any]]:
        """The drive items of a folder, as the list call gives them, by name."""
        start = f"{folder}/" if folder else ""
        items: dict[str, dict[str, Any]] = {}
        for path in (*self.files, *(f"{held}/" for held in self.folders)):
            if not path.startswith(start):
                continue
            name, _, deeper = path.removeprefix(start).partition("/")
            if not name:
                continue  # the folder itself
            if deeper or path.endswith("/"):
                items[name] = self._folder_item(start + name)
            else:
                items[name] = self._file_item(path, self.files[path])
        return [items[name] for name in sorted(items)]

    def _folder_item(self, path: str) -> dict[str, Any]:
        if path not in self._folder_ids.values():
            self._folder_ids[f"01FOLDER{next(self._numbers):04d}"] = path
        item_id = next(key for key, held in self._folder_ids.items() if held == path)
        name = path.rpartition("/")[2]
        return {"id": item_id, "name": name, "size": 0, "folder": {"childCount": 1}}

    def _file_item(self, path: str, file: File) -> dict[str, Any]:
        """A drive item as Microsoft Graph holds it, with the properties that the tool must not
        pass on. A list call that names its properties gets only those."""
        item: dict[str, Any] = {
            "id": file.id,
            "name": path.rpartition("/")[2],
            "size": len(file.content) if file.size is None else file.size,
            "cTag": file.ctag,
            "eTag": f'"{{{file.id}}},{file.version}"',
            "file": {"mimeType": "application/octet-stream"},
            "webUrl": f"https://tenant.example/sites/research/{quote(path)}",
            "lastModifiedBy": {"user": {"displayName": "Analyst A"}},
            "@microsoft.graph.downloadUrl": f"{DOWNLOADS}/download/{file.id}?tempauth=sample",
        }
        if file.malware is not False:
            item["malware"] = {"description": "Sample.Malware"} if file.malware else None
        return item


class Tool:
    """The fetch tool on the stand-in, and what a test looks at."""

    def __init__(self, drive: Drive) -> None:
        self.drive = drive
        self.job: dict[str, Any] = {}

    @property
    def store(self) -> Any:
        """The in-memory file store of the test."""
        return current_ports().files

    def run(self) -> int:
        """One run from the command line. Returns the exit code; `job` is then its job file."""
        code = fetch.main([])
        jobs = [path for area, path in self.store._files if (area, path[:8]) == JOBS]
        self.job = json.loads(self.store._files["records", max(jobs)][0])
        return code

    def raw(self, path: str | None = None) -> Any:
        """The content of a file of `raw`, or None. With no path: the paths of `raw`."""
        if path is None:
            return {held for area, held in self.store._files if area == "raw"}
        held = self.store._files.get(("raw", path))
        return held[0] if held else None

    def outcomes(self) -> list[tuple[str, str, str | None]]:
        return [(file["name"], file["outcome"], file["reason"]) for file in self.job["files"]]


@pytest.fixture
def tool(ports: Ports, monkeypatch: pytest.MonkeyPatch) -> Tool:
    """The tool on an empty store, with the environment of a run and `Drive` for the network."""
    drive = Drive()
    monkeypatch.setenv("SHAREPOINT_DRIVE_ID", DRIVE_ID)
    monkeypatch.setenv("SHAREPOINT_FOLDER", "/Reports")
    monkeypatch.delenv("AZURE_CLIENT_SECRET", raising=False)

    @contextlib.asynccontextmanager
    async def connect() -> AsyncIterator[Graph]:
        yield Graph(drive, drive.token, drive.wait)

    monkeypatch.setattr(fetch, "connect", connect)
    monkeypatch.setattr(fetch, "configure", lambda: None)
    # The adapters that the test set: those of `ports`, or of `world` with its parser.
    monkeypatch.setattr(fetch, "build_ports", current_ports)
    return Tool(drive)
