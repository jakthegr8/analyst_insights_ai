"""The Azure Blob file store: what it does with a path and with a reply (specification 15).

No test here calls the service. The set of tests/ports/test_file_store.py runs on the live one.
"""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from aiohttp import web
from azure.core import MatchConditions
from azure.core.exceptions import (
    AzureError,
    ClientAuthenticationError,
    HttpResponseError,
    ResourceExistsError,
    ResourceModifiedError,
    ResourceNotFoundError,
    ServiceRequestError,
)
from azure.storage.blob import BlobProperties

from app.adapters import azure_files
from app.adapters.azure_files import AzureBlobFileStore
from app.settings import settings
from contracts.ports import FileChanged, FileExists, FileInfo, FileMissing, Unavailable

MOMENT = datetime(2026, 3, 4, 5, 6, 7, tzinfo=UTC)


class Stand:
    """Stands in for the clients of the library: a call gives `reply`, or raises it."""

    def __init__(self, reply: Any = None) -> None:
        self.reply = reply
        self.calls: list[tuple[str, str]] = []  # the container, and the blob name or its start
        self.options: dict[str, Any] = {}

    def get_blob_client(self, container: str, blob: str) -> "Stand":
        self.calls.append((container, blob))
        return self

    def get_container_client(self, container: str) -> "Stand":
        self.container = container
        return self

    async def _give(self, *data: Any, **options: Any) -> Any:
        self.options = options
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply

    upload_blob = get_blob_properties = readall = _give

    async def download_blob(self, **_: Any) -> "Stand":
        await self._give()
        return self

    async def list_blobs(
        self, name_starts_with: str | None, **_: Any
    ) -> AsyncIterator[BlobProperties]:
        self.calls.append((self.container, name_starts_with or ""))
        for blob in await self._give():
            yield blob


class NoContainer(ResourceNotFoundError):
    error_code = "ContainerNotFound"  # the library sets it from the reply


def store_on(stand: Stand, prefix: str = "") -> AzureBlobFileStore:
    store = AzureBlobFileStore("https://account.example", prefix)
    store._service = stand  # type: ignore[assignment]
    return store


def blob(name: str, etag: str) -> BlobProperties:
    """What the library builds from a reply of the service."""
    return BlobProperties(
        **{"name": name, "Content-Length": 3, "ETag": etag, "Last-Modified": MOMENT}
    )


CALLS: dict[str, Callable[[AzureBlobFileStore], Awaitable[Any]]] = {
    "get": lambda store: store.get("facts", "a.json"),
    "put": lambda store: store.put("facts", "a.json", b"new"),
    "stat": lambda store: store.stat("facts", "a.json"),
    "list": lambda store: store.list("facts"),
}


@pytest.mark.parametrize("path", ["../facts/a.json", "turns/../a", "/a.json", "a\\b"])
async def test_a_path_that_leaves_its_area_reaches_no_service(path: str) -> None:
    """Scenario: A path that leaves its area."""
    stand = Stand()
    store = store_on(stand)
    with pytest.raises(ValueError):
        await store.get("records", path)
    with pytest.raises(ValueError):
        await store.put("records", path, b"x", overwrite=True)
    with pytest.raises(ValueError):
        await store.stat("records", path)
    with pytest.raises(ValueError):
        await store.list("records", path)
    assert stand.calls == []
    with pytest.raises(ValueError):
        AzureBlobFileStore("https://account.example", prefix=path)


def test_a_prefix_that_is_no_folder_is_refused() -> None:
    """`run-1` would also take the blobs of `run-10`."""
    with pytest.raises(ValueError, match="ends with /"):
        AzureBlobFileStore("https://account.example", prefix="run-1")


async def test_an_area_is_a_container_and_the_prefix_comes_before_the_path() -> None:
    stand = Stand(blob("run-1/reports/RPT000123.pdf", '"0x8DE0001"'))
    store = store_on(stand, "run-1/")
    await store.stat("raw", "reports/RPT000123.pdf")
    stand.reply = [blob("run-1/turns/b.json", "0x8DE0002"), blob("run-1/turns/a.json", "0x8DE0001")]
    listed = await store.list("records", "turns/")
    assert stand.calls == [("raw", "run-1/reports/RPT000123.pdf"), ("records", "run-1/turns/")]
    assert [info.path for info in listed] == ["turns/a.json", "turns/b.json"]


async def test_the_entity_tag_and_the_time_are_those_of_the_blob() -> None:
    """Scenario: The entity tag. A header holds the tag in quotes; a list holds it bare."""
    expected = FileInfo("facts", "a.json", 3, "0x8DE0001", "2026-03-04T05:06:07Z")
    assert await store_on(Stand(blob("a.json", '"0x8DE0001"'))).stat("facts", "a.json") == expected
    assert await store_on(Stand([blob("a.json", "0x8DE0001")])).list("facts") == [expected]
    written = Stand({"etag": '"0x8DE0001"', "last_modified": MOMENT})
    assert await store_on(written).put("facts", "a.json", b"new") == expected
    assert await store_on(Stand(b"new")).get("facts", "a.json") == b"new"


async def test_the_service_refuses_a_blob_that_exists() -> None:
    """Scenario: A record is written twice. The refusal is asked of the service."""
    stand = Stand(ResourceExistsError("BlobAlreadyExists"))
    store = store_on(stand)
    with pytest.raises(FileExists):
        await store.put("records", "turns/a.json", b"second")
    assert stand.options == {"overwrite": False}
    # With `overwrite=True` the same reply is no refusal of a second write: it is a fault.
    with pytest.raises(Unavailable):
        await store.put("records", "turns/a.json", b"second", overwrite=True)
    assert stand.options == {"overwrite": True}


async def test_the_service_refuses_to_replace_another_version() -> None:
    """Scenario: Two writers replace one version of a file. The tag goes out in quotes."""
    stand = Stand(ResourceModifiedError("ConditionNotMet"))
    with pytest.raises(FileChanged):
        await store_on(stand).put("facts", "a.json", b"new", overwrite=True, if_match="0x8DE0001")
    assert stand.options == {
        "overwrite": True,
        "etag": '"0x8DE0001"',
        "match_condition": MatchConditions.IfNotModified,
    }


async def test_a_blob_that_does_not_exist_is_a_missing_file() -> None:
    store = store_on(Stand(ResourceNotFoundError("BlobNotFound")))
    assert await store.stat("facts", "a.json") is None
    with pytest.raises(FileMissing):
        await store.get("facts", "a.json")
    # A write and a list get this reply only when the container does not exist.
    for name in ("put", "list"):
        with pytest.raises(Unavailable):
            await CALLS[name](store)


@pytest.mark.parametrize("name", CALLS)
@pytest.mark.parametrize(
    "error",
    [HttpResponseError("503"), ServiceRequestError("no route"), NoContainer("404")],
    ids=["status", "no-answer", "no-container"],
)
async def test_a_fault_of_the_service_is_unavailable(name: str, error: AzureError) -> None:
    """Scenario: A service fault."""
    with pytest.raises(Unavailable):
        await CALLS[name](store_on(Stand(error)))


@pytest.mark.parametrize("name", CALLS)
async def test_no_sign_in_is_unavailable_and_holds_no_detail(name: str) -> None:
    """Scenario: A laptop with no Azure sign-in."""
    error = ClientAuthenticationError("tenant 1234 said no: token abc")
    with pytest.raises(Unavailable) as raised:
        await CALLS[name](store_on(Stand(error)))
    message = str(raised.value)
    assert "sign-in" in message and "1234" not in message and "abc" not in message


@pytest.mark.parametrize("name", ["stat", "get", "list"])
async def test_a_read_with_no_reply_is_sent_again_soon(
    name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scenario: The file store does not reply. On a real connection: the library does the wait."""
    seen: list[str] = []
    headers = {"ETag": '"0x8DE0001"', "Last-Modified": "Wed, 04 Mar 2026 05:06:07 GMT"}

    async def reply(request: web.Request) -> web.Response:
        seen.append(request.method)
        if len(seen) == 1:
            await asyncio.sleep(5)  # longer than the wait of this test
        if name == "list":
            empty = "<EnumerationResults><Blobs/><NextMarker/></EnumerationResults>"
            return web.Response(text=empty, content_type="application/xml")
        whole = {"Content-Range": "bytes 0-2/3"} if name == "get" else {}
        return web.Response(status=206 if whole else 200, body=b"new", headers=headers | whole)

    application = web.Application()
    application.router.add_route("*", "/{path:.*}", reply)
    runner = web.AppRunner(application, shutdown_timeout=0.1)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", 0).start()
    monkeypatch.setattr(azure_files, "credential", lambda: None)
    assert azure_files._READ_WAIT["read_timeout"] * 4 < settings.snapshot_stale_after_s - 10
    monkeypatch.setitem(azure_files._READ_WAIT, "read_timeout", 0.2)
    store = AzureBlobFileStore(f"http://127.0.0.1:{runner.addresses[0][1]}/account")
    try:
        async with asyncio.timeout(4):
            await CALLS[name](store)
    finally:
        await store.aclose()
        await runner.cleanup()
    assert len(seen) == 2
