"""Speech-to-text with Groq Whisper."""

import re

from groq import AsyncGroq

from app.voice.normalize import normalize_transcript

# Whisper invents these for silence. Groq reports no usable "no speech" score to detect it with.
_SILENCE_PHRASES = frozenset({"", "you", "thank you", "thanks for watching", "bye"})
_HINT = "A question to an HR and IT helpdesk about leave, VPN, MFA or an employee ID like E102."


class Transcriber:
    def __init__(self, client: AsyncGroq, model: str) -> None:
        self._client = client
        self.model = model

    async def transcribe(self, audio: bytes, filename: str) -> str:
        """Return what was said, or an empty string if nothing was."""
        if not audio:
            return ""
        result = await self._client.audio.transcriptions.create(
            model=self.model,
            file=(filename, audio),
            language="en",
            prompt=_HINT,
            response_format="json",
            temperature=0,
        )
        words = re.sub(r"[^a-z ]", "", result.text.lower()).strip()
        has_digits = any(char.isdigit() for char in result.text)
        if words in _SILENCE_PHRASES and not has_digits:
            return ""
        return normalize_transcript(result.text)
