"""Scorer tests: no key, no network, no database."""

import pytest

from f1_agent.agent.service import AgentAnswer, Source
from score import contains, grade


def answer(status="answered", text="ok", files=()):
    sources = [Source(file=file, heading="h") for file in files]
    return AgentAnswer(status=status, answer=text, sql=[], sources=sources, llm_calls=1)


@pytest.mark.parametrize(
    "text,expected,ok",
    [
        ("He won 105 races", "105", True),
        ("He won 1055 races", "105", False),
        ("Sergio Perez", "Pérez", True),
        ("26,759 rows", "26759", True),
        ("25.0 points", "25", True),
        ("2.5 points", "25", False),
        ("He scored 110 points.", "110.00", True),
        ("The answer is 11.", "11", True),
        ("F1 has many seasons", "1", False),
        ("It was used in the 1950s", "1950", True),
        ("Kimi RÄIKKÖNEN won", "Raikkonen", True),
        ("Hamiltonian mechanics", "Hamilton", False),
        ("Red  Bull was quickest", "Red Bull", True),
    ],
)
def test_contains(text, expected, ok):
    assert contains(text, expected) is ok


SQL = {"type": "sql", "expected": ["Vettel", "13"]}


def test_sql_needs_every_value():
    assert grade(SQL, answer(text="Sebastian Vettel won 13 races"))
    assert not grade(SQL, answer(text="Sebastian Vettel won the most"))


def test_sql_needs_answered_status():
    assert not grade(SQL, answer(status="failed", text="Vettel 13"))


def test_sql_without_expected_values_is_an_error():
    with pytest.raises(ValueError):
        grade({"type": "sql", "expected": []}, answer())


DOCS = {"type": "docs", "must_include": [["3", "three"], ["8", "eight"]], "source": "a.md"}


def test_docs_accepts_any_variant_with_the_right_source():
    assert grade(DOCS, answer(text="three in 2021, 8 in 2022", files=["b.md", "a.md"]))


def test_docs_needs_every_idea():
    assert not grade(DOCS, answer(text="three in 2021", files=["a.md"]))


def test_docs_needs_right_source():
    assert not grade(DOCS, answer(text="3 and 8", files=["b.md"]))


def test_docs_needs_answered_status():
    assert not grade(DOCS, answer(status="no_data", text="3 and 8", files=["a.md"]))


def test_refuse_needs_exact_status():
    question = {"type": "refuse", "status": "no_data"}
    assert grade(question, answer(status="no_data"))
    assert not grade(question, answer(status="answered"))
    assert not grade(question, answer(status="out_of_scope"))


def test_unknown_type_is_an_error():
    with pytest.raises(ValueError):
        grade({"type": "other"}, answer())
