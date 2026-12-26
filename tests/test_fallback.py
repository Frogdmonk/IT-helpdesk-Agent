import json
import logging

import pytest

from app.graph.steps import listen
from app.guardrails.input_guard import check_input
from app.llm import ClassifierWithBackup
from app.service import HelpdeskService
from tests.fakes import (
    ScriptedClassifier,
    ScriptedModel,
    azure_rate_limited,
    make_agent,
    rate_limited,
)
from tests.test_api import FakeSpeaker, FakeTranscriber
from tests.test_observability import traced  # noqa: F401


async def test_backup_is_not_used_while_groq_works():
    backup = ScriptedClassifier()

    verdict = await check_input("Hi", None, ClassifierWithBackup(ScriptedClassifier(), backup))

    assert verdict.label == "allowed"
    assert backup.seen == []


@pytest.mark.parametrize("label", ["allowed", "off_topic", "injection"])
async def test_azure_decides_when_groq_fails(label, caplog):
    guard = ClassifierWithBackup(ScriptedClassifier(rate_limited()), ScriptedClassifier(label))
    events = []

    with caplog.at_level(logging.WARNING), listen(events.append):
        verdict = await check_input("Hi", None, guard)

    assert verdict.label == label
    assert "RateLimitError" in caplog.text
    assert events[-1]["label"] == "Switching to the backup model"


@pytest.mark.parametrize(
    ("error", "label"), [(azure_rate_limited(), "busy"), (OSError(), "guard_error")]
)
async def test_message_stays_blocked_when_both_fail(error, label):
    guard = ClassifierWithBackup(ScriptedClassifier(OSError()), ScriptedClassifier(error))

    assert (await check_input("Hi", None, guard)).label == label


async def ask(tracing, classifier):
    service = HelpdeskService(
        make_agent(ScriptedModel("Hello."), classifier), FakeTranscriber(""), FakeSpeaker(), tracing
    )
    await service.ask_text("Hi", "E102", "session-0001")
    tracing.flush()


async def test_switch_is_visible_in_langfuse(traced):  # noqa: F811
    tracing, exporter = traced
    scores = []
    tracing._client.create_score = lambda **score: scores.append(score)

    await ask(
        tracing, ClassifierWithBackup(ScriptedClassifier(rate_limited()), ScriptedClassifier())
    )

    root = next(s for s in exporter.get_finished_spans() if s.name == "helpdesk-turn")
    attributes = json.dumps(dict(root.attributes))
    assert "WARNING" in attributes
    assert "safety check: Groq to Azure (RateLimitError)" in attributes
    fallback = next(s for s in scores if s["name"] == "fallback")
    assert (fallback["value"], fallback["comment"]) == (
        "safety check: Groq to Azure",
        "RateLimitError",
    )


async def test_normal_turn_has_no_fallback_in_langfuse(traced):  # noqa: F811
    tracing, exporter = traced
    scores = []
    tracing._client.create_score = lambda **score: scores.append(score["name"])

    await ask(tracing, ScriptedClassifier())

    root = next(s for s in exporter.get_finished_spans() if s.name == "helpdesk-turn")
    assert "WARNING" not in json.dumps(dict(root.attributes))
    assert scores == ["outcome"]
