"""Data passed between the steps of one turn, and what a turn returns."""

from dataclasses import dataclass, field
from typing import Annotated, Literal, TypedDict
from uuid import uuid4

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field

from app.guardrails.output_guard import Source
from app.rag.chunking import Chunk

Channel = Literal["text", "voice"]


class TicketDraft(BaseModel):
    """The ticket details the model fills in."""

    category: Literal["HR", "IT"] = Field(description="Team that should handle it")
    summary: str = Field(min_length=5, max_length=500, description="What the employee needs")
    priority: Literal["low", "medium", "high"] = "medium"


class PendingTicket(TicketDraft):
    """A draft waiting for the user's yes. The ID makes a repeated request harmless."""

    request_id: str = Field(default_factory=lambda: str(uuid4()))


class TurnState(TypedDict, total=False):
    # Set at the start of the turn
    question: str
    actor_id: str
    channel: Channel
    history: list[AnyMessage]
    pending_ticket: PendingTicket | None
    # Filled in along the way
    messages: Annotated[list[AnyMessage], add_messages]
    outcome: str
    retrieved: list[Chunk]
    tools_used: list[str]
    draft: PendingTicket | None
    answer: str
    sources: list[Source]


@dataclass(frozen=True)
class TurnResult:
    answer: str
    spoken: str
    outcome: str
    sources: list[Source] = field(default_factory=list)
    tools: list[str] = field(default_factory=list)
    trace_id: str | None = None
