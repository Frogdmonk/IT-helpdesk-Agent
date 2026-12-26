"""Scripted stand-ins, so tests never call Groq."""

import asyncio
import json

import httpx
import openai
from groq import RateLimitError
from langchain_core.messages import AIMessage
from langchain_core.tools import StructuredTool, ToolException

from app.graph.build import build_graph
from app.graph.run import HelpdeskAgent
from app.rag.chunking import Chunk

CARRY = Chunk("leave#carry-over", "Leave Policy", "Carry over", "Up to 5 days.")


def rate_limited() -> RateLimitError:
    request = httpx.Request("POST", "https://groq.test")
    return RateLimitError("slow down", response=httpx.Response(429, request=request), body=None)


def azure_rate_limited() -> openai.RateLimitError:
    request = httpx.Request("POST", "https://azure.test")
    return openai.RateLimitError(
        "slow down", response=httpx.Response(429, request=request), body=None
    )


def tool_call(name: str, **args) -> AIMessage:
    return AIMessage("", tool_calls=[{"name": name, "args": args, "id": f"call_{name}"}])


class ScriptedModel:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.seen = []
        self.choices = []

    def bind_tools(self, tools, tool_choice=None):
        self.choices.append(tool_choice)
        return self

    async def ainvoke(self, messages, config=None):
        self.seen.append(messages)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return AIMessage(reply) if isinstance(reply, str) else reply


class ScriptedClassifier:
    def __init__(self, label="allowed"):
        self.label = label
        self.seen = []

    async def ainvoke(self, messages, config=None):
        self.seen.append(json.loads(messages[-1].content))
        if isinstance(self.label, Exception):
            raise self.label
        return {"label": self.label}


class FakeEmployeeTools:
    def __init__(self):
        self.tickets = []
        self.request_ids = []
        self.failure = None

    async def load(self, actor_id):
        await asyncio.sleep(0)
        if self.failure:
            raise self.failure

        async def get_leave_balance(employee_id: str) -> str:
            """Get leave."""
            if employee_id != actor_id:
                raise ToolException("You are not authorised to view this employee's record.")
            return json.dumps({"employee_id": employee_id, "remaining_days": 13})

        async def create_ticket(category: str, summary: str, priority: str, request_id: str) -> str:
            """Create a ticket."""
            self.request_ids.append(request_id)
            self.tickets.append((actor_id, category, summary, priority))
            return json.dumps({"ticket_number": 1000 + len(self.tickets), "status": "open"})

        return [
            StructuredTool.from_function(coroutine=get_leave_balance),
            StructuredTool.from_function(coroutine=create_ticket),
        ]


def make_agent(model, classifier=None, employee_tools=None, chunks=(CARRY,)) -> HelpdeskAgent:
    async def search(query):
        return list(chunks)

    return HelpdeskAgent(
        build_graph(
            model,
            classifier or ScriptedClassifier(),
            search,
            (employee_tools or FakeEmployeeTools()).load,
        )
    )
