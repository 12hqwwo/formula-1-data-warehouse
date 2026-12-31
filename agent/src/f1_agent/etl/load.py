"""Create the warehouse schema and load the CSV files into PostgreSQL."""

from decimal import Decimal
from pathlib import Path

import psycopg
from psycopg import sql

from f1_agent.etl.transform import TABLES, read_rows

SQL_DIR = Path(__file__).resolve().parents[3] / "sql"
READER_ROLE = "f1_reader"
EXPECTED_POINTS = {
    "fact_race_result": Decimal("53187.05"),
    "fact_sprint_result": Decimal("558"),
}


class ValidationError(Exception):
    """The loaded data does not match what the CSV files should contain."""


def apply_schema(conn: psycopg.Connection, reader_password: str) -> None:
    """Run every sql/*.sql file in name order and set the reader password."""
    if not reader_password:
        raise ValueError("the reader password must not be empty")
    files = sorted(SQL_DIR.glob("*.sql"))
    if not files:
        raise FileNotFoundError(f"no SQL files in {SQL_DIR}")
    with conn.transaction():
        for file in files:
            conn.execute(file.read_text(encoding="utf-8"))
        # Hash on the client, so the plain password never reaches the server log.
        hashed = conn.pgconn.encrypt_password(
            reader_password.encode(), READER_ROLE.encode(), b"scram-sha-256"
        ).decode()
        # ALTER ROLE takes no query parameters; sql.Literal does the quoting.
        conn.execute(
            sql.SQL("ALTER ROLE {} PASSWORD {}").format(
                sql.Identifier(READER_ROLE), sql.Literal(hashed)
            )
        )


def load_all(conn: psycopg.Connection, data_dir: Path) -> dict[str, int]:
    """Replace all warehouse rows with the CSV content in one transaction.

    Returns the number of rows loaded per table. On any error the old data stays.
    If the caller already has a transaction open, the caller must commit it.
    """
    loaded = {}
    with conn.transaction(), conn.cursor() as cursor:
        tables = sql.SQL(", ").join(sql.Identifier("f1", spec.table) for spec in TABLES)
        cursor.execute(sql.SQL("TRUNCATE {}").format(tables))
        # TABLES lists dimensions before facts, so foreign keys are satisfied.
        for spec in TABLES:
            statement = sql.SQL("COPY {} ({}) FROM STDIN").format(
                sql.Identifier("f1", spec.table),
                sql.SQL(", ").join(sql.Identifier(target) for target, _, _ in spec.columns),
            )
            with cursor.copy(statement) as copy:
                for row in read_rows(spec, data_dir):
                    copy.write_row(row)
            loaded[spec.table] = cursor.rowcount
        validate(conn)
    return loaded


def validate(conn: psycopg.Connection) -> None:
    """Check row counts and point totals; foreign keys are checked by the database."""
    problems = []
    for spec in TABLES:
        query = sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier("f1", spec.table))
        rows = conn.execute(query).fetchone()[0]
        if rows != spec.expected_rows:
            problems.append(f"{spec.table}: {rows} rows, expected {spec.expected_rows}")
    for table, expected in EXPECTED_POINTS.items():
        query = sql.SQL("SELECT sum(points) FROM {}").format(sql.Identifier("f1", table))
        total = conn.execute(query).fetchone()[0]
        if total != expected:
            problems.append(f"{table}: {total} points, expected {expected}")
    if problems:
        raise ValidationError("; ".join(problems))
