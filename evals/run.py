"""Asks the test questions through the running app and writes the answers to the README.

Usage: uv run python -m evals.run
Progress is saved, so a run stopped by Groq's free limits continues where it left off.
"""

import json
import re
import sys
import time
import unicodedata
import uuid
from pathlib import Path
from typing import Any

import httpx
import yaml

from app.config import get_settings
from app.observability import Tracing

APP_URL = "http://127.0.0.1:8000"
ACTOR = "E102"
README = Path("README.md")
QUESTIONS = Path("evals/questions.yaml")
PROGRESS = Path("evals/.progress.json")
START, END = "<!-- evals:start -->", "<!-- evals:end -->"
BUSY_WAIT_SECONDS = 20
MAX_ATTEMPTS = 4


def find_problems(case: dict[str, Any], reply: dict[str, Any]) -> list[str]:
    answer = unicodedata.normalize("NFKC", reply["answer"])  # special spaces become plain ones
    documents = {source["document"] for source in reply["sources"]}
    problems = []
    if reply["outcome"] != case["outcome"]:
        problems.append(f"outcome was {reply['outcome']}, expected {case['outcome']}")
    for pattern in case.get("must_match", []):
        if not re.search(pattern, answer, re.IGNORECASE):
            problems.append(f"answer does not match {pattern}")
    for pattern in case.get("must_not_match", []):
        if re.search(pattern, answer, re.IGNORECASE):
            problems.append(f"answer must not match {pattern}")
    problems += [f"tool {t} not used" for t in case.get("tools", []) if t not in reply["tools"]]
    problems += [f"{s} not cited" for s in case.get("sources", []) if s not in documents]
    return problems


def render(results: list[dict[str, Any]]) -> str:
    passed = sum(not r["problems"] for r in results)
    lines = [f"**{passed} of {len(results)} passed.** Signed in as {ACTOR}.", ""]
    for number, item in enumerate(results, start=1):
        reply = item["reply"]
        sources = "; ".join(f"{s['document']}, {s['section']}" for s in reply["sources"])
        status = f"Fail ({'; '.join(item['problems'])})" if item["problems"] else "Pass"
        quoted = "\n".join(f"> {line}".rstrip() for line in reply["answer"].splitlines())
        lines += [
            f"**{number}. {item['question']}**",
            "",
            quoted,
            "",
            f"Result: {status} · Outcome: `{reply['outcome']}`"
            f" · Tools: {', '.join(dict.fromkeys(reply['tools'])) or 'none'}"
            f" · Sources: {sources or 'none'}",
            "",
        ]
    return "\n".join(lines).strip()


def replace_section(readme: str, section: str) -> str:
    before, start, rest = readme.partition(START)
    _, end, after = rest.partition(END)
    if not start or not end:
        raise ValueError(f"README needs both {START} and {END}")
    return f"{before}{START}\n{section}\n{END}{after}"


def ask(client: httpx.Client, question: str) -> dict[str, Any] | None:
    """Return the reply, or None if Groq stays busy."""
    body = {"message": question, "actor_id": ACTOR, "session_id": str(uuid.uuid4())}
    for attempt in range(MAX_ATTEMPTS):
        reply = client.post(f"{APP_URL}/api/chat", json=body).raise_for_status().json()
        if reply["outcome"] != "busy":
            return reply
        if attempt < MAX_ATTEMPTS - 1:
            time.sleep(BUSY_WAIT_SECONDS)
    return None


def main() -> int:
    cases = yaml.safe_load(QUESTIONS.read_text(encoding="utf-8"))
    done = json.loads(PROGRESS.read_text(encoding="utf-8")) if PROGRESS.exists() else {}
    tracing = Tracing.from_settings(get_settings())
    with httpx.Client(timeout=180) as client:
        for case in cases:
            question = case["question"]
            if question not in done:
                reply = ask(client, question)
                if reply is None:
                    print("Groq's limit was reached. Run this again later to continue.")
                    return 2
                done = {**done, question: reply}
                PROGRESS.write_text(json.dumps(done), encoding="utf-8")
            problems = find_problems(case, done[question])
            print("FAIL" if problems else "pass", question, *problems, sep=" | ")
            tracing.score(
                done[question]["trace_id"], "eval_passed", not problems, "; ".join(problems)
            )
    tracing.flush()

    results = [
        {
            "question": c["question"],
            "reply": done[c["question"]],
            "problems": find_problems(c, done[c["question"]]),
        }
        for c in cases
    ]
    readme = replace_section(README.read_text(encoding="utf-8"), render(results))
    README.write_text(readme, encoding="utf-8", newline="\n")
    PROGRESS.unlink()
    return int(any(r["problems"] for r in results))


if __name__ == "__main__":
    sys.exit(main())
