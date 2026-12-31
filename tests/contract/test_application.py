"""The skeleton: the application starts on the fakes and replies as the contract says."""

import gzip
import json
import logging
import mimetypes
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.types import Message, Receive, Scope, Send

from app import texts
from app.auth.guards import require_user
from app.main import CompressedJson, CompressedOnce, build_ports, create_app
from app.ports import ports
from app.settings import settings
from tests.contract.schemas import check_api


def test_the_health_check_replies_without_a_sign_in(client: TestClient) -> None:
    reply = client.get("/healthz")
    assert reply.status_code == 200
    # The store of this client is empty. With no list files the snapshot is stale.
    assert reply.json() == {"status": "degraded"}


def test_the_access_log_of_the_server_is_off() -> None:
    create_app()
    assert logging.getLogger("uvicorn.access").disabled


def test_every_reply_carries_the_safe_headers(client: TestClient) -> None:
    for path in ("/healthz", "/api/no-such-path", "/api/session"):
        reply = client.get(path)
        assert reply.headers["x-content-type-options"] == "nosniff", path
        assert reply.headers["referrer-policy"] == "no-referrer", path
        assert reply.headers["content-security-policy"] == settings.content_security_policy, path
        assert reply.headers["cache-control"] == "no-store", path
        assert len(reply.headers["x-request-id"]) == 32, path


def test_an_inline_script() -> None:
    """Scenario: An inline script: the policy lets the browser run none."""
    script = next(
        part for part in settings.content_security_policy.split(";") if "script-src" in part
    )
    assert "'unsafe-inline'" not in script
    assert "'unsafe-eval'" not in script


def test_an_unknown_path_replies_not_found(client: TestClient) -> None:
    for method, path in (("GET", "/api/no-such-path"), ("PATCH", "/healthz")):
        reply = client.request(method, path)
        assert reply.status_code == 404, path
        check_api("Error", reply.json())
        assert reply.json()["error"] == {
            "code": "not_found",
            "message": texts.ERROR_MESSAGES["not_found"],
        }


def test_a_request_that_is_not_valid_names_nothing_where_the_contract_has_no_422(
    client: TestClient,
) -> None:
    # `devLogin` has no 422 in the contract: without `as` the reply is as for an unknown path.
    reply = client.get("/dev/login")
    assert reply.status_code == 404
    assert reply.json()["error"]["code"] == "not_found"


def test_a_request_that_is_not_valid_replies_invalid_request(client: TestClient) -> None:
    reply = client.post("/api/session", json={"sign_in_name": "", "password": "x", "more": 1})
    assert reply.status_code == 422
    check_api("Error", reply.json())
    assert reply.json()["error"] == {
        "code": "invalid_request",
        "message": texts.ERROR_MESSAGES["invalid_request"],
    }


def test_a_body_that_is_too_large(client: TestClient) -> None:
    """Scenario: A body that is too large (docs/specs/03-accounts-and-sessions.md)."""
    json_body = {"content-type": "application/json"}
    reply = client.post("/api/turns", content=b"x" * (1024 * 1024), headers=json_body)
    assert reply.status_code == 413
    check_api("Error", reply.json())
    assert reply.json()["error"]["code"] == "invalid_request"

    # A body with no declared length is counted as it arrives.
    pieces = (b"x" * 40_000 for _ in range(2))
    assert client.post("/api/turns", content=pieces, headers=json_body).status_code == 413
    # A body under the limit reaches its route.
    small = client.post("/api/session", json={"sign_in_name": "", "password": "x", "more": 1})
    assert small.status_code == 422


def test_an_error_reply_of_the_api_is_not_compressed(client: TestClient) -> None:
    """A reply under 1,000 bytes goes out as it is: an error keeps its form and its headers."""
    wants = {"Accept-Encoding": "gzip"}
    for reply, status, code in (
        (client.get("/api/session", headers=wants), 401, "not_signed_in"),
        (client.get("/api/no-such-path", headers=wants), 404, "not_found"),
        (client.post("/api/session", json={}, headers=wants), 422, "invalid_request"),
    ):
        assert reply.status_code == status
        check_api("Error", reply.json())
        assert reply.json()["error"] == {"code": code, "message": texts.ERROR_MESSAGES[code]}
        assert "content-encoding" not in reply.headers
        assert reply.headers["content-length"] == str(len(reply.content))
        assert reply.headers["cache-control"] == "no-store"
        assert len(reply.headers["x-request-id"]) == 32


def test_an_unexpected_fault(client: TestClient, log_lines: list[dict[str, Any]]) -> None:
    """Scenario: An unexpected fault (docs/specs/03-accounts-and-sessions.md)."""

    def fault() -> None:
        raise RuntimeError("private words of a fault")

    # The guard is replaced by code that raises an error that no code handles.
    application = client.app
    assert isinstance(application, FastAPI)
    application.dependency_overrides[require_user] = fault
    reply = client.get("/api/companies", params={"q": "private words of a question"})
    assert reply.status_code == 500
    check_api("Error", reply.json())
    assert reply.json()["error"] == {
        "code": "service_problem",
        "message": texts.ERROR_MESSAGES["service_problem"],
    }
    assert reply.headers["cache-control"] == "no-store"
    (error,) = [line for line in log_lines if line["event"] == "error"]
    assert error["request_id"] == reply.headers["x-request-id"]
    assert error["error"] == "RuntimeError"
    assert error["stack"][-1].startswith("tests/contract/test_application.py:")
    assert not any(place.startswith("/") for place in error["stack"])
    assert "private words" not in str(log_lines)


def test_the_request_line_holds_the_route_and_no_query(
    client: TestClient, log_lines: list[dict[str, Any]]
) -> None:
    reply = client.get("/api/reports/RPT000123", params={"q": "private words"})
    (line,) = [line for line in log_lines if line["event"] == "request"]
    assert line == {
        "level": "info",
        "event": "request",
        "request_id": reply.headers["x-request-id"],
        "method": "GET",
        "route": "/api/reports/{document_id}",
        "status": 401,
        "duration_ms": 0,
        "user_key": None,
    }


def test_the_adapters_are_chosen_in_one_place(
    log_lines: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scenario: The adapters are chosen in one place. The `start` line names them."""
    monkeypatch.setattr(settings, "adapters", {**settings.adapters, "files": "fake"})
    with TestClient(create_app()):
        assert ports().adapters == {"speech": "none", **settings.adapters}
    (line,) = [line for line in log_lines if line["event"] == "start"]
    assert set(line) == {"level", "event", "app", "loader", "prompts", "adapters"}
    assert line["adapters"] == {
        "speech": "none",
        "files": "fake",
        "parser": "fake",
        "search": "fake",
        "models": "fake",
    }


def test_an_adapter_that_does_not_exist_stops_the_start(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "adapters", {**settings.adapters, "search": "no-such-adapter"})
    with pytest.raises(RuntimeError, match="no-such-adapter"):
        build_ports()


# A built file of code. It is longer than one part of a file reply, as the real ones are.
CODE = b"const sentence = 'The answer shows here.';\n" * 5000


@pytest.fixture
def built(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """The application with a build of the front end: the page, the icon, one file of code,
    one font, and two files of the report viewer: its code has its version in the name."""
    (tmp_path / "index.html").write_text("<!doctype html><title>shell</title>")
    (tmp_path / "favicon.svg").write_text("<svg/>")
    (tmp_path / "main-ABCD1234.js").write_bytes(CODE)
    for name in ("media/font-ABCD1234.woff2", "assets/viewer-ABCD1234.mjs"):
        (tmp_path / name).parent.mkdir()
        (tmp_path / name).write_bytes(CODE)  # long enough to be compressed, if its type allows it
    (tmp_path / "assets/viewer-6.5.1538.min.mjs").write_bytes(CODE)
    # A host with no table of types, as the one in Azure: Python itself does not know a font.
    mimetypes.init()
    monkeypatch.delitem(mimetypes.types_map, ".woff2", raising=False)
    monkeypatch.setattr(settings, "web_dist", tmp_path)
    monkeypatch.setattr(settings, "adapters", {**settings.adapters, "files": "fake"})
    application: FastAPI = create_app()
    with TestClient(application) as client:
        yield client


def test_the_application_serves_the_build_of_the_front_end(built: TestClient) -> None:
    page = built.get("/")
    assert page.status_code == 200
    assert "shell" in page.text
    assert page.headers["content-security-policy"] == settings.content_security_policy
    assert built.get("/healthz").status_code == 200
    missing = built.get("/no-such-file.js")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"


def test_a_file_of_the_front_end_is_sent_compressed(built: TestClient) -> None:
    with built.stream("GET", "/main-ABCD1234.js", headers={"Accept-Encoding": "gzip"}) as reply:
        sent = b"".join(reply.iter_raw())  # the bytes as the server sent them
    assert reply.headers["content-encoding"] == "gzip"
    assert reply.headers["vary"] == "Accept-Encoding"
    assert gzip.decompress(sent) == CODE
    assert len(sent) * 10 < len(CODE)

    plain = built.get("/main-ABCD1234.js", headers={"Accept-Encoding": "identity"})
    assert "content-encoding" not in plain.headers
    assert plain.content == CODE
    assert plain.headers["content-length"] == str(len(CODE))
    for either in (reply, plain):
        assert either.headers["content-security-policy"] == settings.content_security_policy
        assert either.headers["x-content-type-options"] == "nosniff"
    # The page of this build is under 500 bytes: it goes out as it is.
    assert "content-encoding" not in built.get("/").headers
    # A font is compressed already: it goes out as it is. The server names its type itself.
    font = built.get("/media/font-ABCD1234.woff2", headers={"Accept-Encoding": "gzip"})
    assert font.headers["content-type"] == "font/woff2"
    assert "content-encoding" not in font.headers
    assert font.content == CODE


def test_a_file_that_never_changes_is_compressed_once(built: TestClient, tmp_path: Path) -> None:
    wants = {"Accept-Encoding": "gzip"}
    for name in ("main-ABCD1234.js", "assets/viewer-6.5.1538.min.mjs"):
        first = built.get(f"/{name}", headers=wants)
        assert first.headers["content-encoding"] == "gzip"
        assert int(first.headers["content-length"]) * 10 < len(CODE)
        # "Did it change?" is not a matter of the kept reply: the file answers, with no body.
        same = built.get(f"/{name}", headers={**wants, "If-None-Match": first.headers["etag"]})
        assert same.status_code == 304
        # The name is never used for other content, so the kept reply goes out again: here even
        # with the file gone. Each reply has its own request identifier.
        (tmp_path / name).unlink()
        again = built.get(f"/{name}", headers=wants)
        assert again.status_code == 200
        assert again.content == CODE
        assert again.headers["content-length"] == first.headers["content-length"]
        assert again.headers["cache-control"] == "public, max-age=31536000, immutable"
        assert again.headers["x-request-id"] != first.headers["x-request-id"]
        # A browser that takes no gzip gets the file itself, and the file is gone.
        assert built.get(f"/{name}", headers={"Accept-Encoding": "identity"}).status_code == 404
    # A reply that says "not there" is not kept.
    for _ in range(2):
        assert built.get("/main-ZZZZ9999.js", headers=wants).status_code == 404
    # The page has no such name: it is read at each request.
    (tmp_path / "index.html").write_text("<!doctype html><title>next</title>" + "<p>text</p>" * 80)
    assert "next" in built.get("/", headers=wants).text


async def test_a_reply_that_was_cut_is_not_kept() -> None:
    start: Message = {"type": "http.response.start", "status": 200, "headers": []}
    part: Message = {"type": "http.response.body", "body": CODE[:1000], "more_body": True}
    # The first browser leaves in the middle of the file, the second before its first part: the
    # reply of the files ends there. The third browser stays to the end.
    replies = [[start, part], [], [start, {"type": "http.response.body", "body": CODE}]]

    async def files(scope: Scope, receive: Receive, send: Send) -> None:
        for message in replies.pop(0):
            await send(message)

    async def receive() -> Message:
        return {"type": "http.request"}

    once = CompressedOnce(files)
    scope: Scope = {
        "type": "http",
        "method": "GET",
        "path": "/main-ABCD1234.js",
        "headers": [(b"accept-encoding", b"gzip")],
    }

    async def ask() -> list[Message]:
        sent: list[Message] = []

        async def send(message: Message) -> None:
            sent.append(message)

        await once(scope, receive, send)
        return sent

    assert await ask() == [start, part]
    assert await ask() == []
    # Nothing of the two was kept. The whole reply is: the files are not asked a fourth time.
    for _ in range(2):
        assert (await ask())[1]["body"] == CODE
    assert replies == []
    # A request with no `Accept-Encoding` does not get the kept reply: the files answer it.
    scope["headers"] = []
    replies.append([start])
    assert await ask() == [start]


async def test_only_a_whole_json_reply_of_the_api_is_compressed() -> None:
    """The rule of `CompressedJson`, on the messages of a reply. With it, the scenario: The
    stream of a turn and the file of a report are not compressed."""
    body = json.dumps({"rows": ["A row of a list."] * 100}).encode()

    def start(media_type: bytes, *more: tuple[bytes, bytes]) -> Message:
        headers = [(b"content-type", media_type), *more]
        return {"type": "http.response.start", "status": 200, "headers": headers}

    def part(content: bytes, more_body: bool = False) -> Message:
        return {"type": "http.response.body", "body": content, "more_body": more_body}

    async def ask(
        reply: list[Message], path: str = "/api/coverage", accepts: bytes | None = b"gzip, deflate"
    ) -> list[list[Message]]:
        """What has left the server after each message of the reply."""
        left: list[Message] = []
        seen: list[list[Message]] = []

        async def routes(scope: Scope, receive: Receive, send: Send) -> None:
            for message in reply:
                await send(message)
                seen.append(list(left))

        async def receive() -> Message:
            return {"type": "http.request"}

        async def send(message: Message) -> None:
            left.append(message)

        headers = [(b"accept-encoding", accepts)] if accepts is not None else []
        scope: Scope = {"type": "http", "method": "GET", "path": path, "headers": headers}
        await CompressedJson(routes)(scope, receive, send)
        return seen

    # The stream of a turn is not held: each event leaves when it is written, and as it is.
    event = b"id: 1\nevent: sentence\ndata: " + body + b"\n\n"
    stream = [start(b"text/event-stream; charset=utf-8"), part(event, True), part(event, True)]
    stream.append(part(b""))
    assert await ask(stream) == [stream[:1], stream[:2], stream[:3], stream]
    # So do the file of a report, JSON that comes in parts, JSON that a layer below compressed,
    # and JSON of 999 bytes.
    for reply in (
        [start(b"application/pdf"), part(body)],
        [start(b"application/json"), part(body, True), part(b"")],
        [start(b"application/json", (b"content-encoding", b"gzip")), part(body)],
        [start(b"application/json"), part(body[:999])],
    ):
        assert (await ask(reply))[-1] == reply

    # A whole JSON reply of 1,000 bytes or more: its start waits for the body, which shows the size.
    for whole in (body, body[:1000]):
        reply = [start(b"application/json", (b"content-length", b"%d" % len(whole))), part(whole)]
        held, (head, sent) = await ask(reply)
        assert held == []
        assert gzip.decompress(sent["body"]) == whole
        assert sent["body"][4:8] == bytes(4)  # no time in the bytes: they are the same each time
        assert sorted(head["headers"]) == [
            (b"content-encoding", b"gzip"),
            (b"content-length", b"%d" % len(sent["body"])),
            (b"content-type", b"application/json"),
            (b"vary", b"Accept-Encoding"),
        ]
        # Only for a request that accepts gzip, and only under `/api/`: a file of the front end
        # has its own compression.
        assert (await ask(reply, accepts=b"identity"))[-1] == reply
        assert (await ask(reply, accepts=None))[-1] == reply  # curl sends no such header
        assert (await ask(reply, path="/assets/list.json"))[-1] == reply


def test_a_built_file_is_kept_the_page_is_not(built: TestClient) -> None:
    # The code of the report viewer has its version in the name: a new version, a new name.
    for path in (
        "/main-ABCD1234.js",
        "/media/font-ABCD1234.woff2",
        "/assets/viewer-6.5.1538.min.mjs",
    ):
        kept = built.get(path).headers["cache-control"]
        assert kept == "public, max-age=31536000, immutable", path
    # The build copies the files of the report viewer: such a name holds no hash of the content.
    for path in ("/", "/index.html", "/favicon.svg"):
        assert built.get(path).headers["cache-control"] == "no-cache", path
    small = built.get("/assets/viewer-ABCD1234.mjs").headers["cache-control"]
    assert small == "public, max-age=86400"
    # The browser asks whether the page changed: the reply has no body, and the same rule.
    page = built.get("/")
    same = built.get("/", headers={"If-None-Match": page.headers["etag"]})
    assert same.status_code == 304
    assert same.headers["cache-control"] == "no-cache"
    # A file of an older build: the browser must not keep the reply that it is not there.
    gone = built.get("/main-ZZZZ9999.js")
    assert gone.status_code == 404
    assert gone.headers["cache-control"] == "no-store"
