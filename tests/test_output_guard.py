from app.guardrails.output_guard import Source, check_output, has_citation, spoken_form
from app.rag.chunking import Chunk

CARRY = Chunk("leave#carry-over", "Leave Policy", "Carry over", "Up to 5 days.")
HOTEL = Chunk("expenses#hotels", "Expenses Policy", "Hotels", "INR 6,000.")


def test_citations_become_numbers_in_order_of_use():
    answer, sources = check_output(
        "INR 6,000 [expenses#hotels]. Five days [leave#carry-over]. Again [expenses#hotels].",
        [CARRY, HOTEL],
    )
    assert answer == "INR 6,000 [1]. Five days [2]. Again [1]."
    assert sources == [
        Source(1, "Expenses Policy", "Hotels"),
        Source(2, "Leave Policy", "Carry over"),
    ]


def test_citation_that_was_not_retrieved_is_removed():
    answer, sources = check_output("Ten days [leave#made-up].", [CARRY])
    assert answer == "Ten days."
    assert sources == []


def test_other_bracket_style_is_understood():
    answer, sources = check_output("Five days【leave#carry-over】.", [CARRY])
    assert answer == "Five days [1]."
    assert len(sources) == 1


def test_personal_data_is_redacted():
    answer, _ = check_output("Write to priya@example.com.", [])
    assert "priya" not in answer


def test_spoken_form_has_no_citations_or_markdown():
    text = (
        "**Five days** [1].\n\n- Use them by `31 March` [2]\n- See [the portal](https://x.example)"
    )
    assert spoken_form(text) == "Five days. Use them by 31 March. See the portal"


def test_spoken_form_does_not_rebuild_personal_data():
    assert "205" not in spoken_form("Call [90000](x)00205")


def test_several_sources_in_one_bracket_are_understood():
    for text in (
        "Both apply [expenses#hotels, leave#carry-over].",
        "Both apply [expenses#hotels; leave#carry-over; leave#made-up].",
        "Both apply [expenses#hotels] [leave#carry-over].",
    ):
        answer, sources = check_output(text, [CARRY, HOTEL])
        assert answer == "Both apply [1] [2]."
        assert [source.section for source in sources] == ["Hotels", "Carry over"]
        assert has_citation(text)


def test_grouped_sources_are_not_spoken():
    answer, _ = check_output("Five days [expenses#hotels, leave#carry-over].", [CARRY, HOTEL])
    assert spoken_form(answer) == "Five days."
