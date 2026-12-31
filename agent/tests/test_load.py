from decimal import Decimal

import psycopg
import pytest
from conftest import DATA

from f1_agent.etl import load
from f1_agent.etl.transform import TABLES

pytestmark = pytest.mark.integration


def scalar(conn, query):
    return conn.execute(query).fetchone()[0]


@pytest.fixture
def reader_conn(reader_dsn):
    with psycopg.connect(reader_dsn, autocommit=True) as conn:
        yield conn


def test_row_counts(loaded, admin_conn):
    expected = {spec.table: spec.expected_rows for spec in TABLES}
    assert loaded == expected
    for table, rows in expected.items():
        assert scalar(admin_conn, f"SELECT count(*) FROM f1.{table}") == rows, table


def test_points_totals(admin_conn):
    assert scalar(admin_conn, "SELECT sum(points) FROM f1.fact_race_result") == Decimal("53187.05")
    assert scalar(admin_conn, "SELECT sum(points) FROM f1.fact_sprint_result") == 558


def test_reload_is_idempotent(admin_conn):
    assert load.load_all(admin_conn, DATA) == load.load_all(admin_conn, DATA)
    assert scalar(admin_conn, "SELECT count(*) FROM f1.fact_race_result") == 26759


def test_failed_load_keeps_old_data(admin_conn, monkeypatch):
    def reject(conn):
        raise load.ValidationError("rejected by test")

    # A marker that a committed reload would overwrite with the CSV value.
    admin_conn.execute("UPDATE f1.dim_status SET status = 'marker' WHERE status_id = 1")
    try:
        with monkeypatch.context() as patch:
            patch.setattr(load, "validate", reject)
            with pytest.raises(load.ValidationError):
                load.load_all(admin_conn, DATA)
        query = "SELECT status FROM f1.dim_status WHERE status_id = 1"
        assert scalar(admin_conn, query) == "marker"
    finally:
        load.load_all(admin_conn, DATA)


@pytest.mark.parametrize(
    "change",
    [
        "DELETE FROM f1.fact_pit_stop WHERE stop = 1",
        "UPDATE f1.fact_race_result SET points = points + 1 WHERE result_id = 1",
        "UPDATE f1.fact_sprint_result SET points = points + 1 WHERE result_id = 1",
    ],
)
def test_validate_rejects_wrong_data(admin_conn, change):
    with admin_conn.transaction(force_rollback=True):
        admin_conn.execute(change)
        with pytest.raises(load.ValidationError):
            load.validate(admin_conn)


def test_schema_can_be_applied_again(admin_conn, reader_dsn):
    password = psycopg.conninfo.conninfo_to_dict(reader_dsn)["password"]
    load.apply_schema(admin_conn, password)
    load.apply_schema(admin_conn, password)
    assert scalar(admin_conn, "SELECT count(*) FROM f1.fact_race_result") == 26759


def test_password_with_quotes_is_not_run_as_sql(admin_conn, reader_dsn):
    password = psycopg.conninfo.conninfo_to_dict(reader_dsn)["password"]
    try:
        load.apply_schema(admin_conn, "x'; ALTER ROLE f1_reader SUPERUSER; --")
        assert not scalar(admin_conn, "SELECT rolsuper FROM pg_roles WHERE rolname = 'f1_reader'")
        stored = scalar(admin_conn, "SELECT rolpassword FROM pg_authid WHERE rolname = 'f1_reader'")
        assert stored.startswith("SCRAM-SHA-256$")
    finally:
        load.apply_schema(admin_conn, password)


def test_empty_password_is_refused(admin_conn):
    with pytest.raises(ValueError):
        load.apply_schema(admin_conn, "")


@pytest.mark.parametrize(
    "statement",
    [
        "DELETE FROM f1.dim_status",
        "UPDATE f1.dim_status SET status = 'x'",
        "INSERT INTO f1.dim_status VALUES (9999, 'x')",
        "TRUNCATE f1.dim_status",
        "CREATE TABLE f1.extra (x int)",
        "CREATE TABLE rag.extra (x int)",
        "CREATE TABLE public.extra (x int)",
        "CREATE TEMP TABLE extra (x int)",
        "SELECT lo_creat(-1)",
        "SELECT lo_create(0)",
        "SELECT lo_from_bytea(0, 'x')",
    ],
)
def test_reader_cannot_write(reader_conn, statement):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        reader_conn.execute(statement)


@pytest.mark.parametrize("schema", ["f1", "rag"])
def test_reader_can_read_tables_created_later(admin_conn, reader_conn, schema):
    admin_conn.execute(f"CREATE TABLE {schema}.later (x int)")
    try:
        assert scalar(reader_conn, f"SELECT count(*) FROM {schema}.later") == 0
    finally:
        admin_conn.execute(f"DROP TABLE {schema}.later")


def test_unaccent(reader_conn):
    query = "SELECT count(*) FROM f1.dim_driver WHERE unaccent(surname) = 'Perez'"
    assert scalar(reader_conn, query) >= 1


@pytest.mark.parametrize(
    "table, column",
    [
        ("fact_race_result", "grid"),
        ("fact_race_result", "position"),
        ("fact_race_result", "fastest_lap_speed"),
        ("fact_race_result", "fastest_lap_rank"),
        ("fact_sprint_result", "grid"),
        ("fact_sprint_result", "position"),
        ("fact_pit_stop", "duration_ms"),
        ("fact_driver_standing", "points"),
        ("fact_constructor_standing", "points"),
    ],
)
def test_confusing_columns_are_commented(admin_conn, table, column):
    query = """
        SELECT col_description(attrelid, attnum) FROM pg_attribute
        WHERE attrelid = %s::regclass AND attname = %s
    """
    assert admin_conn.execute(query, (f"f1.{table}", column)).fetchone()[0]
