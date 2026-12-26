"""Speech on Azure Speech, a service of the Foundry resource.

Text to speech in real time, and fast transcription. Rules: docs/specs/15-azure-adapters.md.
"""

import json
import uuid
from collections.abc import Sequence
from xml.sax.saxutils import escape, quoteattr

from app.adapters._azure import AiRest, Reply, fault
from contracts.ports import Heard

LANGUAGE = "en-CA"
API_VERSION = "2025-10-15"  # of the transcription
SOUND = "audio-24khz-48kbitrate-mono-mp3"
WAIT_S = 20  # a user waits for the reply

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
        definition = {"locales": [LANGUAGE], "phraseList": {"phrases": list(phrases)}}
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
            timeout_s=WAIT_S,
            reads=True,
        )
        body = _good(reply).body
        try:
            text = " ".join(phrase["text"] for phrase in body["combinedPhrases"]).strip()
            return Heard(text, body["durationMilliseconds"] / 1000)
        except (KeyError, TypeError) as error:
            message = "Azure Speech gave a reply of an unknown form"
            raise fault(_SERVICE, message, error=error) from None

    async def aclose(self) -> None:
        await self._rest.aclose()


def _good(reply: Reply) -> Reply:
    if reply.status != 200:
        message = f"Azure Speech answered with the status {reply.status}"
        raise fault(_SERVICE, message, status=reply.status)
    return reply
