"""The real transport and the real sign-in of the fetch tool (docs/specs/12-sharepoint-intake.md).

The transport talks to a server of the test on the loopback address, as the application of
`tests/eval/` does. No test calls Microsoft Graph, and none asks a service for a token.
"""

import asyncio
import socket
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer
from azure.core.credentials import AccessToken
from azure.core.exceptions import ClientAuthenticationError
from azure.identity.aio import DefaultAzureCredential

from app.adapters.sharepoint import graph
from app.adapters.sharepoint.graph import HttpTransport
from contracts.ports import Unavailable

# Longer than what the library holds of a reply at one time: no single read gives all of it.
LONG = bytes(range(256)) * 4096


class Host:
    """A server on the loopback address, and what it saw of each request."""

    base: str  # known when the server has its port
    transport: HttpTransport

    def __init__(self) -> None:
        self.seen: list[tuple[str, str, str | None]] = []  # method, address, token

    async def answer(self, request: web.Request) -> web.StreamResponse:
        self.seen.append((request.method, request.raw_path, request.headers.get("Authorization")))
        if request.path == "/moved":
            return web.Response(status=302, headers={"Location": "/file"})
        if request.path == "/busy":
            return web.Response(status=429, headers={"Retry-After": "2"})
        if request.path == "/long":
            return web.Response(body=LONG)
        return web.Response(body=b"0123456789")


@pytest.fixture
async def host() -> AsyncIterator[Host]:
    started = Host()
    application = web.Application()
    application.router.add_route("*", "/{address:.*}", started.answer)
    async with TestServer(application) as server, aiohttp.ClientSession() as session:
        started.base = f"http://127.0.0.1:{server.port}"
        started.transport = HttpTransport(session)
        yield started


async def test_the_transport_follows_no_redirect(host: Host) -> None:
    reply = await host.transport.get(f"{host.base}/moved", {"Authorization": "Bearer sample"}, 100)
    assert (reply.status, reply.location, reply.body) == (302, "/file", b"")
    assert host.seen == [("GET", "/moved", "Bearer sample")]


async def test_the_address_goes_out_as_it_was_built(host: Host) -> None:
    """The library decodes `%3A` and `%21` and resolves `..` when it may: here it may not."""
    address = "/v1.0/drives/b%21x/root:/a%3Ab%26c/../d%2Fe:/children?$skiptoken=x%2Fy+z"
    await host.transport.get(f"{host.base}{address}", {}, 100)
    assert host.seen == [("GET", address, None)]


@pytest.mark.parametrize(
    ("limit", "body"), [(0, b""), (4, b"0123"), (10, b"0123456789"), (11, b"0123456789")]
)
async def test_no_more_of_a_reply_is_read_than_the_limit(
    host: Host, limit: int, body: bytes
) -> None:
    assert (await host.transport.get(f"{host.base}/file", {}, limit)).body == body


async def test_a_reply_that_comes_in_pieces_is_read_up_to_the_limit(host: Host) -> None:
    whole = await host.transport.get(f"{host.base}/long", {}, len(LONG) + 1)
    assert (len(whole.body), whole.body == LONG) == (len(LONG), True)
    cut = await host.transport.get(f"{host.base}/long", {}, len(LONG) - 1)
    assert (len(cut.body), cut.body == LONG[:-1]) == (len(LONG) - 1, True)


async def test_a_body_that_ends_early_is_given_as_far_as_it_came() -> None:
    """The connection closes after half of the bytes. The tool then sees a size that differs."""

    async def cut(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readuntil(b"\r\n\r\n")
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 20\r\n\r\n0123456789")
        writer.close()

    server = await asyncio.start_server(cut, "127.0.0.1", 0)
    address = f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}/file"
    async with server, aiohttp.ClientSession() as session:
        reply = await HttpTransport(session).get(address, {}, 21)
    assert (reply.status, reply.body) == (200, b"0123456789")


async def test_a_line_break_in_an_address_ends_no_line_of_the_request(host: Host) -> None:
    """The library takes a line break out of an address, so a next page can add no header."""
    await host.transport.get(f"{host.base}/a\r\nX-Injected:1", {}, 100)
    assert host.seen == [("GET", "/aX-Injected:1", None)]


async def test_the_header_of_a_wait_is_passed_on(host: Host) -> None:
    reply = await host.transport.get(f"{host.base}/busy", {}, 0)
    assert (reply.status, reply.retry_after, reply.location) == (429, "2", None)


@pytest.mark.parametrize("address", ["a closed port", "https://[no-address", ""])
async def test_a_request_with_no_reply_is_unavailable(
    address: str, log_lines: list[dict[str, Any]]
) -> None:
    """Nobody listens, or the text is no address. The fault names neither."""
    if address == "a closed port":
        with socket.socket() as held:  # a port that was free a moment ago
            held.bind(("127.0.0.1", 0))
            address = f"http://127.0.0.1:{held.getsockname()[1]}/file"
    async with aiohttp.ClientSession() as session:
        with pytest.raises(Unavailable) as fault:
            await HttpTransport(session).get(address, {}, 100)
    assert "did not answer" in str(fault.value)
    assert "127.0.0.1" not in str(fault.value) and "no-address" not in str(fault.value)
    assert [(line["event"], line["service"]) for line in log_lines] == [
        ("service_fault", "SharePoint")
    ]
    assert "127.0.0.1" not in str(log_lines) and "no-address" not in str(log_lines)


class Credential:
    """Stands in for `DefaultAzureCredential`. It asks no service for a token."""

    options: list[dict[str, Any]] = []
    asked: list[tuple[str, ...]] = []
    closed: list[bool] = []
    error: Exception | None = None

    def __init__(self, **options: Any) -> None:
        self.options.append(options)

    async def __aenter__(self) -> "Credential":
        return self

    async def __aexit__(self, *error: object) -> None:
        self.closed.append(True)

    async def get_token(self, *scopes: str) -> AccessToken:
        self.asked.append(scopes)
        if self.error:
            raise self.error
        return AccessToken("sample-token", 0)


@pytest.fixture
def credential(monkeypatch: pytest.MonkeyPatch) -> type[Credential]:
    monkeypatch.setattr(Credential, "options", [])
    monkeypatch.setattr(Credential, "asked", [])
    monkeypatch.setattr(Credential, "closed", [])
    monkeypatch.setattr(Credential, "error", None)
    monkeypatch.setattr(graph, "DefaultAzureCredential", Credential)
    return Credential


async def test_the_token_of_a_real_run_is_one_for_microsoft_graph(
    credential: type[Credential],
) -> None:
    async with graph.connect() as calls:
        assert isinstance(calls._transport, HttpTransport)
        assert await calls._token() == "sample-token"
        assert credential.closed == []
    assert credential.asked == [("https://graph.microsoft.com/.default",)]
    assert credential.closed == [True]


async def test_a_sign_in_that_fails_is_unavailable_with_no_word_of_its_error(
    credential: type[Credential], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(credential, "error", ClientAuthenticationError("tenant 1234: token abc"))
    async with graph.connect() as calls:
        with pytest.raises(Unavailable) as fault:
            await calls._token()
    assert "sign-in" in str(fault.value)
    assert "1234" not in str(fault.value) and "abc" not in str(fault.value)


def test_the_sign_in_is_the_default_credential_of_the_library() -> None:
    assert vars(graph)["DefaultAzureCredential"] is DefaultAzureCredential


async def test_the_sign_in_of_a_person_is_left_out(
    credential: type[Credential], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The chain of the library goes on to the sign-in of `az`, of PowerShell and of an editor.
    With them, a machine with no certificate values would read the folder with the rights of
    the engineer. The library ignores an option that it does not know, so the real chain is
    built here with the options of the tool. No token is asked for."""
    person = {
        "AzureCliCredential",
        "AzureDeveloperCliCredential",
        "AzurePowerShellCredential",
        "SharedTokenCacheCredential",
        "VisualStudioCodeCredential",
    }
    async with graph.connect():
        pass
    (options,) = credential.options
    monkeypatch.delenv("AZURE_TOKEN_CREDENTIALS", raising=False)  # it can leave kinds out too
    whole, kept = DefaultAzureCredential(), DefaultAzureCredential(**options)
    try:
        in_library = {type(one).__name__ for one in whole.credentials}
        in_tool = {type(one).__name__ for one in kept.credentials}
    finally:
        await whole.close()
        await kept.close()
    assert person <= in_library
    # What stays: the values of the environment, a workload identity, a managed identity.
    assert len(kept.credentials) == 3 and not person & in_tool
    assert {"EnvironmentCredential", "ManagedIdentityCredential"} <= in_tool


async def test_a_certificate_that_cannot_be_read_is_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, log_lines: list[dict[str, Any]]
) -> None:
    """The environment names a certificate file that does not exist. No request is sent."""
    monkeypatch.setenv("AZURE_TENANT_ID", "00000000-0000-0000-0000-000000000000")
    monkeypatch.setenv("AZURE_CLIENT_ID", "11111111-1111-1111-1111-111111111111")
    monkeypatch.setenv("AZURE_CLIENT_CERTIFICATE_PATH", str(tmp_path / "no-such-file.pem"))
    monkeypatch.delenv("AZURE_CLIENT_SECRET", raising=False)
    monkeypatch.delenv("AZURE_TOKEN_CREDENTIALS", raising=False)  # it can leave the values out
    with pytest.raises(Unavailable) as fault:
        async with graph.connect():
            raise AssertionError("no sign-in was made")
    assert "no-such-file" not in str(fault.value) + str(log_lines)
    assert [(line["event"], line["error"]) for line in log_lines] == [
        ("service_fault", "FileNotFoundError")
    ]
