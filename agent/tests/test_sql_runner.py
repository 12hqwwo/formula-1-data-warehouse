import psycopg
import pytest

from f1_agent.agent import sql_runner
from f1_agent.agent.sql_guard import UnsafeSQL
from f1_agent.agent.sql_runner import run

pytestmark = pytest.mark.integration


def test_returns_columns_and_rows(reader_dsn):
    r = run(reader_dsn, "SELECT 1 AS a, 'x' AS b")
    assert (r.columns, r.rows, r.truncated) == (["a", "b"], [(1, "x")], False)


def test_percent_sign(reader_dsn):
    query = "SELECT count(*) FROM f1.dim_driver WHERE surname LIKE '%ton'"
    assert run(reader_dsn, query).rows[0][0] > 0


def test_truncates(reader_dsn):
    r = run(reader_dsn, "SELECT generate_series(1, 1000)")
    assert len(r.rows) == 200 and r.truncated


def test_exactly_max_rows_is_not_truncated(reader_dsn):
    r = run(reader_dsn, "SELECT generate_series(1, 200)")
    assert len(r.rows) == 200 and not r.truncated


def test_huge_result_is_not_buffered(reader_dsn):
    # Only max_rows + 1 rows may leave the server; a billion would never finish.
    r = run(reader_dsn, "SELECT generate_series(1, 1000000000)", max_rows=3)
    assert r.rows == [(1,), (2,), (3,)] and r.truncated


def test_timeout(reader_dsn):
    with pytest.raises(psycopg.errors.QueryCanceled):
        run(reader_dsn, "SELECT pg_sleep(3)", timeout_ms=200)


def test_query_cannot_lift_its_own_timeout(reader_dsn):
    query = "SELECT set_config('statement_timeout', '0', false), pg_sleep(3)"
    with pytest.raises(psycopg.errors.QueryCanceled):
        run(reader_dsn, query, timeout_ms=200)


def test_guard_runs_before_connecting():
    with pytest.raises(UnsafeSQL):
        run("host=invalid.invalid", "DELETE FROM f1.dim_driver")


@pytest.mark.parametrize(
    "query",
    ["SELECT 1; SELECT 2", "SELECT 1; COMMIT; SET statement_timeout = 0"],
)
def test_server_rejects_second_statement(reader_dsn, monkeypatch, query):
    """Still one statement if the parser and PostgreSQL ever disagree."""
    monkeypatch.setattr(sql_runner, "check", lambda q: None)
    with pytest.raises(psycopg.errors.SyntaxError):
        run(reader_dsn, query)


def test_transaction_is_read_only(reader_dsn):
    r = run(reader_dsn, "SELECT current_setting('transaction_read_only')")
    assert r.rows == [("on",)]


@pytest.mark.parametrize("function", ["pg_cancel_backend", "pg_terminate_backend"])
def test_cannot_signal_other_sessions(reader_dsn, function):
    # Aimed at its own session: the permission is the same as for any f1_reader session.
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        run(reader_dsn, f"SELECT {function}(pg_backend_pid())")


def test_temp_files_are_limited(reader_dsn):
    r = run(reader_dsn, "SELECT current_setting('temp_file_limit')")
    assert r.rows == [("256MB",)]
