"""Builds the application and chooses the adapters.

This module and `app/adapters/` are the only places that name an adapter
(decision D-03). Run on the fakes: `./run_fakes.sh`.
"""

import json
import logging
import sys
import traceback
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi
from fastapi.staticfiles import StaticFiles
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app import __version__, clock, prompts, texts
from app.adapters.fake_files import MemoryFileStore
from app.adapters.fake_models import FakeModels
from app.adapters.fake_parser import FakeParser
from app.adapters.fake_search import FakeSearch
from app.adapters.local_files import LocalFolderFileStore
from app.api import (
    companies,
    conversations,
    coverage,
    dev_login,
    errors,
    health,
    my_list,
    reports,
    session,
    starters,
    turns,
)
from app.auth import guards
from app.loading import load
from app.log import configure, log
from app.policy import snapshot
from app.ports import Ports, set_ports
from app.records import store
from app.settings import settings
from contracts.ports import FileStore, Models, Parser, Search

_ROOT = Path(__file__).resolve().parents[1]

# Adapter name to its builder, for each interface. A later adapter is added here.
_FILES: dict[str, Callable[[], FileStore]] = {
    "local": lambda: LocalFolderFileStore(settings.store_root),
    "fake": lambda: MemoryFileStore(),
}
_PARSERS: dict[str, Callable[[], Parser]] = {
    "fake": lambda: FakeParser(settings.fixtures_dir / "parsed"),
}
_SEARCHES: dict[str, Callable[[], Search]] = {
    "fake": lambda: FakeSearch(),
}
_MODELS: dict[str, Callable[[], Models]] = {
    "fake": lambda: FakeModels(settings.fixtures_dir / "models"),
}


def build_ports() -> Ports:
    """The adapters that `settings.adapters` names."""
    names = settings.adapters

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
        adapters=dict(names),
    )


def _place(filename: str) -> str:
    """A file of a stack with no folder of the machine: `app/...` or the path in its package."""
    for marker in ("/site-packages/", f"{_ROOT}/"):
        if marker in filename:
            return filename.split(marker, 1)[1]
    return Path(filename).name


# The largest valid body is a question of 2,000 characters.
_MAX_BODY_BYTES = 64 * 1024


async def _read_body(scope: Scope, receive: Receive) -> bytes | None:
    """The whole body of the request. None when it is over the limit: it is then not read on."""
    declared = dict(scope["headers"]).get(b"content-length", b"0")
    if declared.isdigit() and int(declared) > _MAX_BODY_BYTES:
        return None
    body = b""
    while True:
        message = await receive()
        if message["type"] != "http.request":
            return body
        body += bytes(message.get("body", b""))
        if len(body) > _MAX_BODY_BYTES:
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
                await reply(413, "invalid_request")
            else:
                await self.app(scope, _replay(body, receive), send_with_headers)
        except Exception as fault:
            # The class and the places of the stack: no message and no value of a variable.
            stack = [
                f"{_place(frame.filename)}:{frame.lineno} {frame.name}"
                for frame in traceback.extract_tb(fault.__traceback__)
            ]
            log(
                "error",
                level=logging.ERROR,
                request_id=request_id,
                error=type(fault).__name__,
                stack=stack,
            )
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
    await snapshot.startup()
    await guards.startup()
    await store.startup()
    if ports.adapters["search"] == "fake" and ports.adapters["files"] != "fake":
        # The fake index is in the memory of this process: fill it from the passage files.
        await load.run(rebuild_index=True)
    try:
        yield
    finally:
        await store.shutdown()
        await guards.shutdown()
        await snapshot.shutdown()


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
    ):
        app.include_router(module.router)
    # Last: the build of the front end answers every path that no route has.
    if settings.web_dist.is_dir():
        app.mount("/", StaticFiles(directory=settings.web_dist, html=True), name="web")
    return app


app = create_app()
