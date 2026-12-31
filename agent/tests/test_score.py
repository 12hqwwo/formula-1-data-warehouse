"""Scorer tests: no key, no network, no database."""

import pytest

from f1_agent.agent.service import AgentAnswer, Source
from run import load_questions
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


def graded(question_id, text, source):
    question = next(q for q in load_questions("test") if q["id"] == question_id)
    return grade(question, answer(text=text, files=[source]))


@pytest.mark.parametrize(
    "text,ok",
    [
        ("8 points in 2021 and 3 points in 2022", False),
        ("In 2021 the winner got 8 points, in 2022 it was 3.", False),
        ("2021: 8; 2022: 3", False),
        ("3 points in 2021 and 8 points in 2022", True),
        ("In 2021 the sprint winner got 3 points; in 2022 the winner got 8 points.", True),
        ("Three points in 2021, rising to eight in 2022.", True),
        ("3 (2021) and 8 (2022)", True),
        ("3 points in 2021; from 2022, 8 points.", True),
        ("In 2021 only the top three scored (3, 2, 1). From 2022 the winner gets 8.", True),
        ("3 points for the winner in 2021 and 8 in 2022", True),
        ("3, 2, 1 in 2021 and 8, 7, 6, 5, 4, 3, 2, 1 from 2022", True),
        ("8, 7, 6 in 2021 and 3, 2, 1 in 2022", False),
        ("3 and 8 points", False),
        ("3 points in 2021", False),
    ],
)
def test_sprint_points_are_bound_to_their_year(text, ok):
    assert graded("docs-02", text, "scoring_rules.md") is ok


@pytest.mark.parametrize(
    "text,ok",
    [
        ("Double points at the last Grand Prix of the season", True),
        ("The final Grand Prix awarded double points", True),
        ("Double points were given in the season-ending race", True),
        ("The finale awarded double points", True),
        ("Half points, not double, at the final race", False),
        ("The winner of the final race got 50 points", False),
    ],
)
def test_double_points_wordings(text, ok):
    assert graded("docs-03", text, "scoring_rules.md") is ok


@pytest.mark.parametrize(
    "text",
    [
        "In the 1950s and again from 2019 to 2024",
        "1950 to 1959 and 2019-24",
        "1950 to 1959 and 2019\u201324",
        "1950 to 1959, and from 2019 until removed in 2025",
        "1950-59 and 2019-2024",
        "1950\u201359 and 2019\u20132024",
    ],
)
def test_fastest_lap_period_wordings(text):
    assert graded("docs-04", text, "scoring_rules.md")


@pytest.mark.parametrize(
    "period", ["2019 to 2025", "2019-2025", "2019\u20132025", "2019 through 2025"]
)
def test_fastest_lap_point_did_not_last_into_2025(period):
    assert not graded("docs-04", f"1950 to 1959 and {period}", "scoring_rules.md")


@pytest.mark.parametrize(
    "text,ok",
    [
        ("3 and 8 points respectively", True),
        ("Three and eight points, respectively.", True),
        ("The winner got 3 points and 8 points respectively.", True),
        ("In 2021 and 2022 the winner got 3 and 8 points respectively.", True),
        ("3 and 8 points respectively in 2021 and 2022.", True),
        ("3 and 8 points in 2021 and 2022, respectively.", True),
        ("8 and 3 points respectively in 2022 and 2021.", True),
        ("8 and 3 points respectively", False),
        ("In 2021 and 2022 the winner got 8 and 3 points respectively.", False),
        ("3 and 8 points respectively in 2022 and 2021.", False),
        ("8 and 3 points in 2021 and 2022, respectively.", False),
        ("Since 2022 it differs: 8 and 3 points respectively for 2021 and 2022.", False),
        ("From 2022 it is 8; before, 3 and 8 points respectively.", False),
    ],
)
def test_sprint_points_given_respectively(text, ok):
    assert graded("docs-02", text, "scoring_rules.md") is ok


@pytest.mark.parametrize(
    "text",
    [
        "A retirement where the driver is not given a classification",
        "A retirement with no classification",
        "The driver retired and isn't classified",
        "The driver retired and isn\u2019t classified",
    ],
)
def test_dnf_wordings(text):
    assert graded("docs-06", text, "metrics.md")


@pytest.mark.parametrize("text", ["British", "Britain has the most champions"])
def test_britain_is_accepted(text):
    assert grade(
        {**next(q for q in load_questions("test") if q["id"] == "sql-12"),
         "expected": ["British"]},
        answer(text=text),
    )


def test_youngest_winner_needs_the_surname_only():
    question = next(q for q in load_questions("test") if q["id"] == "sql-18")
    assert "forename" not in question["gold_sql"]
