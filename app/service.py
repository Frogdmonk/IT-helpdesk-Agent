"""Joins the agent, voice and tracing. Typed and spoken questions share one path."""

import logging
from dataclasses import dataclass, replace

from groq import RateLimitError

from app.graph.prompts import REFUSALS
from app.graph.run import HelpdeskAgent
from app.graph.state import Channel, TurnResult
from app.graph.steps import emit
from app.graph.steps import step as show_step
from app.observability import Step, Tracing
from app.voice.stt import Transcriber
from app.voice.tts import Speaker

logger = logging.getLogger(__name__)
NOT_HEARD = "I didn't catch that. Please hold the button and try again."

# Demo sign-in. A real deployment would take the identity from single sign-on.
PERSONAS = {
    "E102": ("Priya Shah", "employee"),
    "E101": ("Arjun Rao", "manager"),
    "E001": ("Meera Nair", "hr"),
}


@dataclass(frozen=True)
class VoiceResult:
    transcript: str
    result: TurnResult
    audio: bytes | None


class HelpdeskService:
    def __init__(
        self, agent: HelpdeskAgent, transcriber: Transcriber, speaker: Speaker, tracing: Tracing
    ) -> None:
        self._agent = agent
        self._transcriber = transcriber
        self._speaker = speaker
        self.tracing = tracing

    async def ask_text(self, message: str, actor_id: str, session_id: str) -> TurnResult:
        with self.tracing.turn("text", PERSONAS[actor_id][1], actor_id, session_id) as turn:
            return await self._answer(turn, message, actor_id, session_id, "text")

    async def ask_voice(
        self, audio: bytes, filename: str, actor_id: str, session_id: str
    ) -> VoiceResult:
        with self.tracing.turn("voice", PERSONAS[actor_id][1], actor_id, session_id) as turn:
            try:
                note = f"{len(audio)} bytes of audio"
                with (
                    show_step("Transcribing your speech") as shown,
                    self.tracing.step("speech-to-text", self._transcriber.model, note) as step,
                ):
                    transcript = await self._transcriber.transcribe(audio, filename)
                    step.finish(transcript)
                    if not transcript:
                        shown.stop("No speech heard")
            except Exception as error:
                outcome = "busy" if isinstance(error, RateLimitError) else "error"
                if outcome == "error":
                    logger.exception("Speech-to-text failed")
                reply = REFUSALS[outcome]
                return VoiceResult("", TurnResult(reply, reply, outcome), None)
            if not transcript:
                return VoiceResult("", TurnResult(NOT_HEARD, NOT_HEARD, "not_heard"), None)

            emit({"type": "transcript", "text": transcript})
            result = await self._answer(turn, transcript, actor_id, session_id, "voice")
            with (
                show_step("Preparing the voice") as shown,
                self.tracing.step("text-to-speech", self._speaker.model, result.spoken) as step,
            ):
                speech = await self._speaker.synthesize(result.spoken)
                shown.detail = "" if speech else "Using the browser's voice"
                step.finish("audio" if speech else "used the browser voice")
            return VoiceResult(transcript, result, speech)

    async def _answer(
        self, turn: Step, message: str, actor_id: str, session_id: str, channel: Channel
    ) -> TurnResult:
        with_config = self.tracing.graph_config()
        result = await self._agent.run_turn(message, actor_id, session_id, channel, with_config)
        turn.finish({"question": message, "answer": result.answer, "outcome": result.outcome})
        self.tracing.score(turn.trace_id, "outcome", result.outcome)
        return replace(result, trace_id=turn.trace_id)
