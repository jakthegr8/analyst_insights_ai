"""Fixtures of session S2: a file store in memory, accounts in it, and a browser."""

import asyncio
import hashlib
import json
import secrets
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient

import app.main
from app import clock
from app.auth import accounts, sessions
from app.auth.guards import XSRF_COOKIE, XSRF_HEADER
from app.cli import accounts as tool
from app.models.input import Account
from app.ports import Ports, set_ports
from contracts.ports import Area, FileChanged, FileExists, FileInfo, FileMissing, Unavailable

Rows = list[dict[str, Any]]
Events = list[tuple[str, dict[str, Any]]]


class Store:
    """The smallest `FileStore`. `fail` names an area whose writes fail.

    It counts the reads of the accounts file. While `down` is set, each of them fails.
    """

    def __init__(self) -> None:
        self.files: dict[tuple[str, str], bytes] = {}
        self.fail: str | None = None
        self.account_reads = 0
        self.down = False

    def _info(self, area: Area, path: str) -> FileInfo:
        data = self.files[area, path]
        return FileInfo(
            area, path, len(data), hashlib.sha256(data).hexdigest(), clock.to_text(clock.now())
        )

    async def get(self, area: Area, path: str) -> bytes:
        await asyncio.sleep(0)
        if (area, path) == ("facts", accounts.ACCOUNTS_PATH):
            self.account_reads += 1
            if self.down:
                raise Unavailable(path)
        if (area, path) not in self.files:
            raise FileMissing(path)
        return self.files[area, path]

    async def delete(self, area: Area, path: str) -> None:
        self.files.pop((area, path), None)

    async def put(
        self,
        area: Area,
        path: str,
        data: bytes,
        *,
        overwrite: bool = False,
        if_match: str | None = None,
    ) -> FileInfo:
        if self.fail == area:
            raise Unavailable(path)
        if (area, path) in self.files and not overwrite:
            raise FileExists(path)
        if if_match is not None and (
            (area, path) not in self.files or self._info(area, path).etag != if_match
        ):
            raise FileChanged(path)
        self.files[area, path] = data
        return self._info(area, path)

    async def stat(self, area: Area, path: str) -> FileInfo | None:
        return self._info(area, path) if (area, path) in self.files else None

    async def list(self, area: Area, prefix: str = "") -> list[FileInfo]:
        return [self._info(area, p) for a, p in sorted(self.files) if a == area]

    # --- what a test looks at ---

    def account(self, sign_in_name: str) -> dict[str, Any]:
        found: dict[str, Any]
        (found,) = [a for a in self.accounts() if a["sign_in_name"] == sign_in_name]
        return found

    def accounts(self) -> Rows:
        content = self.files.get(("facts", accounts.ACCOUNTS_PATH), b'{"accounts": []}')
        found: Rows = json.loads(content)["accounts"]
        return found

    def add(self, sign_in_name: str, password_hash: str, **values: Any) -> None:
        row = Account.model_validate(
            {
                "user_key": f"u_{secrets.token_hex(6)}",
                "sign_in_name": sign_in_name,
                "password_hash": password_hash,
                "role": "analyst",
                "side": "sell",
                "analyst_key": None,
                "status": "active",
                "must_change_password": False,
                "failed_sign_ins": 0,
                "locked_until": None,
                "creator_id": "fixture",
                "created_at": "2025-09-01T00:00:00Z",
                "last_sign_in_at": None,
                **values,
            }
        ).as_json()
        content = json.dumps({"accounts": [*self.accounts(), row]}).encode()
        self.files["facts", accounts.ACCOUNTS_PATH] = content

    def events(self) -> Events:
        return [
            (path, json.loads(data))
            for (area, path), data in self.files.items()
            if area == "records"
        ]


@pytest.fixture
def store(ports: Ports, monkeypatch: pytest.MonkeyPatch) -> Iterator[Store]:
    """The store in use by the application, by the tool and by a direct call."""
    held = Store()
    in_use = Ports(held, ports.parser, ports.search, ports.models, ports.adapters)
    set_ports(in_use)
    monkeypatch.setattr(app.main, "build_ports", lambda: in_use)
    monkeypatch.setattr(tool, "build_ports", lambda: in_use)
    # The handler of `configure` would keep the output of one test. The tests use `log_lines`.
    monkeypatch.setattr(app.main, "configure", lambda *_: None)
    monkeypatch.setattr(tool, "configure", lambda: None)
    monkeypatch.setattr(accounts, "_write_lock", asyncio.Lock())  # one event loop per test
    sessions._sessions.clear()
    sessions._tries.clear()
    # Every test starts at the same moment: a read of an earlier test would hide the first one.
    sessions._read_at = None
    held.files["facts", "analysts.jsonl"] = b'{"analyst_key": "an_01", "name": "Analyst A"}\n'
    yield held


@pytest.fixture(scope="session")
def password() -> str:
    """A random password, made for this run."""
    return secrets.token_urlsafe(16)


@pytest.fixture(scope="session")
def password_hash(password: str) -> str:
    return PasswordHasher().hash(password)


@pytest.fixture
def p01(store: Store, password_hash: str) -> Store:
    """The store with the active account `p01`, whose password is `password`."""
    store.add("p01", password_hash, analyst_key="an_01")
    return store


class Browser(TestClient):
    """A client that keeps its cookies and copies the XSRF cookie into the header."""

    def send_xsrf(self) -> dict[str, str]:
        return {XSRF_HEADER: self.cookies.get(XSRF_COOKIE) or ""}

    def sign_in(self, name: str, password: str) -> Any:
        self.get("/api/session")
        return self.post(
            "/api/session",
            json={"sign_in_name": name, "password": password},
            headers=self.send_xsrf(),
        )


@pytest.fixture
def new_browser(store: Store) -> Iterator[Callable[[], Browser]]:
    """Browsers of one running application. The first one starts and stops it."""
    application = app.main.create_app()

    def new() -> Browser:
        return Browser(application, "https://testserver", raise_server_exceptions=False)

    with new() as first:
        waiting = [first]
        yield lambda: waiting.pop() if waiting else new()


@pytest.fixture
def browser(new_browser: Callable[[], Browser]) -> Browser:
    return new_browser()
