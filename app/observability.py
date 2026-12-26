"""Langfuse tracing. Personal data is masked before anything leaves the app."""

import json
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from langfuse import Langfuse, propagate_attributes
from langfuse.langchain import CallbackHandler
from langfuse.types import MaskOtelSpansParams, MaskOtelSpansResult, OtelSpanPatch

from app.config import Settings
from app.guardrails.pii import redact

logger = logging.getLogger(__name__)
# Numbers and IDs made by the app. Masking these would break costs and grouping.
_UNMASKED = ("usage_details", "cost_details", "model.parameters", "start_time", "session.id")


def _mask(value: Any) -> Any:
    """Redact text, looking inside JSON so escapes such as \\n cannot hide personal data."""
    if isinstance(value, str):
        if value.lstrip()[:1] in ("{", "[", '"'):
            try:
                return json.dumps(_mask(json.loads(value)), ensure_ascii=False)
            except ValueError:
                pass
        return redact(value)
    if isinstance(value, dict):
        return {key: _mask(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_mask(item) for item in value]
    if isinstance(value, int) and not isinstance(value, bool):
        masked = redact(str(value))
        return value if masked == str(value) else masked
    return value


def mask_spans(*, params: MaskOtelSpansParams) -> MaskOtelSpansResult:
    patches = {}
    for identifier, span in params.spans.items():
        changed = {}
        for key, value in span.attributes.items():
            if key.endswith(_UNMASKED):
                continue
            masked = _mask(value)
            if isinstance(value, (list, tuple)):
                masked, value = tuple(masked), tuple(value)
            if masked != value:
                changed[key] = masked
        if changed:
            patches[identifier] = OtelSpanPatch(set_attributes=changed)
    return MaskOtelSpansResult(span_patches=patches)


# The switches to a backup made during the current turn, as (what switched, why).
_fallbacks: ContextVar[list[tuple[str, str]] | None] = ContextVar("fallbacks", default=None)


def record_fallback(switch: str, reason: str) -> None:
    """Note a switch to a backup, so the trace shows it. Pass fixed wording, never user text."""
    fallbacks = _fallbacks.get()
    if fallbacks is not None:
        fallbacks.append((switch, reason))


class Step:
    """One traced step. Does nothing when tracing is off."""

    def __init__(self, observation: Any = None, trace_id: str | None = None) -> None:
        self._observation = observation
        self.trace_id = trace_id

    def finish(self, output: Any) -> None:
        if self._observation is not None:
            self._observation.update(output=output)


class Tracing:
    def __init__(self, client: Langfuse | None = None, public_key: str | None = None) -> None:
        self._client = client
        self._public_key = public_key

    @classmethod
    def from_settings(cls, settings: Settings) -> "Tracing":
        if not settings.langfuse_enabled:
            logger.info("Langfuse keys are not set; tracing is off")
            return cls()
        public_key = settings.langfuse_public_key.get_secret_value()
        client = Langfuse(
            public_key=public_key,
            secret_key=settings.langfuse_secret_key.get_secret_value(),
            base_url=settings.langfuse_base_url,
            mask_otel_spans=mask_spans,
        )
        return cls(client, public_key)

    def graph_config(self) -> dict[str, Any]:
        if self._client is None:
            return {}
        return {"callbacks": [CallbackHandler(public_key=self._public_key)]}

    @contextmanager
    def turn(self, channel: str, role: str, actor_id: str, session_id: str) -> Iterator[Step]:
        if self._client is None:
            yield Step()
            return
        with (
            self._client.start_as_current_observation(
                name="helpdesk-turn", as_type="agent"
            ) as root,
            propagate_attributes(
                user_id=actor_id,
                session_id=session_id,
                tags=[channel, role],
                trace_name="helpdesk-turn",
            ),
        ):
            trace_id = self._client.get_current_trace_id()
            fallbacks: list[tuple[str, str]] = []
            token = _fallbacks.set(fallbacks)
            try:
                yield Step(root, trace_id)
            finally:
                _fallbacks.reset(token)
                self._report_fallbacks(root, trace_id, fallbacks)

    def _report_fallbacks(
        self, root: Any, trace_id: str | None, fallbacks: list[tuple[str, str]]
    ) -> None:
        if not fallbacks:
            return
        summary = "; ".join(f"{switch} ({reason})" for switch, reason in fallbacks)
        root.update(level="WARNING", status_message=f"Used a backup. {summary}")
        for switch, reason in fallbacks:
            self.score(trace_id, "fallback", switch, reason)

    @contextmanager
    def step(self, name: str, model: str, content: Any) -> Iterator[Step]:
        if self._client is None:
            yield Step()
            return
        with self._client.start_as_current_observation(
            name=name, as_type="generation", model=model, input=content
        ) as observation:
            yield Step(observation)

    def score(self, trace_id: str | None, name: str, value: str | bool, comment: str = "") -> None:
        if self._client is None or trace_id is None:
            return
        self._client.create_score(
            trace_id=trace_id,
            name=name,
            value=float(value) if isinstance(value, bool) else value,
            data_type="BOOLEAN" if isinstance(value, bool) else "CATEGORICAL",
            comment=redact(comment) or None,
        )

    def flush(self) -> None:
        if self._client is not None:
            self._client.flush()
