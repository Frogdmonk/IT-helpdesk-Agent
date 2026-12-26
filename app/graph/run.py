"""run_turn(): the single entry point for typed and spoken questions."""

import asyncio
import logging
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any
from weakref import WeakValueDictionary

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage

from app.errors import RATE_LIMIT_ERRORS
from app.graph.build import is_confirmation
from app.graph.prompts import REFUSALS
from app.graph.state import Channel, PendingTicket, TurnResult
from app.guardrails.input_guard import clean_message
from app.guardrails.output_guard import spoken_form

logger = logging.getLogger(__name__)
MAX_HISTORY_MESSAGES = 6
MAX_SESSIONS = 500


@dataclass(frozen=True)
class Session:
    history: tuple[AnyMessage, ...] = ()
    pending_ticket: PendingTicket | None = None


class HelpdeskAgent:
    def __init__(self, graph: Any) -> None:
        self._graph = graph
        self._sessions: OrderedDict[tuple[str, str], Session] = OrderedDict()
        self._locks: WeakValueDictionary[tuple[str, str], asyncio.Lock] = WeakValueDictionary()

    async def run_turn(
        self,
        message: str,
        actor_id: str,
        session_id: str,
        channel: Channel,
        config: dict[str, Any] | None = None,
    ) -> TurnResult:
        # Keyed by person as well, so switching user never shows someone else's conversation.
        key = (actor_id, session_id)
        # One turn at a time, so two quick replies cannot both confirm the same ticket.
        lock = self._locks.setdefault(key, asyncio.Lock())
        async with lock:
            return await self._run(clean_message(message), key, channel, config)

    async def _run(
        self,
        message: str,
        key: tuple[str, str],
        channel: Channel,
        config: dict[str, Any] | None,
    ) -> TurnResult:
        session = self._sessions.get(key, Session())
        try:
            state = await self._graph.ainvoke(
                {
                    "question": message,
                    "actor_id": key[0],
                    "channel": channel,
                    "history": list(session.history),
                    "pending_ticket": session.pending_ticket,
                },
                config,
            )
        except Exception as error:
            busy = isinstance(error, RATE_LIMIT_ERRORS)
            if not busy:
                logger.exception("Turn failed")
            # A failed yes can be sent again. The request ID prevents a duplicate ticket.
            pending = session.pending_ticket if is_confirmation(message) else None
            self._save(key, Session(session.history, pending))
            outcome = "busy" if busy else "error"
            return TurnResult(REFUSALS[outcome], REFUSALS[outcome], outcome)

        answer, outcome = state["answer"], state["outcome"]
        history = session.history
        if outcome == "answered":  # blocked messages are never remembered
            new = (HumanMessage(message), AIMessage(answer))
            history = (*history, *new)[-MAX_HISTORY_MESSAGES:]
        self._save(key, Session(history, state.get("draft")))
        return TurnResult(
            answer=answer,
            spoken=spoken_form(answer),
            outcome=outcome,
            sources=state["sources"],
            tools=state.get("tools_used", []),
        )

    def _save(self, key: tuple[str, str], session: Session) -> None:
        self._sessions[key] = session
        self._sessions.move_to_end(key)
        while len(self._sessions) > MAX_SESSIONS:
            self._sessions.popitem(last=False)
