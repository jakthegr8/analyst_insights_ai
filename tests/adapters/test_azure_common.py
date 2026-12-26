"""What the Azure adapters share (docs/specs/15-azure-adapters.md). No test here calls a service."""

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from azure.core.credentials import AccessToken
from azure.core.exceptions import (
    ClientAuthenticationError,
    HttpResponseError,
    ServiceRequestError,
    ServiceResponseTimeoutError,
)
from azure.core.pipeline.transport import AioHttpTransport

from app.adapters import _azure
from app.adapters._azure import AiRest, Transport, unavailable
from contracts.ports import Unavailable


async def test_the_token_goes_to_no_other_host() -> None:
    rest = AiRest("https://resource.example")
    for path in ("https://other.example/route", "route", "http://resource.example/route"):
        with pytest.raises(ValueError):
            await rest.call("GET", path)
    await rest.aclose()


async def test_an_idle_connection_to_the_rest_routes_stays_open_for_60_seconds() -> None:
    """Scenario: An idle connection."""
    rest = AiRest("https://resource.example")
    transport = rest._client._pipeline._transport
    assert isinstance(transport, Transport)
    await transport.open()  # the session is made at the first call
    session = transport.session
    assert session is not None and session.connector is not None
    connector = session.connector
    assert connector._keepalive_timeout == 60
    # But for the idle time, the session is the one that the library makes for itself.
    usual = AioHttpTransport()
    await usual.open()
    assert type(connector) is type(usual.session.connector)
    assert type(session.cookie_jar) is type(usual.session.cookie_jar)
    assert session.trust_env == usual.session.trust_env
    assert session.auto_decompress == usual.session.auto_decompress
    await usual.close()
    await rest.aclose()
    assert connector.closed and transport.session is None
    with pytest.raises(ValueError):  # as the transport of the library: closed is closed
        await transport.open()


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


def test_a_price_with_a_cached_value(monkeypatch: pytest.MonkeyPatch) -> None:
    """Scenario: A price with a cached value."""
    from app import main
    from app.adapters import azure_models
    from app.settings import settings

    adapters = {**settings.adapters, "files": "fake", "models": "azure"}
    monkeypatch.setattr(settings, "adapters", adapters)
    monkeypatch.setattr(settings, "azure_deployments", {"writer": "chat-small"})
    monkeypatch.setattr(settings, "azure_ai_url", "https://resource.example")
    # The adapter is not built: the start comes to it only when the prices passed.
    monkeypatch.setattr(azure_models, "AzureModels", lambda url, deployments: deployments)
    price = {"input": 4e-07, "output": 1.6e-06}
    for prices in ({"chat-small": price}, {"chat-small": price | {"cached_input": 1e-07}}):
        monkeypatch.setattr(settings, "model_prices_usd_per_token", prices)
        built: Any = main.build_ports().models
        assert built == {"writer": "chat-small"}


def test_the_parser_on_a_resource_of_its_own(monkeypatch: pytest.MonkeyPatch) -> None:
    """Scenario: The parser and the models in two regions."""
    from app import main
    from app.adapters import azure_parser
    from app.settings import settings

    monkeypatch.setattr(settings, "adapters", {**settings.adapters, "parser": "azure"})
    monkeypatch.setattr(settings, "azure_ai_url", "https://models.example")
    monkeypatch.setattr(azure_parser, "ContentUnderstandingParser", lambda url: url)
    for own, used in (("", "https://models.example"), ("https://parser.example",) * 2):
        monkeypatch.setattr(settings, "azure_parser_url", own)
        built: Any = main.build_ports().parser
        assert built == used
    monkeypatch.setattr(settings, "azure_parser_url", "http://parser.example")
    with pytest.raises(RuntimeError, match="azure_parser_url must start with https"):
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


class _SignIn:
    """A sign-in that needs no service."""

    async def get_token(self, *scopes: str, **options: Any) -> AccessToken:
        return AccessToken("sample-token", 2**40)


async def test_a_connection_that_the_service_ended(monkeypatch: pytest.MonkeyPatch) -> None:
    """Scenario: A connection that the service ended."""
    monkeypatch.setattr(_azure, "credential", _SignIn)
    rest = AiRest("https://resource.example")
    faults: list[Exception | _Answer] = []
    sent: list[str] = []

    async def send(request: Any, **options: Any) -> _Answer:
        sent.append(request.method)
        step = faults.pop(0) if faults else _Answer(200)
        if isinstance(step, Exception):
            raise step
        return step

    monkeypatch.setattr(rest._client._pipeline._transport, "send", send)
    # A POST that only reads goes out once more.
    faults[:] = [ServiceRequestError("ended")]
    assert (await rest.call("POST", "/route", json={}, reads=True)).status == 200
    assert len(sent) == 2
    # Any other POST does not: the first one may have arrived.
    faults[:] = [ServiceRequestError("ended")]
    with pytest.raises(Unavailable):
        await rest.call("POST", "/route", json={})
    assert len(sent) == 3
    # No reply in time: a question waits for its timeout once.
    faults[:] = [ServiceResponseTimeoutError("late")]
    with pytest.raises(Unavailable):
        await rest.call("POST", "/route", json={}, reads=True)
    assert len(sent) == 4
    # Once more, and not three times: a service that takes no connection ends the call sooner.
    faults[:] = [ServiceRequestError("ended")] * 3
    with pytest.raises(Unavailable):
        await rest.call("POST", "/route", json={}, reads=True)
    assert len(sent) == 6
    # After a reply of 502 it goes out again, as a GET does. Any other POST does not.
    faults[:] = [_Answer(502)]
    assert (await rest.call("POST", "/route", json={}, reads=True)).status == 200
    assert len(sent) == 8
    faults[:] = [_Answer(502)]
    with pytest.raises(Unavailable):
        await rest.call("POST", "/route", json={})
    assert len(sent) == 9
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
