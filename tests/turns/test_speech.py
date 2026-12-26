"""The speech routes (docs/specs/09-web-ui.md, "A question can be spoken, ...")."""

from collections.abc import Sequence
from dataclasses import replace
from typing import Any

import pytest

from app.adapters.fake_speech import HEARD, FakeSpeech
from app.ports import ports, set_ports
from app.settings import settings
from app.turns import limits
from contracts.ports import Heard, Unavailable
from tests.contract.schemas import check_api

SOUND = {"content-type": "audio/webm;codecs=opus"}


def use(speech: Any) -> None:
    set_ports(replace(ports(), speech=speech))


def test_the_server_reads_and_writes_down(web: Any) -> None:
    """Scenario: The voice of the server. Also: The server writes the question down."""
    use(FakeSpeech())
    reply = web.post("/api/speech", json={"text": "x" * 5000})
    assert (reply.status_code, reply.headers["content-type"]) == (200, "audio/mpeg")
    assert reply.content[:4] == b"RIFF" and reply.headers["cache-control"] == "no-store"
    assert limits.spent_today() == pytest.approx(5000 * 15 / 1_000_000)

    reply = web.post("/api/speech/transcription", content=b"x" * 900_000, headers=SOUND)
    assert reply.json() == {"text": HEARD}
    check_api("Transcription", reply.json())
    assert limits.spent_today() == pytest.approx(0.075 + 3 * 0.36 / 3600)


def test_the_recogniser_expects_the_names_of_the_companies(web: Any) -> None:
    expected: list[str] = []

    class Listens(FakeSpeech):
        async def hear(self, audio: bytes, phrases: Sequence[str] = ()) -> Heard:
            expected.extend(phrases)
            return await super().hear(audio, phrases)

    use(Listens())
    web.post("/api/speech/transcription", content=b"x", headers=SOUND)
    assert "ZZRL" in expected and "Sample Rail Co." in expected


def test_a_body_that_the_speech_routes_refuse(web: Any) -> None:
    use(FakeSpeech())
    for body in ({"text": ""}, {"text": "x" * 5001}, {}):
        assert web.post("/api/speech", json=body).status_code == 422
    path = "/api/speech/transcription"
    assert web.post(path, content=b"", headers=SOUND).status_code == 422
    assert web.post(path, content=b"x" * (1024 * 1024 + 1), headers=SOUND).status_code == 413


def test_the_server_has_no_speech_service(web: Any) -> None:
    """Scenario: The server has no speech service, or it does not answer."""
    assert web.post("/api/speech", json={"text": "x"}).status_code == 404

    class Fails(FakeSpeech):
        async def say(self, text: str) -> bytes:
            raise Unavailable

    use(Fails())
    reply = web.post("/api/speech", json={"text": "x"})
    assert (reply.status_code, reply.json()["error"]["code"]) == (503, "service_problem")
    assert limits.spent_today() == 0


def test_the_limits_of_speech(web: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Scenario: The limits of speech."""
    use(FakeSpeech())
    codes = [web.post("/api/speech", json={"text": "x"}).status_code for _ in range(31)]
    assert codes == [200] * 30 + [429]
    limits.reset()
    monkeypatch.setattr(settings, "cost_cap_usd_per_day", 0.0)
    reply = web.post("/api/speech", json={"text": "x"})
    assert reply.status_code == 429 and int(reply.headers["retry-after"]) > 60
