from pathlib import Path

import pytest

from app.rag.chunking import chunk_policy

SAMPLE = "# Leave Policy\n\n## Carrying over\nUp to 5 days.\n\n## Sick leave\n12 days.\n"


def test_each_section_becomes_one_chunk():
    chunks = chunk_policy("leave", SAMPLE)

    assert [(c.id, c.document, c.section, c.text) for c in chunks] == [
        ("leave#carrying-over", "Leave Policy", "Carrying over", "Up to 5 days."),
        ("leave#sick-leave", "Leave Policy", "Sick leave", "12 days."),
    ]


@pytest.mark.parametrize(
    "markdown", ["## No title\nText", "# Title only\n", "# T\n## A\nx\n## A\ny"]
)
def test_malformed_policies_are_rejected(markdown):
    with pytest.raises(ValueError):
        chunk_policy("bad", markdown)


def test_shipped_policies_all_parse():
    files = sorted(Path("policies").glob("*.md"))
    assert len(files) == 8
    for file in files:
        assert chunk_policy(file.stem, file.read_text(encoding="utf-8"))
