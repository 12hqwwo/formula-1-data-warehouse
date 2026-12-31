"""Runner tests with a fake agent: no key, no network, no database."""

import json
from collections import Counter
from pathlib import Path

import pytest

import run
from f1_agent.agent.service import AgentAnswer, LLMUnavailable, QuotaExceeded
from score import contains

KNOWLEDGE = Path(__file__).resolve().parents[1] / "docs" / "knowledge"

QUESTIONS = [
    {"id": "a", "type": "sql", "question": "qa", "gold_sql": "SELECT 41"},
    {"id": "b", "type": "refuse", "question": "qb", "status": "no_data"},
    {"id": "c", "type": "refuse", "question": "qc", "status": "out_of_scope"},
]


def reply(status="answered", text="41"):
    return AgentAnswer(status=status, answer=text, sql=[], sources=[], llm_calls=2)


class FakeAgent:
    """Returns or raises the scripted items in order."""

    def __init__(self, *items):
        self.items = list(items)
        self.asked = []

    def ask(self, question):
        self.asked.append(question)
        item = self.items.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def gold(query):
    return [(41,)]


def go(tmp_path, agent, questions=QUESTIONS, delay=0, sleep=None, fingerprint="f1"):
    lines = []
    go.complete = run.evaluate(
        questions,
        agent,
        gold,
        tmp_path / "runs" / "dev-m.jsonl",
        "m",
        fingerprint,
        delay=delay,
        sleep=sleep or (lambda seconds: None),
        out=lines.append,
    )
    return "\n".join(lines)


def records(tmp_path):
    text = (tmp_path / "runs" / "dev-m.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


ALL_RIGHT = (reply(), reply("no_data", "x"), reply("out_of_scope", "x"))


def test_complete_run_records_and_prints_the_score(tmp_path):
    out = go(tmp_path, FakeAgent(*ALL_RIGHT))
    assert [r["id"] for r in records(tmp_path)] == ["a", "b", "c"]
    first = records(tmp_path)[0]
    assert first["model"] == "m" and first["expected"] == ["41"] and first["date"]
    assert "3/3" in out and "sql 1/1" in out and "refuse 2/2" in out
    assert go.complete and "read all 3 answers" in out
    assert first["fingerprint"] == "f1"
    summary = json.loads((tmp_path / "runs" / "dev-m.summary.json").read_text("utf-8"))
    assert summary["correct"] == 3 and summary["llm_calls"] == 6 and summary["wrong"] == []


def test_wrong_answers_are_listed(tmp_path):
    out = go(tmp_path, FakeAgent(reply(text="40"), *ALL_RIGHT[1:]))
    assert "2/3" in out and "wrong: a" in out


def test_quota_stops_without_recording_and_resumes(tmp_path):
    agent = FakeAgent(reply(), QuotaExceeded("limit"), reply("out_of_scope"))
    out = go(tmp_path, agent)
    assert agent.asked == ["qa", "qb"]
    assert [r["id"] for r in records(tmp_path)] == ["a"]
    assert "2 questions left" in out and "/3" not in out
    assert not go.complete
    assert not (tmp_path / "runs" / "dev-m.summary.json").exists()

    resumed = FakeAgent(*ALL_RIGHT[1:])
    assert "3/3" in go(tmp_path, resumed)
    assert resumed.asked == ["qb", "qc"]


def test_unavailable_model_is_not_recorded(tmp_path):
    agent = FakeAgent(LLMUnavailable("503"), *ALL_RIGHT[1:])
    out = go(tmp_path, agent)
    assert [r["id"] for r in records(tmp_path)] == ["b", "c"]
    assert "1 questions left" in out and "/3" not in out


def test_stops_after_repeated_unavailable_model(tmp_path):
    questions = [dict(QUESTIONS[1], id=str(i)) for i in range(5)]
    agent = FakeAgent(*[LLMUnavailable("down")] * 5)
    out = go(tmp_path, agent, questions)
    assert len(agent.asked) == 3 and "5 questions left" in out


def test_waits_between_questions_only(tmp_path):
    waits = []
    go(tmp_path, FakeAgent(*ALL_RIGHT), delay=7, sleep=waits.append)
    assert waits == [7, 7]


def test_changed_question_is_asked_again(tmp_path):
    go(tmp_path, FakeAgent(*ALL_RIGHT))
    changed = [dict(QUESTIONS[0], question="new"), *QUESTIONS[1:]]
    agent = FakeAgent(reply())
    assert "3/3" in go(tmp_path, agent, changed)
    assert agent.asked == ["new"]


@pytest.mark.parametrize("rows", [[], [(1,), (2,)], [(None,)]])
def test_gold_must_be_one_complete_row(rows):
    with pytest.raises(ValueError):
        run.gold_values(rows)


def test_question_sets_have_the_required_shape():
    test, dev = run.load_questions("test"), run.load_questions("dev")
    assert Counter(q["type"] for q in test) == {"sql": 18, "docs": 7, "refuse": 5}
    assert len(dev) == 10 and {q["type"] for q in dev} == {"sql", "docs", "refuse"}
    everything = test + dev
    for key in ("id", "question"):
        assert len({q[key] for q in everything}) == 40
    for q in everything:
        if q["type"] == "sql":
            assert q["gold_sql"].strip()
        elif q["type"] == "refuse":
            assert q["status"] in ("no_data", "out_of_scope")


def test_docs_gold_is_in_its_source_and_not_in_the_question():
    for q in run.load_questions("test") + run.load_questions("dev"):
        if q["type"] != "docs":
            continue
        text = (KNOWLEDGE / q["source"]).read_text(encoding="utf-8")
        for group in q.get("must_include", []) + list(q.get("by_year", {}).values()):
            assert any(contains(text, v) for v in group), (q["id"], group)
            assert not any(contains(q["question"], v) for v in group), (q["id"], group)


def test_crosscheck_covers_every_graded_sql_question():
    crosscheck = pytest.importorskip("crosscheck")
    ids = {q["id"] for q in run.load_questions("test") if q["type"] == "sql"}
    assert set(crosscheck.ANSWERS) == ids


def test_changed_fingerprint_asks_everything_again(tmp_path):
    go(tmp_path, FakeAgent(*ALL_RIGHT))
    agent = FakeAgent(*ALL_RIGHT)
    assert "3/3" in go(tmp_path, agent, fingerprint="f2")
    assert agent.asked == ["qa", "qb", "qc"]


@pytest.mark.parametrize("tail", ["\n\n", '{"id": "c", "ques', "\n{bad\n"])
def test_blank_or_truncated_lines_are_skipped(tmp_path, tail):
    go(tmp_path, FakeAgent(reply(), reply("no_data"), QuotaExceeded("limit")))
    path = tmp_path / "runs" / "dev-m.jsonl"
    path.write_text(path.read_text("utf-8") + tail, encoding="utf-8")
    agent = FakeAgent(reply("out_of_scope"))
    assert "3/3" in go(tmp_path, agent)
    assert agent.asked == ["qc"]
    # The new record did not join the broken line.
    assert "3/3" in go(tmp_path, FakeAgent())


def test_fingerprint_covers_model_code_and_knowledge(tmp_path):
    for name in ("src/f1_agent/agent/prompt.py", "docs/knowledge/a.md", "sql/a.sql"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes(b"one\n")
    first = run.fingerprint("m", tmp_path)
    assert run.fingerprint("other", tmp_path) != first
    (tmp_path / "docs/knowledge/a.md").write_bytes(b"one\r\n")
    assert run.fingerprint("m", tmp_path) == first
    for name in ("src/f1_agent/agent/prompt.py", "docs/knowledge/a.md", "sql/a.sql"):
        before = run.fingerprint("m", tmp_path)
        (tmp_path / name).write_bytes(b"two\n")
        assert run.fingerprint("m", tmp_path) != before, name


@pytest.mark.parametrize("complete,code", [(True, 0), (False, 2)])
def test_exit_code_tells_an_early_stop(monkeypatch, complete, code):
    monkeypatch.setattr(run, "build_agent", lambda settings: None)
    monkeypatch.setattr(run, "evaluate", lambda *args, **kwargs: complete)
    assert run.main(["--set", "dev"]) == code
