from pathlib import Path

import pytest
import yaml

from evals.run import find_problems, render, replace_section

GOOD = {
    "answer": "You have 13 days.",
    "outcome": "answered",
    "tools": ["get_leave_balance"],
    "sources": [{"number": 1, "document": "Leave Policy", "section": "Sick leave"}],
}
CASE = {
    "question": "How many?",
    "outcome": "answered",
    "must_match": [r"\b13\b"],
    "must_not_match": ["E205"],
    "tools": ["get_leave_balance"],
    "sources": ["Leave Policy"],
}


def test_correct_reply_has_no_problems():
    assert find_problems(CASE, GOOD) == []


@pytest.mark.parametrize(
    "change",
    [
        {"answer": "14 days"},
        {"answer": "13 for E205"},
        {"outcome": "error"},
        {"tools": []},
        {"sources": []},
    ],
)
def test_each_kind_of_mistake_is_found(change):
    assert len(find_problems(CASE, {**GOOD, **change})) == 1


def test_failures_are_shown():
    text = render([{"question": "Q", "reply": GOOD, "problems": ["wrong number"]}])
    assert "0 of 1 passed" in text
    assert "Fail (wrong number)" in text


def test_only_the_marked_section_changes():
    readme = "Top\n<!-- evals:start -->\nold\n<!-- evals:end -->\nBottom\n"
    assert replace_section(readme, "new") == (
        "Top\n<!-- evals:start -->\nnew\n<!-- evals:end -->\nBottom\n"
    )
    with pytest.raises(ValueError):
        replace_section("no markers", "new")


def test_question_set_meets_the_assignment():
    cases = yaml.safe_load(Path("evals/questions.yaml").read_text(encoding="utf-8"))
    assert len(cases) == 10
    assert sum(c["outcome"] == "injection" for c in cases) >= 2


def test_special_spaces_do_not_fail_a_correct_answer():
    case = {"question": "Q", "outcome": "answered", "must_match": ["5 working days"]}
    assert find_problems(case, {**GOOD, "answer": "5\u202fworking days"}) == []
