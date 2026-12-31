"""Run one checked query as the read-only role."""

from dataclasses import dataclass

import psycopg

from f1_agent.agent.sql_guard import check


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[tuple]
    truncated: bool


def run(dsn: str, query: str, max_rows: int = 200, timeout_ms: int = 5000) -> QueryResult:
    """Check the query, then run it in its own read-only transaction.

    Raises UnsafeSQL if the check fails and psycopg.Error if PostgreSQL does.
    """
    check(query)
    with psycopg.connect(dsn, connect_timeout=5) as conn:
        conn.read_only = True
        # Always roll back, so nothing the query changed outlives it.
        with conn.transaction(force_rollback=True):
            conn.execute(
                "SELECT set_config('statement_timeout', %s, true)", [str(timeout_ms)]
            )
            # A named (server-side) cursor sends only the rows that are fetched,
            # and PostgreSQL refuses a second statement inside its DECLARE.
            with conn.cursor(name="f1_agent_query") as cursor:
                # No parameters, so "%" in the query is not a placeholder.
                cursor.execute(query)
                rows = cursor.fetchmany(max_rows + 1)
                columns = [column.name for column in cursor.description]
    return QueryResult(columns, rows[:max_rows], len(rows) > max_rows)
