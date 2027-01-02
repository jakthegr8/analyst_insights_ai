"""Builds the application and chooses the adapters.

This module and `app/adapters/` are the only places that name an adapter
(decision D-03). Run on the fakes: `./run_fakes.sh`.
"""

import gzip
import json
import logging
import mimetypes
import re
import sys
import uuid
from collections.abc import AsyncIterator, Callable, Coroutine
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.openapi.utils import get_openapi
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import Request
from starlette.routing import Route
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app import __version__, clock, mcp_server, prompts, texts, warm
from app.adapters.fake_files import MemoryFileStore
from app.adapters.fake_models import FakeModels
from app.adapters.fake_parser import FakeParser
from app.adapters.fake_search import FakeSearch
from app.adapters.fake_speech import FakeSpeech
from app.adapters.local_files import LocalFolderFileStore
from app.api import (
    brief,
    companies,
    conversations,
    coverage,
    dev_login,
    drafts,
    errors,
    health,
    my_list,
    nav_models,
    notes,
    reports,
    results,
    session,
    speech,
    starters,
    turns,
)
from app.auth import guards, sessions
from app.loading import load
from app.log import configure, log, log_fault
from app.notes import drafts as note_drafts
from app.notes import reading, samples
from app.notes import store as notes_store
from app.policy import snapshot
from app.ports import Ports, set_ports
from app.ports import ports as current_ports
from app.settings import settings
from app.turns import runner
from contracts.ports import FileStore, Models, Parser, Search, Speech

_ROOT = Path(__file__).resolve().parents[1]
# The build puts the hash of the content of a file in its name: `main-VHOQJW5Q.js`. It does so
# for its own files, which are in the root and in `media/`, and not for the copies in `assets/`.
# The report viewer puts its version in the names of its code: `assets/viewer-6.5.1538.min.mjs`.
# A name of the two kinds is never used again for other content.
_HASH_IN_NAME = re.compile(
    r"^/((media/)?[^/]+-[A-Z0-9]{8}\.\w+|assets/[^/]+-\d+\.\d+\.\d+[^/]*\.m?js)$"
)


def _azure_setting(name: str) -> str:
    """A setting that an Azure adapter needs (docs/specs/15-azure-adapters.md)."""
    value = str(getattr(settings, name))
    if not value:
        raise RuntimeError(f"The setting {name} is empty, and the adapter `azure` needs it")
    if name.endswith("_url") and not value.startswith("https://"):
        # The sign-in token goes to this address: never over plain HTTP.
        raise RuntimeError(f"The setting {name} must start with https://")
    return value


# An Azure adapter is imported only when the settings name it: an application on the fakes
# loads no Azure library.
def _azure_files() -> FileStore:
    from app.adapters.azure_files import AzureBlobFileStore

    notes_url = _azure_setting("azure_notes_blob_url") if settings.azure_notes_blob_url else ""
    return AzureBlobFileStore(_azure_setting("azure_blob_url"), notes_url=notes_url)


def _azure_parser() -> Parser:
    from app.adapters.azure_parser import ContentUnderstandingParser

    own = "azure_parser_url" if settings.azure_parser_url else "azure_ai_url"
    return ContentUnderstandingParser(_azure_setting(own))


def _azure_search() -> Search:
    from app.adapters.azure_search import AzureSearch

    return AzureSearch(_azure_setting("azure_search_url"), _azure_setting("azure_search_index"))


def _azure_internal() -> Search | None:
    """The index of the private notes. None: the notes are off until both settings are set."""
    if not (settings.azure_notes_index and settings.azure_notes_blob_url):
        return None
    from app.adapters.azure_search import AzureSearch

    return AzureSearch(_azure_setting("azure_search_url"), settings.azure_notes_index)


def _azure_models() -> Models:
    deployments = settings.azure_deployments
    for deployment in sorted(set(deployments.values())):
        price = settings.model_prices_usd_per_token.get(deployment, {})
        if not {"input", "output"} <= price.keys():
            # The daily cost cap counts a model with no price, or half a price, as 0.
            raise RuntimeError(
                f"The deployment {deployment!r} has no price in model_prices_usd_per_token"
            )
    from app.adapters.azure_models import AzureModels

    return AzureModels(_azure_setting("azure_ai_url"), deployments)


def _azure_speech() -> Speech:
    from app.adapters.azure_speech import AzureSpeech

    return AzureSpeech(_azure_setting("azure_speech_url"), _azure_setting("azure_speech_voice"))


# Adapter name to its builder, for each interface. A later adapter is added here.
_FILES: dict[str, Callable[[], FileStore]] = {
    "local": lambda: LocalFolderFileStore(settings.store_root),
    "fake": lambda: MemoryFileStore(),
    "azure": _azure_files,
}
_PARSERS: dict[str, Callable[[], Parser]] = {
    "fake": lambda: FakeParser(settings.fixtures_dir / "parsed"),
    "azure": _azure_parser,
}
_SEARCHES: dict[str, Callable[[], Search]] = {
    "fake": lambda: FakeSearch(),
    "azure": _azure_search,
}
# The index of the private notes is of the same kind as that of the reports, and another one.
_INTERNAL: dict[str, Callable[[], Search | None]] = {
    "fake": lambda: FakeSearch(),
    "azure": _azure_internal,
}
_MODELS: dict[str, Callable[[], Models]] = {
    "fake": lambda: FakeModels(settings.fixtures_dir / "models"),
    "azure": _azure_models,
}
_SPEECH: dict[str, Callable[[], Speech | None]] = {
    "none": lambda: None,
    "fake": lambda: FakeSpeech(),
    "azure": _azure_speech,
}


def build_ports() -> Ports:
    """The adapters that `settings.adapters` names."""
    names = {"speech": "none", **settings.adapters}

    def build[T](interface: str, builders: dict[str, Callable[[], T]]) -> T:
        name = names.get(interface, "")
        if name not in builders:
            raise RuntimeError(f"No adapter {name!r} for the interface {interface!r}")
        return builders[name]()

    return Ports(
        files=build("files", _FILES),
        parser=build("parser", _PARSERS),
        search=build("search", _SEARCHES),
        models=build("models", _MODELS),
        speech=build("speech", _SPEECH),
        internal=build("search", _INTERNAL),
        adapters=dict(names),
    )


async def close_adapters(ports: Ports) -> None:
    """Close the network clients of the adapters that hold one, and the Azure sign-in.

    A close that fails does not keep the others open, and is not raised: the work of the caller
    has ended, and its own error must reach the caller.
    """
    closes = [getattr(a, "aclose", None) for a in (ports.files, ports.parser, ports.search)]
    closes += [getattr(a, "aclose", None) for a in (ports.models, ports.speech, ports.internal)]
    if "azure" in ports.adapters.values():
        from app.adapters._azure import close_credential

        closes.append(close_credential)
    for close in closes:
        if close is not None:
            try:
                await close()
            except Exception as error:
                log("close_failed", level=logging.WARNING, error=type(error).__name__)


async def and_close[T](work: Coroutine[Any, Any, T]) -> T:
    """The work of a command-line tool; the adapters are closed when it ends."""
    try:
        return await work
    finally:
        await close_adapters(current_ports())


# The largest valid body is a question of 2,000 characters.
_MAX_BODY_BYTES = 64 * 1024
# A recording of 30 seconds, the longest that the front end makes: 0.5 MB at the 128 kbit/s that a
# browser takes when it does not follow the rate it is asked for.
_MAX_SOUND_BYTES = 1024 * 1024


def _body_limit(scope: Scope) -> int:
    if scope["path"] == speech.SOUND_PATH:
        return _MAX_SOUND_BYTES
    if scope["path"] == notes.NOTES_PATH and scope["method"] == "POST":
        # A file of this size goes in the memory: only for somebody who is signed in.
        token = Request(scope).cookies.get(guards.SESSION_COOKIE)
        if token and sessions.find(token):
            largest = settings.notes_pdf_max_bytes
            if settings.notes_recording:
                largest = max(largest, settings.notes_recording_max_bytes)
            return largest + _MAX_BODY_BYTES
    if scope["path"].startswith(f"{notes.NOTES_PATH}/") and scope["method"] == "PUT":
        # A corrected transcript: a character has up to 4 bytes.
        token = Request(scope).cookies.get(guards.SESSION_COOKIE)
        if token and sessions.find(token):
            return 4 * settings.notes_typed_max_chars + _MAX_BODY_BYTES
    return _MAX_BODY_BYTES


async def _read_body(scope: Scope, receive: Receive) -> bytes | None:
    """The whole body of the request. None when it is over the limit: it is then not read on."""
    limit = _body_limit(scope)
    declared = dict(scope["headers"]).get(b"content-length", b"0")
    if declared.isdigit() and int(declared) > limit:
        return None
    body = b""
    while True:
        message = await receive()
        if message["type"] != "http.request":
            return body
        body += bytes(message.get("body", b""))
        if len(body) > limit:
            return None
        if not message.get("more_body", False):
            return body


def _replay(body: bytes, receive: Receive) -> Receive:
    """Gives the body that was read, then what the connection gives."""
    sent = False

    async def replayed() -> Message:
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        return await receive()

    return replayed


class CompressedOnce:
    """Around the files of the front end: a file that never changes is compressed once.

    The same files go to every first visit. To compress them again took the server 26 ms for the
    first screen and 107 ms more for a report, on a fast processor. The reply to the first request
    is kept as it went out, and it goes out again to each browser that takes `gzip`.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self.kept: dict[str, list[Message]] = {}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        asked = Headers(scope=scope) if scope["type"] == "http" else None
        if (
            asked is None
            or scope["method"] != "GET"
            or not _HASH_IN_NAME.search(scope["path"])
            or "gzip" not in asked.get("accept-encoding", "")
            # A part of a file, and "did it change?": the files answer these themselves.
            or any(name in asked for name in ("range", "if-none-match", "if-modified-since"))
        ):
            await self.app(scope, receive, send)
            return
        if scope["path"] not in self.kept:
            sent: list[Message] = []

            async def keep(message: Message) -> None:
                sent.append(message)

            await self.app(scope, receive, keep)
            if (
                # A browser that left before the end cut the reply short: no part came, or the
                # last one says that more follows. Kept, it would be the file for every browser.
                len(sent) < 2
                or sent[-1].get("more_body", False)
                or sent[0]["status"] != 200
                or any(part["type"] != "http.response.body" for part in sent[1:])
            ):
                for message in sent:
                    await send(message)
                return
            start, parts = sent[0], sent[1:]
            body = b"".join(part.get("body", b"") for part in parts)
            headers = [(k, v) for k, v in start["headers"] if k.lower() != b"content-length"]
            headers.append((b"content-length", str(len(body)).encode()))
            self.kept[scope["path"]] = [
                {**start, "headers": headers},
                {"type": "http.response.body", "body": body},
            ]
        for message in self.kept[scope["path"]]:
            await send(message)


# Over HTTP/2 a smaller reply leaves in one packet with its headers, compressed or not.
_COMPRESS_FROM_BYTES = 1000
# Of 9, timed on a list of the shape and size of the coverage list: 85 kB come to 10 kB in
# 0.6 ms on a fast processor. Level 9 takes twice the time for 6% fewer bytes.
_GZIP_LEVEL = 6


class CompressedJson:
    """Around the API: a whole JSON reply of 1,000 bytes or more goes out as gzip, when the
    request takes gzip.

    The coverage list is 85 kB: three flights of packets on a new connection, and one flight
    when it is compressed. Every other reply passes as it is, part by part. The stream of a turn
    is never compressed: a compressor holds text back, and the sentences of an answer would
    arrive late or in lumps. Neither is the file of a report: a PDF is compressed already.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            # The files of the front end have their own compression, below.
            or not scope["path"].startswith("/api/")
            # shortcut: "gzip;q=0" refuses gzip and gets it all the same, as from the layer of
            # the files, read the q value when a client sends one.
            or "gzip" not in Headers(scope=scope).get("accept-encoding", "")
        ):
            await self.app(scope, receive, send)
            return
        held: Message | None = None

        async def send_compressed(message: Message) -> None:
            nonlocal held
            if message["type"] == "http.response.start":
                told = Headers(raw=message.get("headers", []))
                if (
                    told.get("content-type") == "application/json"
                    and "content-encoding" not in told  # compressed below: not a second time
                ):
                    held = message  # until the body shows its size
                    return
            elif held is not None:
                start, held = held, None
                body = message.get("body", b"")
                # A reply that comes in parts is a stream: each part goes out when it comes.
                if not message.get("more_body", False) and len(body) >= _COMPRESS_FROM_BYTES:
                    # shortcut: the event loop waits while a reply is compressed (8 ms for 1 MB
                    # on a fast processor), give the work to a thread when a reply is that large.
                    # `mtime=0`: the bytes carry no time of the system clock (decision D-16).
                    body = gzip.compress(body, compresslevel=_GZIP_LEVEL, mtime=0)
                    headers = MutableHeaders(raw=list(start["headers"]))
                    headers["content-encoding"] = "gzip"
                    headers["content-length"] = str(len(body))
                    headers.add_vary_header("Accept-Encoding")
                    start = {**start, "headers": headers.raw}
                    message = {**message, "body": body}
                await send(start)
            await send(message)

        await self.app(scope, receive, send_compressed)


class RequestEnvelope:
    """Around every request: the request identifier, the safe headers, the size limit of the
    body, the `request` line of the log, and the reply to a fault that no code handles."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = uuid.uuid4().hex
        started = clock.now()
        status = 500
        replied = False

        async def send_with_headers(message: Message) -> None:
            nonlocal status, replied
            if message["type"] == "http.response.start":
                replied = True
                status = message["status"]
                # A reply with no route is a file of the front end. Every other reply is not kept.
                from_api = scope.get("route") is not None or status >= 400
                extra = [
                    (b"x-request-id", request_id.encode()),
                    (b"x-content-type-options", b"nosniff"),
                    (b"referrer-policy", b"no-referrer"),
                    (b"content-security-policy", settings.content_security_policy.encode()),
                ]
                if from_api:
                    extra.append((b"cache-control", b"no-store"))
                elif _HASH_IN_NAME.search(scope["path"]):
                    # A new build gives a new name, so the browser never asks for this one again.
                    extra.append((b"cache-control", b"public, max-age=31536000, immutable"))
                elif scope["path"].startswith("/assets/"):
                    # The small files of the report viewer, as its words. They change with the
                    # library only, and asking for each one delays the first page of a report.
                    extra.append((b"cache-control", b"public, max-age=86400"))
                else:
                    # The page names the built files: the browser asks at each use if it changed.
                    extra.append((b"cache-control", b"no-cache"))
                names = {name for name, _ in extra}
                kept = [(k, v) for k, v in message.get("headers", []) if k.lower() not in names]
                message = {**message, "headers": kept + extra}
            await send(message)

        async def reply(status_code: int, code: str) -> None:
            body = json.dumps(
                {"error": {"code": code, "message": texts.ERROR_MESSAGES[code]}}
            ).encode()
            await send_with_headers(
                {
                    "type": "http.response.start",
                    "status": status_code,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode()),
                    ],
                }
            )
            await send_with_headers({"type": "http.response.body", "body": body})

        try:
            # Read before any route, and before the session check: a body cannot fill the memory.
            body = await _read_body(scope, receive)
            if body is None:
                is_note = scope["path"] == notes.NOTES_PATH
                await reply(413, "file_too_large" if is_note else "invalid_request")
            else:
                await self.app(scope, _replay(body, receive), send_with_headers)
        except Exception as fault:
            log_fault(fault, request_id=request_id)
            if not replied:
                await reply(500, "service_problem")
        finally:
            route = scope.get("route")
            log(
                "request",
                request_id=request_id,
                method=scope["method"],
                route=getattr(route, "path", None),
                status=status,
                duration_ms=round((clock.now() - started).total_seconds() * 1000),
                user_key=scope.get("state", {}).get("user_key"),
            )


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    configure(sys.stdout)
    ports = build_ports()
    set_ports(ports)
    log(
        "start",
        app=__version__,
        loader=settings.loader_version,
        prompts=prompts.versions(),
        adapters=dict(ports.adapters),
    )
    try:
        await snapshot.startup()
        await guards.startup()
        await runner.startup()
        await notes_store.startup()
        await note_drafts.startup()
        await reading.startup()
        if ports.internal is not None:
            if ports.adapters["search"] == "fake":
                await reading.fill_index()  # as below: the index is in the memory
            await samples.install()
        if ports.adapters["search"] == "fake" and ports.adapters["files"] != "fake":
            # The fake index is in the memory of this process: fill it from the passage files.
            await load.run(rebuild_index=True)
        if ports.adapters["search"] == "azure":
            warm.startup()
    except BaseException:
        await close_adapters(ports)  # a start that fails leaves no client open
        raise
    try:
        async with app.state.tools.server.session_manager.run():
            yield
    finally:
        await warm.shutdown()
        await runner.wait_for_all()  # every turn gets its record
        await note_drafts.shutdown()
        await reading.shutdown()
        await guards.shutdown()
        await snapshot.shutdown()
        await close_adapters(ports)


def _description(app: FastAPI) -> dict[str, Any]:
    """The API description, as `contracts/openapi.yaml` gives it. No route serves it."""
    if app.openapi_schema is None:
        schema = get_openapi(title=app.title, version=app.version, routes=app.routes)
        # The framework adds a 422 reply of its own to an operation with a parameter.
        # The operations that reply 422 declare it themselves, with the schema `Error`.
        for path in schema.get("paths", {}).values():
            for operation in path.values():
                reply = operation.get("responses", {}).get("422")
                if reply and "HTTPValidationError" in json.dumps(reply):
                    del operation["responses"]["422"]
        for name in ("HTTPValidationError", "ValidationError"):
            schema.get("components", {}).get("schemas", {}).pop(name, None)
        app.openapi_schema = schema
    return app.openapi_schema


def create_app() -> FastAPI:
    app = FastAPI(
        title="Analyst Insights AI",
        version=__version__,
        lifespan=_lifespan,
        openapi_url=None,  # no route serves the description, and none serves a page of it
        docs_url=None,
        redoc_url=None,
    )
    app.openapi = lambda: _description(app)  # type: ignore[method-assign]
    # The access log of the server prints the query string of every request.
    logging.getLogger("uvicorn.access").disabled = True
    # The layer that is added last is the outermost: a compressed reply passes the envelope too.
    app.add_middleware(CompressedJson)
    app.add_middleware(RequestEnvelope)
    errors.install(app)
    for module in (
        health,
        session,
        dev_login,
        turns,
        conversations,
        starters,
        companies,
        reports,
        coverage,
        my_list,
        brief,
        results,
        speech,
        notes,
        nav_models,
        drafts,
    ):
        app.include_router(module.router)
    # One for each application: its session manager runs only once.
    app.state.tools = mcp_server.Tools()
    app.router.routes.append(Route(mcp_server.PATH, app.state.tools, methods=None))
    # Last: the build of the front end answers every path that no route has.
    if settings.web_dist.is_dir():
        # Python reads the type of a file from the tables of the host, and the host in Azure has
        # none: a font went out as `application/octet-stream`, and compressed, which gains nothing.
        mimetypes.add_type("font/woff", ".woff")
        mimetypes.add_type("font/woff2", ".woff2")
        # These files are compressed here, and a JSON reply of the API in `CompressedJson`.
        # shortcut: a file with no hash and no version in its name is compressed at each request
        # (the page, and the texts of the report viewer: under 1 ms each), write `.gz` files at
        # the build when that time shows in the load of the server.
        files = CompressedOnce(GZipMiddleware(StaticFiles(directory=settings.web_dist, html=True)))
        app.mount("/", files, name="web")
    return app


app = create_app()
