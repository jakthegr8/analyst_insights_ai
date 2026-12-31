"""Speech on Azure Speech, a service of the Foundry resource.

Text to speech in real time, fast transcription, and real-time recognition behind it.
Rules: docs/specs/15-azure-adapters.md.
"""

import asyncio
import json
import uuid
from collections.abc import Sequence
from typing import Any
from xml.sax.saxutils import escape, quoteattr

from app.adapters._azure import AiRest, Reply, fault, unavailable
from contracts.ports import Heard, SpokenPart, Transcript, Unavailable

LANGUAGE = "en-CA"
API_VERSION = "2025-10-15"  # of the transcription
SOUND = "audio-24khz-48kbitrate-mono-mp3"
WAIT_S = 20  # a user waits for the reply
# Fast transcription answers in 0.3 to 2 s. After hours with no call it holds each call for 10 s and
# refuses it with 429, for about a minute (seen on 2026-12-27).
FAST_S = 3.0
# A recording of an hour takes some minutes, and nobody waits for it at the screen.
LONG_WAIT_S = 600
MAX_SPEAKERS = 10  # as many as the service tells apart well

_SERVICE = "Azure Speech"


class AzureSpeech:
    def __init__(self, ai_url: str, voice: str) -> None:
        self._rest = AiRest(ai_url)
        self._voice = voice

    async def say(self, text: str) -> bytes:
        ssml = (
            f'<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" '
            f'xml:lang="{LANGUAGE}"><voice name={quoteattr(self._voice)}>{escape(text)}'
            "</voice></speak>"
        )
        reply = await self._rest.call(
            "POST",
            "/tts/cognitiveservices/v1",
            content=ssml.encode(),
            content_type="application/ssml+xml",
            headers={"X-Microsoft-OutputFormat": SOUND},
            timeout_s=WAIT_S,
            reads=True,
        )
        return _good(reply).content

    async def hear(self, audio: bytes, phrases: Sequence[str] = ()) -> Heard:
        if not audio.startswith(b"RIFF"):
            # Real-time recognition gives an empty text, and no error, for another form than WAV.
            return await self._transcribe(audio, phrases)
        try:
            async with asyncio.timeout(FAST_S):
                return await self._transcribe(audio, phrases)
        except TimeoutError as error:
            unavailable(_SERVICE, error)  # for its log line
        except Unavailable:
            pass  # it is in the log
        return await self._recognise(audio)

    async def _recognise(self, audio: bytes) -> Heard:
        """Real-time recognition of a WAV file. It takes no names to expect."""
        reply = await self._rest.call(
            "POST",
            "/stt/speech/recognition/conversation/cognitiveservices/v1",
            params={"language": LANGUAGE},
            content=audio,
            content_type="audio/wav",
            timeout_s=WAIT_S,
            reads=True,
        )
        body = _good(reply).body
        # "NoMatch" and the like: nobody spoke, or nothing could be understood.
        if not isinstance(body, dict) or body.get("RecognitionStatus", "Error") == "Error":
            raise fault(_SERVICE, "Azure Speech did not recognise the recording")
        # The browser sends 16,000 samples of 2 bytes a second. The reply has no usable length.
        # shortcut: counted at the price of fast transcription, a third of the price of this route.
        # Give it its own price when the log shows it often.
        return Heard(body.get("DisplayText", "").strip(), len(audio) / 32_000)

    async def transcribe(self, audio: bytes, phrases: Sequence[str] = ()) -> Transcript:
        # Not `reads`: a second try right after the first one would pay for an hour of sound twice.
        body = await self._fast(
            audio,
            {"diarization": {"enabled": True, "maxSpeakers": MAX_SPEAKERS}},
            phrases,
            timeout_s=LONG_WAIT_S,
            reads=False,
        )
        numbers: dict[int, int] = {}  # the service may leave out a number, and the screen counts
        parts = []
        try:
            for phrase in sorted(body["phrases"], key=lambda one: one["offsetMilliseconds"]):
                text = phrase["text"].strip()
                if not text:
                    continue
                start = phrase["offsetMilliseconds"] / 1000
                speaker = numbers.setdefault(phrase.get("speaker", 0), len(numbers) + 1)
                end = start + phrase["durationMilliseconds"] / 1000
                parts.append(SpokenPart(start, end, speaker, text))
            return Transcript(tuple(parts), body["durationMilliseconds"] / 1000)
        except (KeyError, TypeError) as error:
            message = "Azure Speech gave a reply of an unknown form"
            raise fault(_SERVICE, message, error=error) from None

    async def _transcribe(self, audio: bytes, phrases: Sequence[str]) -> Heard:
        """Fast transcription, which expects the names."""
        body = await self._fast(audio, {}, phrases, timeout_s=WAIT_S, reads=True)
        try:
            text = " ".join(phrase["text"] for phrase in body["combinedPhrases"]).strip()
            return Heard(text, body["durationMilliseconds"] / 1000)
        except (KeyError, TypeError) as error:
            message = "Azure Speech gave a reply of an unknown form"
            raise fault(_SERVICE, message, error=error) from None

    async def _fast(
        self,
        audio: bytes,
        more: dict[str, Any],
        phrases: Sequence[str],
        *,
        timeout_s: float,
        reads: bool,
    ) -> Any:
        definition = {"locales": [LANGUAGE], "phraseList": {"phrases": list(phrases)}, **more}
        edge = uuid.uuid4().hex
        part = f"--{edge}\r\nContent-Disposition: form-data; name="
        content = (
            (
                f'{part}"definition"\r\n\r\n{json.dumps(definition)}\r\n'
                f'{part}"audio"; filename="audio"\r\n'
                "Content-Type: application/octet-stream\r\n\r\n"
            ).encode()
            + audio
            + f"\r\n--{edge}--\r\n".encode()
        )
        reply = await self._rest.call(
            "POST",
            "/speechtotext/transcriptions:transcribe",
            params={"api-version": API_VERSION},
            content=content,
            content_type=f"multipart/form-data; boundary={edge}",
            timeout_s=timeout_s,
            reads=reads,
        )
        return _good(reply).body

    async def aclose(self) -> None:
        await self._rest.aclose()


def _good(reply: Reply) -> Reply:
    if reply.status != 200:
        message = f"Azure Speech answered with the status {reply.status}"
        raise fault(_SERVICE, message, status=reply.status)
    return reply
