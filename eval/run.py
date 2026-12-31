"""Ask the agent the evaluation questions and report how many it answered correctly.

    python eval/run.py --set dev --delay 10

Each answer is saved at once. A new run skips the saved questions, so a run that
stopped on the quota can be finished later. Answers are graded again every time,
and the score is printed only when every question has an answer.
"""

import argparse
import json
import re
import sys
import time
from collections.abc import Callable
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import yaml

from f1_agent.agent import sql_runner
from f1_agent.agent.service import (
    AgentAnswer,
    LLMUnavailable,
    QuotaExceeded,
    build_agent,
)
from f1_agent.config import get_settings
from score import grade

EVAL_DIR = Path(__file__).resolve().parent
QUESTION_FILES = {"test": "questions.yaml", "dev": "dev_questions.yaml"}
# This many failures in a row means the model is down or the key is wrong.
MAX_UNAVAILABLE = 3


def load_questions(name: str) -> list[dict]:
    return yaml.safe_load((EVAL_DIR / QUESTION_FILES[name]).read_text(encoding="utf-8"))


def gold_values(rows: list[tuple]) -> list[str]:
    """Turn the single row of a gold query into the values an answer must state."""
    if len(rows) != 1 or any(value is None for value in rows[0]):
        raise ValueError(f"a gold query must return one row without NULL, got {rows[:3]}")
    return [
        format(value.normalize(), "f") if isinstance(value, Decimal) else str(value)
        for value in rows[0]
    ]


def _read(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    lines = path.read_text(encoding="utf-8").splitlines()
    return {record["id"]: record for record in map(json.loads, lines)}


def _pending(questions: list[dict], records: dict[str, dict]) -> list[dict]:
    """Questions without a saved answer to their current wording."""
    return [
        q for q in questions if records.get(q["id"], {}).get("question") != q["question"]
    ]


def evaluate(
    questions: list[dict],
    agent,
    run_query: Callable[[str], list[tuple]],
    path: Path,
    model: str,
    delay: float,
    sleep: Callable[[float], None] = time.sleep,
    out: Callable[[str], None] = print,
) -> None:
    """Ask the pending questions, save the answers in path and print the result."""
    # All gold queries run first, so a broken one costs no model calls.
    questions = [
        {**q, "expected": gold_values(run_query(q["gold_sql"]))} if q["type"] == "sql" else q
        for q in questions
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    unavailable = 0
    for number, question in enumerate(_pending(questions, _read(path))):
        if number:
            sleep(delay)
        try:
            answer = agent.ask(question["question"])
        except QuotaExceeded as error:
            out(f"Stopped at {question['id']}: {error}. Run again later.")
            break
        except LLMUnavailable as error:
            # Not the model's answer, so neither saved nor counted as wrong.
            out(f"{question['id']}: not recorded, {error}")
            unavailable += 1
            if unavailable == MAX_UNAVAILABLE:
                out("Stopped: the model is unavailable.")
                break
            continue
        unavailable = 0
        record = {
            "id": question["id"],
            "type": question["type"],
            "question": question["question"],
            "model": model,
            "date": datetime.now().astimezone().isoformat(timespec="seconds"),
            "expected": question.get("expected"),
            "correct": grade(question, answer),
            **answer.model_dump(),
        }
        with path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(record, ensure_ascii=False) + "\n")
        out(f"{question['id']}: {'correct' if record['correct'] else 'wrong'}")
    _report(questions, _read(path), path.with_suffix(".summary.json"), model, out)


def _report(
    questions: list[dict],
    records: dict[str, dict],
    summary_path: Path,
    model: str,
    out: Callable[[str], None],
) -> None:
    left = len(_pending(questions, records))
    if left:
        # A summary of an older question set must not pass for the current one.
        summary_path.unlink(missing_ok=True)
        out(f"{left} questions left; no score until all are answered.")
        return
    by_type: dict[str, list[int]] = {}
    wrong = []
    for question in questions:
        # Graded again from the saved answer, so a fixed gold or scorer takes effect.
        ok = grade(question, AgentAnswer.model_validate(records[question["id"]]))
        counts = by_type.setdefault(question["type"], [0, 0])
        counts[0] += ok
        counts[1] += 1
        if not ok:
            wrong.append(question["id"])
    dates = sorted(records[q["id"]]["date"] for q in questions)
    summary = {
        "model": model,
        "first_answer": dates[0],
        "last_answer": dates[-1],
        "correct": len(questions) - len(wrong),
        "total": len(questions),
        "by_type": {k: {"correct": c, "total": t} for k, (c, t) in by_type.items()},
        "llm_calls": sum(records[q["id"]]["llm_calls"] for q in questions),
        "wrong": wrong,
    }
    summary_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    parts = ", ".join(f"{k} {c}/{t}" for k, (c, t) in by_type.items())
    out(f"{model}: {summary['correct']}/{summary['total']} ({parts})")
    out(f"LLM calls in the saved answers: {summary['llm_calls']}")
    if wrong:
        out(f"wrong: {', '.join(wrong)}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--set", choices=QUESTION_FILES, required=True, dest="name")
    parser.add_argument(
        "--delay", type=float, default=10, help="seconds between questions (default 10)"
    )
    args = parser.parse_args(argv)
    settings = get_settings()
    try:
        agent = build_agent(settings)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    safe_model = re.sub(r"[^\w.-]", "-", settings.gemini_model)
    evaluate(
        load_questions(args.name),
        agent,
        lambda query: sql_runner.run(settings.reader_dsn, query).rows,
        EVAL_DIR / "runs" / f"{args.name}-{safe_model}.jsonl",
        settings.gemini_model,
        args.delay,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
