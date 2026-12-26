"""Text-to-speech with Groq. Groq accepts short pieces only, so long answers are split."""

import asyncio
import io
import logging
import re
import wave

from groq import AsyncGroq

from app.observability import record_fallback

logger = logging.getLogger(__name__)
MAX_PIECE = 200
BROWSER_VOICE = "voice: Groq to browser"
MAX_PIECES = 5  # longer answers use the browser's voice, to save the daily allowance


def split_for_tts(text: str, limit: int = MAX_PIECE) -> list[str]:
    pieces: list[str] = []
    for sentence in re.split(r"(?<=[.!?;:])\s+", text.strip()):
        words = [
            word[start : start + limit]
            for word in sentence.split()
            for start in range(0, len(word), limit)
        ]
        lines: list[str] = []
        for word in words:
            if lines and len(lines[-1]) + 1 + len(word) <= limit:
                lines[-1] += f" {word}"
            else:
                lines.append(word)
        if pieces and lines and len(pieces[-1]) + 1 + len(lines[0]) <= limit:
            pieces[-1] += f" {lines.pop(0)}"
        pieces.extend(lines)
    return pieces


def join_wavs(parts: list[bytes]) -> bytes:
    output = io.BytesIO()
    with wave.open(output, "wb") as writer:
        for index, part in enumerate(parts):
            with wave.open(io.BytesIO(part), "rb") as reader:
                if index == 0:
                    writer.setnchannels(reader.getnchannels())
                    writer.setsampwidth(reader.getsampwidth())
                    writer.setframerate(reader.getframerate())
                writer.writeframes(reader.readframes(reader.getnframes()))
    return output.getvalue()


class Speaker:
    def __init__(self, client: AsyncGroq, model: str, voice: str) -> None:
        self._client = client
        self.model = model
        self._voice = voice

    async def synthesize(self, text: str) -> bytes | None:
        """Return WAV audio, or None when the browser should read the text instead."""
        pieces = split_for_tts(text)
        if not pieces:
            return None
        if len(pieces) > MAX_PIECES:
            record_fallback(BROWSER_VOICE, "Long answer")
            return None
        try:
            return join_wavs(await asyncio.gather(*(self._speak(piece) for piece in pieces)))
        except Exception as error:
            # The written answer is still fine, so losing the voice must not fail the turn.
            logger.warning("Speech failed, using the browser voice: %s", type(error).__name__)
            record_fallback(BROWSER_VOICE, type(error).__name__)
            return None

    async def _speak(self, piece: str) -> bytes:
        response = await self._client.audio.speech.create(
            model=self.model, voice=self._voice, input=piece, response_format="wav"
        )
        return await response.read()
