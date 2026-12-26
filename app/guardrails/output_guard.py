"""Final check on every answer: redact personal data and keep only real citations."""

import re
from dataclasses import dataclass

from app.guardrails.pii import redact
from app.rag.chunking import Chunk

_SECTION_ID = r"[a-z0-9-]+#[a-z0-9-]+"
# One bracket may hold several IDs, for example [leave#notice, leave#sick-leave].
_CITATION = re.compile(rf"\s*[\[【]({_SECTION_ID}(?:\s*[,;]\s*{_SECTION_ID})*)[\]】]")


@dataclass(frozen=True)
class Source:
    number: int
    document: str
    section: str


def has_citation(answer: str) -> bool:
    return _CITATION.search(answer) is not None


def _split(group: str) -> list[str]:
    return re.split(r"\s*[,;]\s*", group)


def check_output(answer: str, retrieved: list[Chunk]) -> tuple[str, list[Source]]:
    known = {chunk.id: chunk for chunk in retrieved}
    names = [name for group in _CITATION.findall(answer) for name in _split(group)]
    cited = [name for name in dict.fromkeys(names) if name in known]
    numbers = {name: number for number, name in enumerate(cited, start=1)}

    def replace(match: re.Match[str]) -> str:
        return "".join(f" [{numbers[name]}]" for name in _split(match[1]) if name in numbers)

    sources = [Source(numbers[n], known[n].document, known[n].section) for n in cited]
    return redact(_CITATION.sub(replace, answer)).strip(), sources


def spoken_form(answer: str) -> str:
    """Plain sentences for text-to-speech, redacted again now that the formatting is gone."""
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", answer)  # links
    text = re.sub(r"\s*\[\d+\]", "", text)  # source numbers
    text = re.sub(r"^\s*(?:[-*#>]+|\d+\.)\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"[*`_|]", "", text)
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    ended = [line if line[-1] in ".!?:;," else f"{line}." for line in lines[:-1]]
    return redact(" ".join([*ended, *lines[-1:]]))
