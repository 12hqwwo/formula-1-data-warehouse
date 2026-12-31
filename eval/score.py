"""Grade an answer with code only; no model judges the answers."""

import re
import unicodedata

from f1_agent.agent.service import AgentAnswer

NUMBER = re.compile(r"\d+(?:\.\d+)?")
# A digit run that is not part of a word ("F1") or of a longer number.
NUMBERS_IN_TEXT = re.compile(r"(?<![a-z0-9_.])\d+(?:\.\d+)?(?![0-9])")
THOUSANDS = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")
# Dashes and the curly apostrophe, written the plain way.
PLAIN = str.maketrans({"\u2013": "-", "\u2014": "-", "\u2212": "-", "\u2019": "'"})


def _normalise(text: str) -> str:
    """Ignore case, accents, repeated spaces, thousands separators and dash styles."""
    decomposed = unicodedata.normalize("NFKD", text)
    plain = "".join(c for c in decomposed if not unicodedata.combining(c))
    return THOUSANDS.sub("", " ".join(plain.casefold().translate(PLAIN).split()))


def contains(answer: str, expected: str) -> bool:
    """Whether the answer states expected: numbers by value, text by whole words."""
    answer, expected = _normalise(answer), _normalise(expected)
    if NUMBER.fullmatch(expected):
        return any(float(n) == float(expected) for n in NUMBERS_IN_TEXT.findall(answer))
    return re.search(rf"(?<!\w){re.escape(expected)}(?!\w)", answer) is not None


def values_bound_to_years(answer: str, by_year: dict[str, list[str]]) -> bool:
    """Whether each year gets its own value and not the value of another year.

    "3 points in 2021" binds the value to the year after it. Otherwise a year takes
    the first value that follows it, as in "in 2022 the winner got 8".
    Only the values named in by_year are looked at.
    """
    text = _normalise(answer)
    words = "|".join(re.escape(v) for group in by_year.values() for v in group)
    value = rf"(?<![\w.])(?:{words})(?!\w|\.\d)"
    year = rf"(?<![\w.])(?:{'|'.join(by_year)})(?!\d)"
    paired = _respectively(text, by_year, value, year)
    if paired is not None:
        return paired
    value_then_year = re.compile(
        rf"(?P<value>{value})"
        r"(?:\s*,\s*\d+)*"  # the rest of a list such as "3, 2, 1"
        r"(?:[ -]points?)?"
        r"(?:\s+for\s+(?:the\s+|a\s+)?(?:sprint\s+)?win(?:ner)?)?"
        r"\s*(?:(?:in|for|from|during)\s+(?:the\s+)?|\(\s*)"
        rf"(?P<year>{year})"
    )
    found: dict[str, set[str]] = {key: set() for key in by_year}

    def take(match: re.Match) -> str:
        found[match["year"]].add(match["value"])
        return " | "

    rest = value_then_year.sub(take, text)
    waiting = None
    for token in re.finditer(rf"(?P<year>{year})|(?P<value>{value})", rest):
        if token["year"]:
            waiting = token["year"]
        elif waiting:
            found[waiting].add(token["value"])
            waiting = None
    return all(found[key] and found[key] <= set(group) for key, group in by_year.items())


def _respectively(text: str, by_year: dict, value: str, year: str) -> bool | None:
    """Grade "3 and 8 points respectively"; None when the answer is not plainly that.

    The values follow the years as the answer pairs them ("2022 and 2021"), or the
    order of by_year when it names no year. Any other year or value leaves it unread.
    """
    pair = re.search(
        rf"(?P<first>{value})(?: points?)?,? and (?P<second>{value})", text
    )
    if len(by_year) != 2 or not pair or len(re.findall(r"\brespectively\b", text)) != 1:
        return None
    if len(re.findall(value, text)) != 2:
        return None
    years = re.findall(year, text)
    if not years:
        years = list(by_year)
    elif not (
        len(set(years)) == len(years) == 2
        and re.search(rf"{years[0]} and (?:in )?{years[1]}", text)
    ):
        return None
    return all(pair[name] in by_year[y] for name, y in zip(("first", "second"), years))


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
        aliases = question.get("also_accept", {})
        return answer.status == "answered" and all(
            any(contains(answer.answer, v) for v in [value, *aliases.get(value, [])])
            for value in question["expected"]
        )
    if kind == "docs":
        return (
            answer.status == "answered"
            and question["source"] in [source.file for source in answer.sources]
            and all(
                any(contains(answer.answer, variant) for variant in group)
                for group in question.get("must_include", [])
            )
            and not any(
                contains(answer.answer, phrase)
                for phrase in question.get("must_not_include", [])
            )
            and (
                "by_year" not in question
                or values_bound_to_years(answer.answer, question["by_year"])
            )
        )
    raise ValueError(f"unknown question type: {kind!r}")
