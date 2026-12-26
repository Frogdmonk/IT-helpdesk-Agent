import json
import uuid

import pytest
from langfuse import Langfuse
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app.observability import Tracing, mask_spans
from app.service import HelpdeskService
from tests.fakes import CARRY, ScriptedModel, make_agent, tool_call
from tests.test_api import FakeSpeaker, FakeTranscriber


@pytest.fixture
def traced():
    exporter, key = InMemorySpanExporter(), f"pk-{uuid.uuid4()}"
    client = Langfuse(
        public_key=key,
        secret_key="sk",
        base_url="http://127.0.0.1:9",
        span_exporter=exporter,
        mask_otel_spans=mask_spans,
    )
    client.create_score = lambda **_: None  # scores use the network
    return Tracing(client, key), exporter


def exported(exporter) -> str:
    return json.dumps([[s.name, dict(s.attributes)] for s in exporter.get_finished_spans()])


async def test_personal_data_is_masked_in_every_span(traced):
    tracing, exporter = traced
    secret = CARRY.__class__("leave#x", "Leave", "X", "Contact rohan.mehta@example.com")
    model = ScriptedModel(tool_call("search_policies", query="contact"), "Call +91 90000 00205.")
    service = HelpdeskService(
        make_agent(model, chunks=(secret,)),
        FakeTranscriber("My details:\nABCDE1234F and 90000\u202f00102"),
        FakeSpeaker(),
        tracing,
    )

    reply = await service.ask_voice(b"audio", "q.webm", "E102", "session-0001")
    tracing.flush()

    spans = exported(exporter)
    for name in ("helpdesk-turn", "speech-to-text", "text-to-speech", "input_guard", "tools"):
        assert name in spans
    for private in ("rohan.mehta", "90000 00205", "ABCDE1234F", "00102"):
        assert private not in spans
    assert "[PAN]" in spans
    assert reply.result.trace_id
    assert len({s.context.trace_id for s in exporter.get_finished_spans()}) == 1


async def test_turn_works_with_tracing_off():
    service = HelpdeskService(
        make_agent(ScriptedModel("Hello.")), FakeTranscriber(""), FakeSpeaker(), Tracing()
    )

    result = await service.ask_text("Hi", "E102", "session-0001")

    assert (result.answer, result.trace_id) == ("Hello.", None)
