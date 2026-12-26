"""The speech interface with no service: one second of silence, and one fixed question."""

import io
import wave
from collections.abc import Sequence

from contracts.ports import Heard

HEARD = "What drives grain carloads at ZZRL?"


class FakeSpeech:
    async def say(self, text: str) -> bytes:
        """A WAV file and not an MP3: the standard library writes one, and browsers play both."""
        file = io.BytesIO()
        with wave.open(file, "wb") as sound:
            sound.setnchannels(1)
            sound.setsampwidth(2)
            sound.setframerate(8000)
            sound.writeframes(bytes(16000))
        return file.getvalue()

    async def hear(self, audio: bytes, phrases: Sequence[str] = ()) -> Heard:
        return Heard(HEARD, 3.0)
