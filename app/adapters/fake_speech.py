"""The speech interface with no service: one second of silence, and one fixed question."""

import io
import wave
from collections.abc import Sequence

from contracts.ports import Heard, SpokenPart, Transcript

HEARD = "What drives grain carloads at ZZRL?"
# Invented: a meeting on a mine with three speakers.
SPOKEN = (
    SpokenPart(0, 11, 1, "Thanks for the time today. Could we start with the cost of the first years?"),  # noqa: E501
    SpokenPart(11, 29, 2, "Yes. The pit starts in harder rock, so the cash cost will be nearer $2.25 a pound at first."),  # noqa: E501
    SpokenPart(29, 42, 2, "It comes down when we reach the main zone, in the third year of mining."),  # noqa: E501
    SpokenPart(42, 51, 1, "And the capital plan: how much contingency is in it?"),
    SpokenPart(51, 64, 2, "The contingency is 12%. We do not see a need for new shares."),
    SpokenPart(64, 72, 3, "The figures are in the handout, on page fourteen."),
)  # fmt: skip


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

    async def transcribe(self, audio: bytes, phrases: Sequence[str] = ()) -> Transcript:
        return Transcript(SPOKEN, 72.0)
