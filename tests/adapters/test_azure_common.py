"""What the Azure adapters share (docs/specs/15-azure-adapters.md). No test here calls a service."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from azure.core.exceptions import (
    ClientAuthenticationError,
    HttpResponseError,
    ServiceRequestError,
)

from app.adapters._azure import AiRest, unavailable
from contracts.ports import Unavailable


async def test_the_token_goes_to_no_other_host() -> None:
    rest = AiRest("https://resource.example")
    for path in ("https://other.example/route", "route", "http://resource.example/route"):
        with pytest.raises(ValueError):
            await rest.call("GET", path)
    await rest.aclose()


def test_a_fault_holds_no_detail_of_the_reply() -> None:
    """Scenario: A laptop with no Azure sign-in."""
    missing = unavailable("Search", ClientAuthenticationError("tenant 1234 said no: token abc"))
    assert "sign-in" in str(missing) and "1234" not in str(missing) and "abc" not in str(missing)
    fault = unavailable("Search", ServiceRequestError("https://host.example/secret-path"))
    assert str(fault) == "Search did not answer: ServiceRequestError"


def test_an_empty_azure_setting_stops_the_start(monkeypatch: pytest.MonkeyPatch) -> None:
    from app import main
    from app.settings import settings

    monkeypatch.setattr(settings, "adapters", {**settings.adapters, "files": "azure"})
    with pytest.raises(RuntimeError, match="azure_blob_url"):
        main.build_ports()


def test_an_azure_address_that_is_not_https_stops_the_start(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The sign-in token never goes over plain HTTP."""
    from app import main
    from app.settings import settings

    monkeypatch.setattr(settings, "adapters", {**settings.adapters, "files": "azure"})
    monkeypatch.setattr(settings, "azure_blob_url", "http://account.example")
    with pytest.raises(RuntimeError, match="azure_blob_url must start with https://"):
        main.build_ports()


def test_the_gate_on_a_laptop_with_no_azure_settings() -> None:
    """Scenario: The gate on a laptop with no Azure settings.

    Not even the settings of a shell that runs a load send a test to Azure.
    """
    code = (
        "import tests.conftest, tests.ports.conftest as ports\n"
        "from app.settings import settings\n"
        "assert 'azure' not in settings.adapters.values(), settings.adapters\n"
        "assert 'azure' not in ports.FILE_STORES and 'azure' not in ports.MODELS\n"
    )
    names = ("files", "parser", "search", "models")
    shell = {**os.environ, "AIA_ADAPTERS": json.dumps(dict.fromkeys(names, "azure"))}
    shell.pop("AIA_LIVE_AZURE", None)
    root = Path(__file__).resolve().parents[2]
    done = subprocess.run(  # noqa: S603 - the interpreter of the tests, and a fixed text
        [sys.executable, "-c", code], env=shell, cwd=root, capture_output=True, text=True
    )
    assert done.returncode == 0, done.stderr


def test_the_script_runs_twice() -> None:
    """Scenario: The script runs twice. A creation waits on a look that found nothing."""
    script = (Path(__file__).resolve().parents[2] / "infra" / "azure" / "create.sh").read_text()
    steps = re.sub(r"(\\|&&)\n\s*", r"\1 ", script).splitlines()
    creations = [step.strip() for step in steps if re.search(r"\baz\b.* create ", step)]
    assert len(creations) >= 7
    for step in creations:
        # Giving a role that is held changes nothing: it needs no look.
        assert step.startswith("missing az ") or "role assignment create" in step, step


def test_a_mistyped_option_of_the_script_creates_nothing() -> None:
    script = Path(__file__).resolve().parents[2] / "infra" / "azure" / "create.sh"
    done = subprocess.run(  # noqa: S603, S607 - a script of the repository, a fixed option
        ["bash", str(script), "--plna"], env={"PATH": "/usr/bin:/bin"}, capture_output=True
    )
    assert done.returncode == 2 and b"Unknown option" in done.stderr


def test_the_sign_in_reads_no_secret_of_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """The application holds no key: a client secret in the environment is not used."""
    from azure.identity.aio import EnvironmentCredential

    from app.adapters import _azure

    _azure.credential.cache_clear()
    try:
        chain = _azure.credential().credentials
        assert chain and not any(isinstance(one, EnvironmentCredential) for one in chain)
    finally:
        _azure.credential.cache_clear()


def test_a_deployment_with_no_price_stops_the_start(monkeypatch: pytest.MonkeyPatch) -> None:
    """Scenario: A deployment with no price."""
    from app import main
    from app.settings import settings

    monkeypatch.setattr(settings, "adapters", {**settings.adapters, "models": "azure"})
    monkeypatch.setattr(settings, "azure_deployments", {"writer": "chat-small"})
    half: list[dict[str, dict[str, float]]] = [{}, {"chat-small": {}}]
    for prices in (*half, {"chat-small": {"input": 1e-06}}):  # none, or half a price
        monkeypatch.setattr(settings, "model_prices_usd_per_token", prices)
        with pytest.raises(RuntimeError, match="'chat-small' has no price"):
            main.build_ports()


class _Answer:
    """What the HTTP library gives for a reply, as far as `AiRest.call` reads it."""

    def __init__(self, status: int, content: bytes = b"{}") -> None:
        self.status_code, self.content = status, content
        self.headers = {"Content-Type": "application/json"}

    def json(self) -> Any:
        return json.loads(self.content)


@pytest.mark.parametrize(
    "answer",
    [_Answer(500), _Answer(408), _Answer(429), _Answer(200, b"<html>gateway</html>")],
    ids=["500", "408", "429", "not JSON"],
)
async def test_a_fault_of_a_rest_route_is_unavailable(
    answer: _Answer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scenario: A service fault."""
    rest = AiRest("https://resource.example")

    async def send(request: Any, **options: Any) -> _Answer:
        return answer

    monkeypatch.setattr(rest._client, "send_request", send)
    with pytest.raises(Unavailable):
        await rest.call("POST", "/route", json={})
    await rest.aclose()


async def test_a_close_that_fails_keeps_no_other_adapter_open(
    log_lines: list[dict[str, Any]],
) -> None:
    from app import main
    from app.ports import Ports

    closed = []

    class Open:
        def __init__(self, name: str, error: Exception | None = None) -> None:
            self.name, self.error = name, error

        async def aclose(self) -> None:
            closed.append(self.name)
            if self.error:
                raise self.error

    files, parser, search, models = Open("files", OSError("no")), object(), Open("s"), Open("m")
    ports: Any = Ports(files, parser, search, models, {"files": "fake"})  # type: ignore[arg-type]
    await main.close_adapters(ports)
    assert closed == ["files", "s", "m"]
    assert [line["error"] for line in log_lines if line["event"] == "close_failed"] == ["OSError"]


def test_a_fault_writes_one_line_with_the_status(log_lines: list[dict[str, Any]]) -> None:
    error = HttpResponseError("the words of the reply")
    error.status_code = 429
    unavailable("Search", error)
    (line,) = [line for line in log_lines if line["event"] == "service_fault"]
    assert (line["service"], line["error"], line["status"]) == ("Search", "HttpResponseError", 429)
    assert "words of the reply" not in str(log_lines)
