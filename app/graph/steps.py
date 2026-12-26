"""Reports what the agent is doing, so the page can show it live.

These messages reach the user without passing the output guard. Use only fixed wording,
policy section names and valid employee IDs in them, never model text or the user's question.
"""

import itertools
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

Listener = Callable[[dict[str, Any]], None]
_listener: ContextVar[Listener | None] = ContextVar("step_listener", default=None)
_ids = itertools.count(1)


@dataclass
class StepReport:
    """Set these inside the `with` block to describe how the step ended."""

    status: str = "done"  # or "stopped", when something was refused or unavailable
    detail: str = ""

    def stop(self, detail: str) -> None:
        self.status, self.detail = "stopped", detail


def emit(event: dict[str, Any]) -> None:
    listener = _listener.get()
    if listener is not None:
        listener(event)


@contextmanager
def listen(listener: Listener) -> Iterator[None]:
    token = _listener.set(listener)
    try:
        yield
    finally:
        _listener.reset(token)


@contextmanager
def step(label: str) -> Iterator[StepReport]:
    base = {"type": "step", "id": next(_ids), "label": label}
    report = StepReport()
    started = time.monotonic()
    emit({**base, "status": "running", "detail": ""})
    try:
        yield report
    except Exception:
        report.stop("Failed")
        raise
    finally:
        seconds = round(time.monotonic() - started, 1)
        emit({**base, "status": report.status, "detail": report.detail, "seconds": seconds})
