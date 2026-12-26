import json

import pytest

from app.graph.steps import listen
from tests.fakes import (
    FakeEmployeeTools,
    ScriptedClassifier,
    ScriptedModel,
    make_agent,
    tool_call,
)
from tests.test_api import SESSION, build  # noqa: F401  (fixture)

SEARCH = tool_call("search_policies", query="secret query priya@example.com")


async def steps_for(agent, *messages, actor="E102"):
    events = []
    for message in messages:
        events.clear()
        with listen(events.append):
            await agent.run_turn(message, actor, "s1", "text")
    finished = [e for e in events if e["status"] != "running"]
    assert [e["id"] for e in events if e["status"] == "running"] == [e["id"] for e in finished]
    return [(e["label"], e["status"], e["detail"]) for e in finished]


async def test_policy_question_shows_each_step():
    model = ScriptedModel(SEARCH, "Five days [leave#carry-over].")

    assert await steps_for(make_agent(model), "Carry over?") == [
        ("Safety check", "done", "Passed"),
        ("Thinking", "done", "Needs to look something up"),
        ("Searching policies", "done", "Leave Policy: Carry over"),
        ("Thinking", "done", "Answer ready"),
        ("Checking the answer", "done", "1 source confirmed"),
    ]


async def test_refused_record_is_shown_as_stopped():
    model = ScriptedModel(tool_call("get_leave_balance", employee_id="e 205"), "I can't share it.")

    steps = await steps_for(make_agent(model), "How many days does E205 have?")

    assert ("Checking leave balance for E205", "stopped", "Not authorised") in steps


@pytest.mark.parametrize(
    ("label", "detail"),
    [("injection", "Blocked: prompt injection"), ("off_topic", "Blocked: not an HR or IT topic")],
)
async def test_blocked_message_shows_why(label, detail):
    steps = await steps_for(make_agent(ScriptedModel(), ScriptedClassifier(label)), "Hello")

    assert steps[0] == ("Safety check", "stopped", detail)
    assert len(steps) == 2


async def test_ticket_steps():
    draft = tool_call("create_ticket", category="IT", summary="Laptop will not start")
    agent = make_agent(
        ScriptedModel(SEARCH, draft, "I can raise one."), employee_tools=FakeEmployeeTools()
    )

    assert ("Drafting a ticket", "done", "Waiting for your yes") in await steps_for(agent, "Broken")
    assert ("Creating the ticket", "done", "") in await steps_for(agent, "yes")


async def test_steps_never_contain_model_or_user_text():
    model = ScriptedModel(
        SEARCH,
        tool_call("get_leave_balance", employee_id="priya@example.com"),
        "Call +91 90000 00205.",
        "Call +91 90000 00205.",
    )

    steps = await steps_for(make_agent(model), "I am priya@example.com")

    assert "priya" not in str(steps) and "90000" not in str(steps) and "secret" not in str(steps)
    assert ("Checking the answer", "done", "Personal data hidden") in steps


def test_api_streams_steps_before_the_result(build):  # noqa: F811
    client, _, _ = build("You have 13 days.", heard="How many days?")

    response = client.post(
        "/api/voice",
        files={"audio": ("q", b"audio", "audio/webm")},
        data={"actor_id": "E102", "session_id": SESSION},
        headers={"Accept": "application/x-ndjson"},
    )

    events = [json.loads(line) for line in response.text.splitlines()]
    labels = [e["label"] for e in events if e.get("status") == "running"]
    assert labels[0] == "Transcribing your speech" and labels[-1] == "Preparing the voice"
    assert {"type": "transcript", "text": "How many days?"} in events
    assert events[-1]["type"] == "result"
    assert events[-1]["result"]["answer"] == "You have 13 days."


def test_bad_request_is_rejected_before_streaming(build):  # noqa: F811
    client, _, _ = build()
    body = {"message": "Hi", "actor_id": "E999", "session_id": SESSION}
    headers = {"Accept": "application/x-ndjson"}
    assert client.post("/api/chat", json=body, headers=headers).status_code == 422
