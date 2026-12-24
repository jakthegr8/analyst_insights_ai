"""The calls to Microsoft Graph of the fetch tool. All of them read.

Rules: docs/specs/12-sharepoint-intake.md. What keeps the calls safe is in this module:

- Every request is a GET: `Transport` has no other call.
- The token goes to the host of Microsoft Graph and to no other. The content call answers with
  a redirect to a download address on another host, and that address gets no token.
- A next page is read only from the host of Microsoft Graph.
- A value from outside (the drive, the folder path, the identifier of an item) is
  percent-encoded before it is a part of an address, and the address goes out as it was built.
- A reply is read up to the limit that the caller sets, and no further.
- The sign-in is that of the tool: a certificate, a workload identity or a managed identity. The
  sign-in of a person on the machine is not used.

A fault is `Unavailable`, with a status or the class of an error: no address, no name, no body.
"""

import asyncio
import contextlib
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import quote

import aiohttp
from azure.core.exceptions import AzureError
from azure.identity.aio import DefaultAzureCredential
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from yarl import URL

from app.adapters._azure import fault, unavailable

GRAPH = "https://graph.microsoft.com"
TRIES = 3  # for one request, while the service asks the tool to wait
WAIT_S = 5  # before a new try, when the service names no time
_SCOPE = f"{GRAPH}/.default"
_SERVICE = "SharePoint"
_WAIT_STATUSES = (429, 503)
# A page of 200 items has well under 1 MB. A longer reply is cut here, and is then no JSON.
_PAGE_MAX_BYTES = 16 * 1024 * 1024


@dataclass(frozen=True)
class Reply:
    """What the tool reads of a reply."""

    status: int
    body: bytes = b""
    location: str | None = None  # the header `Location` of a redirect
    retry_after: str | None = None  # the header `Retry-After`, as the service wrote it


class Transport(Protocol):
    """The way to the network. It can read, and nothing else."""

    async def get(self, url: str, headers: Mapping[str, str], limit: int) -> Reply:
        """Send one GET request. Follow no redirect. Read at most `limit` bytes of the body.

        A body that ends early is given as far as it came. Raise `Unavailable` when no reply
        came.
        """
        ...


class HttpTransport:
    """The transport of a real run."""

    def __init__(self, session: aiohttp.ClientSession) -> None:
        self._session = session

    async def get(self, url: str, headers: Mapping[str, str], limit: int) -> Reply:
        try:
            # `encoded=True`: the library would decode `%3A` in a path, and `:` ends a folder
            # path in an address of Microsoft Graph. It would also resolve a `..`.
            async with self._session.get(
                URL(url, encoded=True), headers=headers, allow_redirects=False
            ) as response:
                chunks, left = [], limit
                try:
                    while left and (chunk := await response.content.read(left)):
                        chunks.append(chunk)
                        left -= len(chunk)
                except aiohttp.ClientPayloadError:
                    pass  # the body ended early: the caller sees that its length is not the size
                return Reply(
                    response.status,
                    b"".join(chunks),
                    response.headers.get("Location"),
                    response.headers.get("Retry-After"),
                )
        except (aiohttp.ClientError, TimeoutError, ValueError) as error:  # also: no address
            raise unavailable(_SERVICE, error) from None


@dataclass(frozen=True)
class Item:
    """A file of the folder, as Microsoft Graph lists it."""

    id: str
    name: str
    below: tuple[str, ...]  # the folders from the set folder down to the file
    size: int | None
    ctag: str | None
    is_file: bool  # false for an item that is no file and no folder, such as a notebook
    malware: bool


class _Child(BaseModel):
    """What the tool reads of a drive item. Every other property of the reply stops here."""

    model_config = ConfigDict(strict=True)

    id: str
    name: str
    size: int | None = Field(default=None, ge=0)
    ctag: str | None = Field(default=None, alias="cTag")
    folder: dict[str, Any] | None = None
    file: dict[str, Any] | None = None
    malware: dict[str, Any] | None = None  # present and not null: the item holds malware


class _Page(BaseModel):
    value: list[_Child]
    next: str | None = Field(default=None, alias="@odata.nextLink")


# The list call names the properties that `_Child` reads, so that `malware` does not depend on
# what Microsoft Graph gives when it is not asked, and no other property comes to the tool.
_CHILDREN = "children?$select=id,name,size,cTag,folder,file,malware"


def _drive(drive_id: str) -> str:
    return f"{GRAPH}/v1.0/drives/{quote(drive_id, safe='')}"


def _seconds(retry_after: str | None) -> int:
    """The wait that the service asks for, in whole seconds. Without one: 5 seconds."""
    try:
        seconds = int(retry_after or "")
    except ValueError:
        return WAIT_S
    return seconds if seconds >= 0 else WAIT_S


class Graph:
    """Lists one folder and downloads its files, with the rights of the token."""

    def __init__(
        self,
        transport: Transport,
        token: Callable[[], Awaitable[str]],
        wait: Callable[[float], Awaitable[object]] = asyncio.sleep,
    ) -> None:
        self._transport = transport
        self._token = token
        self._wait = wait

    async def files(self, drive_id: str, folder: str) -> list[Item]:
        """Every file of the folder and of the folders below it, page by page."""
        parts = [part for part in folder.split("/") if part]
        if any(part in (".", "..") for part in parts):
            # A server may resolve such a part, and the call would then read another folder.
            raise fault(_SERVICE, "The folder path holds a part `.` or `..`")
        drive = _drive(drive_id)
        path = "/".join(quote(part, safe="") for part in parts)
        found: list[Item] = []
        # The folder of the setting by its path, and each folder below it by its identifier.
        folders: list[tuple[tuple[str, ...], str]] = [
            ((), f"{drive}/root:/{path}:/{_CHILDREN}" if parts else f"{drive}/root/{_CHILDREN}")
        ]
        while folders:
            below, url = folders.pop()
            next_page: str | None = url
            while next_page:
                page = await self._page(next_page)
                for child in page.value:
                    if child.folder is not None:
                        children = f"{drive}/items/{quote(child.id, safe='')}/{_CHILDREN}"
                        folders.append(((*below, child.name), children))
                    else:
                        found.append(
                            Item(
                                id=child.id,
                                name=child.name,
                                below=below,
                                size=child.size,
                                ctag=child.ctag,
                                is_file=child.file is not None,
                                malware=child.malware is not None,
                            )
                        )
                next_page = page.next
        return found

    async def _page(self, url: str) -> _Page:
        if not url.startswith(f"{GRAPH}/"):
            raise fault(_SERVICE, "The next page is not on the host of Microsoft Graph")
        reply = await self._get(url, _PAGE_MAX_BYTES)
        if reply.status != 200:
            message = f"Microsoft Graph refused the list call with the status {reply.status}"
            raise fault(_SERVICE, message, status=reply.status)
        try:
            return _Page.model_validate_json(reply.body)
        except ValidationError:
            # The message of the error quotes the reply, which holds names.
            message = "The reply to the list call is no list of drive items"
            raise fault(_SERVICE, message, status=reply.status) from None

    async def content(self, drive_id: str, item_id: str, limit: int) -> bytes:
        """The first `limit` bytes of a file: all of it when it has no more."""
        reply = await self._get(
            f"{_drive(drive_id)}/items/{quote(item_id, safe='')}/content", limit
        )
        if reply.status == 302 and reply.location:
            # The download address is on another host. It needs no token, and `_once` gives none.
            reply = await self._get(reply.location, limit)
        if reply.status != 200:
            message = f"The download ended with the status {reply.status}"
            raise fault(_SERVICE, message, status=reply.status)
        return reply.body

    async def _get(self, url: str, limit: int) -> Reply:
        """One request, with up to 3 tries while the service asks the tool to wait."""
        reply = await self._once(url, limit)
        for _ in range(TRIES - 1):
            if reply.status not in _WAIT_STATUSES:
                break
            # shortcut: the wait that the service asks for has no upper limit, and the run keeps
            # its claim for that long. Cap the wait when a run is seen to hang on it.
            await self._wait(_seconds(reply.retry_after))
            reply = await self._once(url, limit)
        return reply

    async def _once(self, url: str, limit: int) -> Reply:
        if not url.startswith("https://"):
            raise fault(_SERVICE, "An address is not an https address")
        # The token goes to the host of Microsoft Graph and to no other.
        to_graph = url.startswith(f"{GRAPH}/")
        headers = {"Authorization": f"Bearer {await self._token()}"} if to_graph else {}
        return await self._transport.get(url, headers, limit)


@contextlib.asynccontextmanager
async def connect() -> AsyncIterator[Graph]:
    """The calls of a real run, with the sign-in of the environment.

    `DefaultAzureCredential` takes the certificate of an app registration that the environment
    names on an engineer's machine, and the managed identity of the job in Azure. The credential
    of the Azure adapters reads nothing of the environment, so the tool has its own.
    """
    try:
        # The sign-ins of a person are left out. With them, a machine with no certificate values
        # would read the folder with the rights of the engineer who is signed in to `az`, and
        # not with the one grant of the app registration.
        credential = DefaultAzureCredential(
            exclude_cli_credential=True,
            exclude_developer_cli_credential=True,
            exclude_powershell_credential=True,
            exclude_shared_token_cache_credential=True,
            exclude_visual_studio_code_credential=True,
        )
    except Exception as error:  # the certificate file could not be read, or no sign-in is left
        raise fault(_SERVICE, "The sign-in of the environment is not valid", error=error) from None

    async def token() -> str:
        try:
            return (await credential.get_token(_SCOPE)).token
        except AzureError as error:
            raise unavailable(_SERVICE, error) from None

    # 10 minutes for one request: a file of 50 MB on a slow line. 30 seconds without a byte.
    timeout = aiohttp.ClientTimeout(total=600, sock_connect=10, sock_read=30)
    async with credential, aiohttp.ClientSession(timeout=timeout) as session:
        yield Graph(HttpTransport(session), token)
