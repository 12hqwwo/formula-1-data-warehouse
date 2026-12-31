"""The three tools of the agent.

run_sql and search_docs return (content, artifact): the model reads the content,
the service reads the artifact to report what was really run and found.
"""

import json
from collections.abc import Callable
from typing import Annotated, Literal

import psycopg
from langchain_core.tools import BaseTool, tool
from pydantic import Field

from f1_agent.agent.sql_guard import UnsafeSQL
from f1_agent.agent.sql_runner import QueryResult
from f1_agent.rag.chunk import Chunk

MAX_CONTENT = 8000  # longest tool message the model gets, in characters
MAX_CELL = 500
MAX_CHUNK = 1800


def cut(text: str, limit: int = MAX_CONTENT) -> str:
    """Shorten text to at most limit characters, marking that it was cut."""
    return text if len(text) <= limit else text[: limit - 6] + " [cut]"


def _clean(text: str) -> str:
    """Replace lone surrogates, which cannot be sent to the model."""
    return text.encode("utf-8", "replace").decode("utf-8")


def _cell(value: object) -> str:
    return cut(json.dumps(value, default=str, ensure_ascii=False), MAX_CELL)


def format_result(result: QueryResult) -> str:
    """Write a query result as one JSON array per line, within MAX_CONTENT."""
    head = [f"{len(result.rows)} rows"]
    if result.truncated:
        head.append("result truncated: the query has more rows than were fetched")
    head.append("columns: " + cut(", ".join(result.columns), MAX_CONTENT // 4))
    text = "\n".join(head)
    for shown, row in enumerate(result.rows):
        line = "[" + ", ".join(_cell(value) for value in row) + "]"
        # The margin leaves room for the note about the rows left out.
        if len(text) + len(line) > MAX_CONTENT - 100:
            if shown:
                return f"{text}\n{len(result.rows) - shown} more rows not shown; narrow the query"
            return cut(f"{text}\n{line}")
        text = f"{text}\n{line}"
    return text


def build_tools(
    run_query: Callable[[str], QueryResult],
    search_docs: Callable[[str], list[Chunk]],
) -> list[BaseTool]:
    """Return run_sql, search_docs and finish, bound to the two data functions."""

    @tool("run_sql", response_format="content_and_artifact")
    def run_sql(query: str) -> tuple[str, str | None]:
        """Run one read-only PostgreSQL SELECT on the f1 schema and return its rows."""
        try:
            result = run_query(query)
        # UnicodeError and RecursionError: text the driver or the parser cannot take.
        except (UnsafeSQL, psycopg.Error, UnicodeError, RecursionError) as error:
            return cut(_clean(f"SQL error: {error}")), None
        return _clean(format_result(result)), query

    @tool("search_docs", response_format="content_and_artifact")
    def search(query: str) -> tuple[str, list[tuple[str, str]] | None]:
        """Search the project's notes on rules, metric definitions and data coverage.

        The notes are English only: write the query in English.
        """
        try:
            chunks = search_docs(query)
        except (psycopg.Error, UnicodeError) as error:
            return cut(_clean(f"Search error: {error}")), None
        if not chunks:
            return "no matching documents", None
        parts = [f"## {c.file}: {c.heading}\n{cut(c.text, MAX_CHUNK)}" for c in chunks]
        return cut(_clean("\n\n".join(parts))), [(c.file, c.heading) for c in chunks]

    @tool("finish", response_format="content_and_artifact")
    def finish(
        status: Literal["answered", "no_data", "out_of_scope"],
        answer: Annotated[str, Field(min_length=1)],
    ) -> tuple[str, dict[str, str]]:
        """Give the final answer. Call it alone, after reading the other tool results."""
        return "answer recorded", {"status": status, "answer": _clean(answer)}

    return [run_sql, search, finish]
