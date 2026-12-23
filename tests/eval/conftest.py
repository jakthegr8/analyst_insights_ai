"""Fixtures of session S9: the application on the fakes behind a real port, and the runner."""

import asyncio
import json
import secrets
import shutil
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
import uvicorn

import app.main
from app import clock
from app.auth import accounts
from app.loading import load
from app.policy import snapshot
from app.ports import set_ports
from app.settings import settings
from app.turns import limits
from eval import run
from tests.conftest import FIXED_NOW

ROOT = Path(__file__).resolve().parents[2]
SCALE_FILE = ROOT / "fixtures/store/facts/ref/rating_scale.json"
SAMPLE_CASES = ROOT / "eval" / "sample_cases"
SAMPLE_REPORT = "RPT000123"


@pytest.fixture(scope="session")
def loaded(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A folder with the store of the fixtures, loaded once, and the files of the fakes.

    The fake router sends every question to path A. The canned replies of `eval/sample_models/`
    route the sample cases, and stand before those of `fixtures/models/`.
    """
    folder = tmp_path_factory.mktemp("eval")
    shutil.copytree(ROOT / "fixtures/store", folder / "store")
    shutil.copytree(ROOT / "fixtures/models", folder / "fixtures/models")
    shutil.copytree(ROOT / "fixtures/parsed", folder / "fixtures/parsed")
    for canned in (ROOT / "eval/sample_models").glob("*.jsonl"):
        target = folder / "fixtures/models" / canned.name
        before = target.read_text() if target.exists() else ""
        target.write_text(canned.read_text() + before)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(settings, "store_root", folder / "store")
        patch.setattr(settings, "fixtures_dir", folder / "fixtures")
        clock.replace(lambda: FIXED_NOW)
        set_ports(app.main.build_ports())

        async def fill() -> None:
            await snapshot.startup()
            await load.run()
            await snapshot.shutdown()

        asyncio.run(fill())
        set_ports(None)
        clock.replace(None)
    return folder


@pytest.fixture
def base_url(loaded: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """The address of the running application, on its own copy of the store."""
    shutil.copytree(loaded / "store", tmp_path / "store")
    monkeypatch.setattr(settings, "store_root", tmp_path / "store")
    monkeypatch.setattr(settings, "fixtures_dir", loaded / "fixtures")
    monkeypatch.setattr(settings, "turns_per_minute", 1000)  # the clock of a test stands still
    monkeypatch.setattr(app.main, "configure", lambda *_: None)  # the console is that of the runner
    limits.reset()
    server = uvicorn.Server(
        uvicorn.Config(app.main.create_app(), host="127.0.0.1", port=0, log_config=None)
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        assert thread.is_alive(), "the application did not start"
        time.sleep(0.01)
    yield f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    server.should_exit = True
    thread.join(timeout=10)
    limits.reset()
    set_ports(None)


@pytest.fixture
def password(tmp_path: Path, base_url: str) -> str:
    """A random password of this run for the account p01."""
    password = secrets.token_urlsafe(16)
    file = tmp_path / "store/facts/identity/accounts.json"
    content = json.loads(file.read_text())
    account = next(one for one in content["accounts"] if one["sign_in_name"] == "p01")
    account["password_hash"] = asyncio.run(accounts.hash_password(password))
    file.write_text(json.dumps(content))
    return password


def case(id_: str = "smp-a", **values: Any) -> dict[str, Any]:
    """A case that passes on the fakes: one number of the economics report."""
    return {
        "id": id_,
        "category": "economics",
        "personas": ["P01"],
        "question": "Which policy rate does the central bank hold?",
        "expected": {"value": 4.25, "unit": "%"},
        "must_not": [],
        "grading": "numeric",
        "needs": ["report"],
        "document_id": "RPT000601",
        **values,
    }


@dataclass
class Run:
    code: int
    out: Path

    @property
    def results(self) -> list[dict[str, Any]]:
        return [json.loads(line) for line in (self.out / "results.jsonl").read_text().splitlines()]

    @property
    def summary(self) -> dict[str, Any]:
        summary: dict[str, Any] = json.loads((self.out / "summary.json").read_text())
        return summary


Runner = Callable[..., Run]


@pytest.fixture
def runner(tmp_path: Path) -> Runner:
    """Writes the cases to a folder and runs the tool on them, as its command line does."""
    runs = 0

    def start(base_url: str, cases: list[dict[str, Any]] | Path, *options: str) -> Run:
        nonlocal runs
        runs += 1
        folder = cases if isinstance(cases, Path) else tmp_path / f"cases{runs}"
        if isinstance(cases, list):
            folder.mkdir()
            (folder / "a.jsonl").write_text("".join(json.dumps(row) + "\n" for row in cases))
        out = tmp_path / f"out{runs}"
        required = ["--cases", folder, "--base-url", base_url, "--out", out]
        arguments = [*map(str, required), "--rating-scale", str(SCALE_FILE), *options]
        return Run(run.main(arguments), out)

    return start
