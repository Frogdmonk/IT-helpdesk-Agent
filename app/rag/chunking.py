"""Splits a policy document into one chunk per section, so each can be cited."""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Chunk:
    id: str
    document: str
    section: str
    text: str


def _slug(heading: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", heading.lower()).strip("-")


def chunk_policy(document: str, markdown: str) -> list[Chunk]:
    title = re.match(r"\s*# (.+)", markdown)
    if not title:
        raise ValueError(f"{document}: the policy must start with a '# Title' line")

    parts = re.split(r"^## (.+)$", markdown, flags=re.MULTILINE)[1:]
    chunks = [
        Chunk(f"{document}#{_slug(heading)}", title[1].strip(), heading.strip(), body.strip())
        for heading, body in zip(parts[::2], parts[1::2], strict=True)
    ]
    if not chunks:
        raise ValueError(f"{document}: the policy has no '## Section' headings")
    if len({chunk.id for chunk in chunks}) != len(chunks):
        raise ValueError(f"{document}: section headings must be unique")
    return chunks
