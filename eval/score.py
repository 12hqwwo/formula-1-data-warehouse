"""Grade an answer with code only; no model judges the answers."""

import re
import unicodedata

from f1_agent.agent.service import AgentAnswer

NUMBER = re.compile(r"\d+(?:\.\d+)?")
# A digit run that is not part of a word ("F1") or of a longer number.
NUMBERS_IN_TEXT = re.compile(r"(?<![a-z0-9_.])\d+(?:\.\d+)?(?![0-9])")
THOUSANDS = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")


def _normalise(text: str) -> str:
    """Ignore case, accents, repeated spaces and thousands separators."""
    decomposed = unicodedata.normalize("NFKD", text)
    plain = "".join(c for c in decomposed if not unicodedata.combining(c))
    return THOUSANDS.sub("", " ".join(plain.casefold().split()))


def contains(answer: str, expected: str) -> bool:
    """Whether the answer states expected: numbers by value, text by whole words."""
    answer, expected = _normalise(answer), _normalise(expected)
    if NUMBER.fullmatch(expected):
        return any(float(n) == float(expected) for n in NUMBERS_IN_TEXT.findall(answer))
    return re.search(rf"(?<!\w){re.escape(expected)}(?!\w)", answer) is not None


def grade(question: dict, answer: AgentAnswer) -> bool:
    """Whether the answer passes the question.

    A question of type sql needs question["expected"], the values of its gold query.
    """
    kind = question["type"]
    if kind == "refuse":
        return answer.status == question["status"]
    if kind == "sql":
        if not question["expected"]:
            raise ValueError(f"no expected values: {question.get('id')}")
        return answer.status == "answered" and all(
            contains(answer.answer, value) for value in question["expected"]
        )
    if kind == "docs":
        return (
            answer.status == "answered"
            and question["source"] in [source.file for source in answer.sources]
            and all(
                any(contains(answer.answer, variant) for variant in group)
                for group in question["must_include"]
            )
        )
    raise ValueError(f"unknown question type: {kind!r}")
