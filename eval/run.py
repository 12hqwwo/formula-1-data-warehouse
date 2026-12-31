"""Ask the agent the evaluation questions and report how many it answered correctly.

    python eval/run.py --set dev --delay 10

Each answer is saved at once. A new run skips the saved questions, so a run that
stopped on the quota can be finished later. A saved answer is asked again when the
question, the model, the code, the knowledge notes, the SQL or the data changed.
Answers are graded again every time, and the score is printed only when every
question has an answer. Exit code 2 means the run is not complete.

Read eval/README.md before publishing a score.
"""

import argparse
import hashlib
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
ROOT = EVAL_DIR.parent
# Everything that can change what the agent answers, apart from the model.
FINGERPRINTED = (
    "src/f1_agent/**/*.py",
    "sql/*.sql",
    "docs/knowledge/*.md",
    "data/*.csv",
    "pyproject.toml",
)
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


def fingerprint(model: str, root: Path = ROOT) -> str:
    """A hash of the model name and of the files behind the agent's answers."""
    digest = hashlib.sha256(model.encode())
    for pattern in FINGERPRINTED:
        for file in sorted(root.glob(pattern)):
            # Line endings differ between checkouts and change no answer.
            content = file.read_bytes().replace(b"\r\n", b"\n")
            digest.update(f"\0{file.relative_to(root).as_posix()}\0{len(content)}\0".encode())
            digest.update(content)
    return digest.hexdigest()[:16]


def _read(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    records = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue  # blank, or cut off when a run was killed
        records[record["id"]] = record
    return records


def _append(path: Path, record: dict) -> None:
    # A cut-off last line must not swallow the new record.
    content = path.read_bytes() if path.exists() else b""
    cut_off = content and not content.endswith(b"\n")
    with path.open("a", encoding="utf-8") as file:
        file.write(("\n" if cut_off else "") + json.dumps(record, ensure_ascii=False) + "\n")


def _pending(questions: list[dict], records: dict[str, dict], version: str) -> list[dict]:
    """Questions without a saved answer to this wording from this version of the agent."""

    def answered(question: dict) -> bool:
        record = records.get(question["id"], {})
        return (record.get("question"), record.get("fingerprint")) == (
            question["question"],
            version,
        )

    return [q for q in questions if not answered(q)]


def evaluate(
    questions: list[dict],
    agent,
    run_query: Callable[[str], list[tuple]],
    path: Path,
    model: str,
    version: str,
    delay: float,
    sleep: Callable[[float], None] = time.sleep,
    out: Callable[[str], None] = print,
) -> bool:
    """Ask the pending questions, save the answers in path and print the result.

    version is the fingerprint of the agent. Returns whether every question of the
    set now has an answer.
    """
    # All gold queries run first, so a broken one costs no model calls.
    questions = [
        {**q, "expected": gold_values(run_query(q["gold_sql"]))} if q["type"] == "sql" else q
        for q in questions
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    unavailable = 0
    for number, question in enumerate(_pending(questions, _read(path), version)):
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
            "fingerprint": version,
            "date": datetime.now().astimezone().isoformat(timespec="seconds"),
            "expected": question.get("expected"),
            "correct": grade(question, answer),
            **answer.model_dump(),
        }
        _append(path, record)
        out(f"{question['id']}: {'correct' if record['correct'] else 'wrong'}")
    summary_path = path.with_suffix(".summary.json")
    return _report(questions, _read(path), summary_path, model, version, out)


def _report(
    questions: list[dict],
    records: dict[str, dict],
    summary_path: Path,
    model: str,
    version: str,
    out: Callable[[str], None],
) -> bool:
    left = len(_pending(questions, records, version))
    if left:
        # A summary of an older question set must not pass for the current one.
        summary_path.unlink(missing_ok=True)
        out(f"{left} questions left; no score until all are answered.")
        return False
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
        "fingerprint": version,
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
    out(
        f"Automatic grade. Before publishing, read all {len(questions)} answers and report "
        "manual overrides separately, with reasons (eval/README.md)."
    )
    return True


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
    complete = evaluate(
        load_questions(args.name),
        agent,
        lambda query: sql_runner.run(settings.reader_dsn, query).rows,
        EVAL_DIR / "runs" / f"{args.name}-{safe_model}.jsonl",
        settings.gemini_model,
        fingerprint(settings.gemini_model),
        args.delay,
    )
    return 0 if complete else 2


if __name__ == "__main__":
    sys.exit(main())
