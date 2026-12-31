"""The speech adapter on Azure Speech (docs/specs/15-azure-adapters.md). No test calls it."""

import asyncio
import json
from typing import Any

import pytest

from app.adapters import azure_speech
from app.adapters._azure import Reply
from app.adapters.azure_speech import AzureSpeech
from contracts.ports import Heard, SpokenPart, Transcript, Unavailable


def serve(monkeypatch: pytest.MonkeyPatch, reply: Reply) -> tuple[AzureSpeech, list[Any]]:
    speech = AzureSpeech("https://speech.example", "en-CA-ClaraNeural")
    calls: list[Any] = []

    async def call(method: str, path: str, **options: Any) -> Reply:
        calls.append((method, path, options))
        return reply

    monkeypatch.setattr(speech._rest, "call", call)
    return speech, calls


async def test_a_text_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    """Scenario: A text is read. A mark of the text stays text: it is no command to the voice."""
    speech, calls = serve(monkeypatch, Reply(200, {}, None, b"mp3"))
    assert await speech.say('R&D <break time="9s"/> rose') == b"mp3"
    ((method, path, options),) = calls
    assert (method, path) == ("POST", "/tts/cognitiveservices/v1")
    ssml = options["content"].decode()
    assert 'xml:lang="en-CA"' in ssml and '<voice name="en-CA-ClaraNeural">' in ssml
    assert "R&amp;D &lt;break" in ssml and "<break" not in ssml
    assert options["headers"] == {"X-Microsoft-OutputFormat": "audio-24khz-48kbitrate-mono-mp3"}


async def test_a_recording_is_written_down(monkeypatch: pytest.MonkeyPatch) -> None:
    """Scenario: A recording is written down."""
    body = {"durationMilliseconds": 4400, "combinedPhrases": [{"text": "Rating on ZZRL?"}]}
    speech, calls = serve(monkeypatch, Reply(200, {}, body, b""))
    assert await speech.hear(b"\x00sound\r\n", ["ZZRL"]) == Heard("Rating on ZZRL?", 4.4)
    options = calls[0][2]
    edge = options["content_type"].partition("boundary=")[2]
    _, first, second, end = options["content"].split(b"--" + edge.encode())
    definition = json.loads(first.partition(b"\r\n\r\n")[2])
    assert definition == {"locales": ["en-CA"], "phraseList": {"phrases": ["ZZRL"]}}
    assert second.partition(b"\r\n\r\n")[2] == b"\x00sound\r\n\r\n"
    assert end == b"--\r\n"

    silent = Reply(200, {}, {"durationMilliseconds": 900, "combinedPhrases": [{"text": ""}]}, b"")
    assert await serve(monkeypatch, silent)[0].hear(b"x") == Heard("", 0.9)


async def test_the_speakers_of_a_recording(monkeypatch: pytest.MonkeyPatch) -> None:
    """The parts come in the order of the time, and the speakers count from 1."""

    def phrase(start: int, text: str, speaker: int) -> dict[str, Any]:
        return {
            "offsetMilliseconds": start,
            "durationMilliseconds": 500,
            "text": text,
            "speaker": speaker,
        }

    phrases = [phrase(2000, "Yes.", 5), phrase(1000, "Is it?", 2), phrase(3000, " ", 7)]
    body = {"durationMilliseconds": 4400, "phrases": phrases}
    speech, calls = serve(monkeypatch, Reply(200, {}, body, b""))
    heard = await speech.transcribe(b"sound", ["ZZRL"])
    assert heard == Transcript(
        (SpokenPart(1, 1.5, 1, "Is it?"), SpokenPart(2, 2.5, 2, "Yes.")), 4.4
    )
    options = calls[0][2]
    assert b'"diarization": {"enabled": true, "maxSpeakers": 10}' in options["content"]
    assert not options["reads"]  # a second try would pay for the hour twice

    unknown = Reply(200, {}, {"durationMilliseconds": 1}, b"")
    with pytest.raises(Unavailable):
        await serve(monkeypatch, unknown)[0].transcribe(b"x")


WAV = b"RIFF" + bytes(64_000 - 4)
SAID = {"RecognitionStatus": "Success", "DisplayText": "Rating on ZZRL?"}


@pytest.mark.parametrize("first", ["slow", "refused", "status"])
async def test_the_first_call_after_hours(monkeypatch: pytest.MonkeyPatch, first: str) -> None:
    """Scenario: Fast transcription does not answer in time. Its sound goes to real-time
    recognition, and the user says nothing again."""
    monkeypatch.setattr(azure_speech, "FAST_S", 0.01)
    speech = AzureSpeech("https://speech.example", "en-CA-ClaraNeural")
    calls: list[Any] = []
    said: dict[str, Any] = SAID

    async def call(method: str, path: str, **options: Any) -> Reply:
        calls.append((path, options))
        if path.startswith("/stt/"):
            return Reply(200, {}, said, b"")
        if first == "slow":
            await asyncio.sleep(5)
        if first == "refused":
            raise Unavailable
        return Reply(400, {}, {}, b"")

    monkeypatch.setattr(speech._rest, "call", call)
    assert await speech.hear(WAV, ["ZZRL"]) == Heard("Rating on ZZRL?", 2.0)
    (_, (path, options)) = calls
    assert path == "/stt/speech/recognition/conversation/cognitiveservices/v1"
    assert (options["content"], options["content_type"]) == (WAV, "audio/wav")
    assert options["params"] == {"language": "en-CA"}

    said = {"RecognitionStatus": "NoMatch"}
    assert (await speech.hear(WAV)).text == ""
    said = {"RecognitionStatus": "Error"}
    with pytest.raises(Unavailable):
        await speech.hear(WAV)
    # Real-time recognition gives an empty text for WebM, which would look like silence.
    calls.clear()
    if first != "slow":
        with pytest.raises(Unavailable):
            await speech.hear(b"\x1aE\xdf\xa3webm")
        assert len(calls) == 1


async def test_a_quick_reply_needs_one_call(monkeypatch: pytest.MonkeyPatch) -> None:
    body = {"durationMilliseconds": 2000, "combinedPhrases": [{"text": "Rating on ZZRL?"}]}
    speech, calls = serve(monkeypatch, Reply(200, {}, body, b""))
    assert await speech.hear(WAV) == Heard("Rating on ZZRL?", 2.0)
    assert len(calls) == 1


@pytest.mark.parametrize("reply", [Reply(400, {}, {}, b""), Reply(200, {}, {}, b"")])
async def test_a_fault_of_the_speech_service(monkeypatch: pytest.MonkeyPatch, reply: Reply) -> None:
    speech, _ = serve(monkeypatch, reply)
    with pytest.raises(Unavailable):
        await speech.hear(b"x")
