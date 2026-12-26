"""The agent graph: input guard, then agent and tools, then output guard."""

import json
import logging
import re
from collections.abc import Awaitable, Callable
from datetime import date
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool, StructuredTool, ToolException
from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError

from app.graph.prompts import (
    ADD_CITATIONS,
    AGENT_PROMPT,
    DRAFT_NOTICE,
    DRAFT_OR_DROP,
    DRAFT_REQUESTED,
    DROP_OFFER,
    NO_ANSWER,
    REFUSALS,
    TICKET_CREATED,
)
from app.graph.state import PendingTicket, TicketDraft, TurnState
from app.graph.steps import step
from app.guardrails.input_guard import Classifier, check_input
from app.guardrails.output_guard import check_output, has_citation
from app.guardrails.pii import redact
from app.rag.chunking import Chunk

logger = logging.getLogger(__name__)
MAX_TOOL_CALLS = 5
SEARCH_TOOL = "search_policies"
TICKET_TOOL = "create_ticket"
_YES = frozenset(
    {"yes", "yes please", "yep", "yeah", "confirm", "go ahead", "please do", "create it"}
    | {"yes create it", "yes go ahead"}
)
SEARCH_FIRST = (
    "No draft made. Call search_policies first and answer from it if you can. Draft a ticket only "
    "if the policies do not answer the question, or the employee asked for a ticket."
)
NOT_AUTHORISED = "not authorised"
# A direct request, but not a question such as "how do I raise a ticket?"
_TICKET_REQUEST = re.compile(
    r"(?:^|[.!?,;:]|\b(?:please|and|can you|could you|i want to|i need to|i'd like to)\b)\s*"
    r"(?:please\s+)?(?:create|raise|open|log|file|submit|make|prepare|draft)\b"
    r"(?:\s+(?!not\b)[\w-]+){0,4}\s+ticket\b",
    re.IGNORECASE,
)
_TICKET_OFFER = re.compile(
    r"\b(?:I can|I could|I['’]ll|I will|would you like|do you want|want me|shall I)"
    r"(?:\s+(?:me|to|also|help|you|then))*"
    r"\s+(?:create|prepare|raise|draft|open|submit|make|log|file)\b[^.?!]*\bticket\b",
    re.IGNORECASE,
)
_BLOCK_REASONS = {
    "injection": "Blocked: prompt injection",
    "off_topic": "Blocked: not an HR or IT topic",
    "too_long": "Blocked: message too long",
    "busy": "Busy, so the message was not answered",
    "guard_error": "Check failed, so the message was blocked",
}
_TOOL_STEPS = {
    "get_leave_balance": "Checking leave balance",
    "get_employee_profile": "Looking up employee record",
    "get_assigned_assets": "Looking up assigned devices",
}
RECORDS_DOWN = "Employee records are unavailable right now."

SearchPolicies = Callable[[str], Awaitable[list[Chunk]]]
LoadEmployeeTools = Callable[[str], Awaitable[list[BaseTool]]]


def is_confirmation(message: str) -> bool:
    if "?" in message:
        return False
    words = "".join(ch if ch.isalnum() else " " for ch in message.lower()).split()
    return " ".join(words) in _YES


def ticket_nudge(answer: str, state: TurnState) -> str | None:
    """What to tell the model, once per turn, when a ticket draft is missing."""
    asked_before = any(m.content in (DRAFT_OR_DROP, DRAFT_REQUESTED) for m in state["messages"])
    if state.get("draft") or asked_before:
        return None
    refused = any(
        NOT_AUTHORISED in str(m.content)
        for m in state["messages"]
        if isinstance(m, ToolMessage) and m.name != SEARCH_TOOL
    )
    if _TICKET_REQUEST.search(state.get("question", "")) and not refused:
        return DRAFT_REQUESTED
    if _TICKET_OFFER.search(answer):
        return DROP_OFFER if refused else DRAFT_OR_DROP
    return None


def _result_text(result: Any) -> str:
    if isinstance(result, str):
        return result
    if isinstance(result, list):
        return "\n".join(b["text"] for b in result if isinstance(b, dict) and "text" in b)
    return json.dumps(result, default=str)


async def _search_spec(query: str) -> str:
    """Search the company's HR and IT policies. Use a short, specific query."""
    raise NotImplementedError("Handled by the tools step")


async def _ticket_spec(**_: Any) -> str:
    raise NotImplementedError("Handled by the tools step")


# These only describe the tools to the model. The tools step below runs them.
_LOCAL_TOOLS = [
    StructuredTool.from_function(coroutine=_search_spec, name=SEARCH_TOOL),
    StructuredTool.from_function(
        coroutine=_ticket_spec,
        name=TICKET_TOOL,
        description="Prepare a helpdesk ticket draft for the employee to confirm.",
        args_schema=TicketDraft,
    ),
]


def tool_step(name: str, args: dict[str, Any]) -> str:
    label = _TOOL_STEPS.get(name, "Using employee records")
    employee_id = re.sub(r"[\s-]", "", str(args.get("employee_id", ""))).upper()
    return f"{label} for {employee_id}" if re.fullmatch(r"E[0-9]{3}", employee_id) else label


def build_graph(
    model: Any,
    classifier: Classifier,
    search_policies: SearchPolicies,
    load_employee_tools: LoadEmployeeTools,
):
    async def employee_tools(actor_id: str) -> dict[str, BaseTool]:
        return {tool.name: tool for tool in await load_employee_tools(actor_id)}

    async def employee_tools_or_none(actor_id: str) -> dict[str, BaseTool]:
        """Policy questions should still work when the employee data service is down."""
        try:
            return await employee_tools(actor_id)
        except Exception:
            logger.exception("Could not load the employee tools")
            return {}

    async def input_guard(state: TurnState, config: RunnableConfig) -> TurnState:
        if state.get("pending_ticket") and is_confirmation(state["question"]):
            return {"outcome": "confirmed"}
        previous = state["history"][-1].content if state["history"] else None
        with step("Safety check") as report:
            verdict = await check_input(state["question"], previous, classifier, config)
            if verdict.allowed:
                report.detail = "Passed"
            else:
                report.stop(_BLOCK_REASONS[verdict.label])
        if verdict.allowed:
            return {"outcome": "allowed", "messages": [HumanMessage(state["question"])]}
        return {"outcome": verdict.label, "answer": REFUSALS[verdict.label]}

    def after_guard(state: TurnState) -> str:
        return {"allowed": "agent", "confirmed": "confirm_ticket"}.get(
            state["outcome"], "output_guard"
        )

    async def agent(state: TurnState, config: RunnableConfig) -> TurnState:
        remote = await employee_tools_or_none(state["actor_id"])
        offered = [*_LOCAL_TOOLS, *(t for name, t in remote.items() if name != TICKET_TOOL)]
        exhausted = len(state.get("tools_used", [])) >= MAX_TOOL_CALLS
        bound = model.bind_tools(offered, tool_choice="none" if exhausted else "auto")
        prompt = AGENT_PROMPT.format(today=date.today().isoformat(), actor_id=state["actor_id"])
        if not remote:
            prompt += f"\n\n{RECORDS_DOWN} Say so if the question needs them."
        conversation = [SystemMessage(prompt), *state["history"], *state["messages"]]
        with step("Thinking") as report:
            reply = await bound.ainvoke(conversation, config)
            wants_tools = bool(reply.tool_calls) and not exhausted
            report.detail = "Needs to look something up" if wants_tools else "Answer ready"
        if reply.tool_calls and not exhausted:
            return {"messages": [reply]}
        nudge_text = None if reply.tool_calls else ticket_nudge(reply.text, state)
        if nudge_text:
            nudge = HumanMessage(nudge_text)
            choice = "none" if exhausted or nudge_text == DROP_OFFER else "auto"
            try:
                with step("Checking the ticket"):
                    retry = await model.bind_tools(offered, tool_choice=choice).ainvoke(
                        [*conversation, reply, nudge], config
                    )
            except Exception:
                logger.exception("Could not check the ticket offer; keeping the answer")
                retry = reply
            if retry.tool_calls and choice == "auto":
                return {"messages": [reply, nudge, retry]}
            reply = retry if retry.text.strip() else reply
        answer = reply.text.strip() if not reply.tool_calls else ""
        if (
            answer
            and state.get("retrieved")
            and not state.get("draft")
            and not has_citation(answer)
        ):
            with step("Adding sources"):
                retry = await model.bind_tools(offered, tool_choice="none").ainvoke(
                    [*conversation, reply, HumanMessage(ADD_CITATIONS)], config
                )
            answer = retry.text.strip() or answer
        return {"messages": [reply], "outcome": "answered", "answer": answer or NO_ANSWER}

    def after_agent(state: TurnState) -> str:
        return "output_guard" if state["outcome"] == "answered" else "tools"

    async def tools(state: TurnState, config: RunnableConfig) -> TurnState:
        used = list(state.get("tools_used", []))
        retrieved = list(state.get("retrieved", []))
        draft = state.get("draft")
        remote: dict[str, BaseTool] | None = None
        replies = []

        for call in state["messages"][-1].tool_calls:
            name, args = call["name"], call["args"]
            if len(used) >= MAX_TOOL_CALLS:
                text = "Tool limit reached. Answer with what you have."
            elif name == SEARCH_TOOL:
                used.append(name)
                with step("Searching policies") as report:
                    found = await search_policies(str(args.get("query", "")))
                    names = [f"{chunk.document}: {chunk.section}" for chunk in found]
                    report.detail = "; ".join(names) or "Nothing relevant found"
                retrieved.extend(chunk for chunk in found if chunk not in retrieved)
                text = (
                    json.dumps([{"id": c.id, "text": f"{c.section}: {c.text}"} for c in found])
                    if found
                    else "No matching policy section."
                )
            elif name == TICKET_TOOL and SEARCH_TOOL not in used:
                text = SEARCH_FIRST
            elif name == TICKET_TOOL:
                used.append(name)
                with step("Drafting a ticket") as report:
                    try:
                        draft = PendingTicket(**TicketDraft.model_validate(args).model_dump())
                        text = "Draft ready. The app will show it and ask the employee to confirm."
                        report.detail = "Waiting for your yes"
                    except ValidationError as error:
                        text = f"Invalid ticket: {error.errors(include_url=False)[0]['msg']}"
                        report.stop("Details were incomplete")
            else:
                used.append(name)
                if remote is None:
                    remote = await employee_tools_or_none(state["actor_id"])
                with step(tool_step(name, args)) as report:
                    text = await run_employee_tool(remote.get(name), args, config)
                    if NOT_AUTHORISED in text:
                        report.stop("Not authorised")
                    elif text == RECORDS_DOWN:
                        report.stop("Unavailable")
                    elif text.startswith("Error:"):
                        report.stop("Could not be used")
            replies.append(ToolMessage(text, tool_call_id=call["id"], name=name))

        return {"messages": replies, "tools_used": used, "retrieved": retrieved, "draft": draft}

    async def run_employee_tool(tool: BaseTool | None, args: dict, config: RunnableConfig) -> str:
        if tool is None:
            return RECORDS_DOWN
        try:
            return _result_text(await tool.ainvoke(args, config))
        except (ToolException, ValidationError) as error:
            return f"Error: {error}"
        except Exception:
            logger.exception("Employee tool %s failed", tool.name)
            return RECORDS_DOWN

    async def confirm_ticket(state: TurnState, config: RunnableConfig) -> TurnState:
        with step("Creating the ticket"):
            tool = (await employee_tools(state["actor_id"]))[TICKET_TOOL]
            result = json.loads(
                _result_text(await tool.ainvoke(state["pending_ticket"].model_dump(), config))
            )
        return {
            "outcome": "answered",
            "answer": TICKET_CREATED.format(number=result["ticket_number"]),
            "tools_used": [TICKET_TOOL],
        }

    async def output_guard(state: TurnState) -> TurnState:
        answer = state["answer"]
        if state.get("draft"):
            answer += DRAFT_NOTICE.format(**state["draft"].model_dump())
        with step("Checking the answer") as report:
            checked, sources = check_output(answer, state.get("retrieved", []))
            if redact(answer) != answer:
                report.detail = "Personal data hidden"
            elif sources:
                plural = "s" if len(sources) > 1 else ""
                report.detail = f"{len(sources)} source{plural} confirmed"
        return {"answer": checked, "sources": sources}

    graph = StateGraph(TurnState)
    for node in (input_guard, agent, tools, confirm_ticket, output_guard):
        graph.add_node(node.__name__, node)
    graph.add_edge(START, "input_guard")
    graph.add_conditional_edges(
        "input_guard", after_guard, ["agent", "confirm_ticket", "output_guard"]
    )
    graph.add_conditional_edges("agent", after_agent, ["tools", "output_guard"])
    graph.add_edge("tools", "agent")
    graph.add_edge("confirm_ticket", "output_guard")
    graph.add_edge("output_guard", END)
    return graph.compile()
