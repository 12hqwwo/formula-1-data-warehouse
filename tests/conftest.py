"""Fixtures for integration tests.

They work on their own database, f1_test, which is dropped and rebuilt once per
test session. No other database on the server is touched. The role f1_reader
belongs to the whole server, so its password is taken from READER_PASSWORD (the
same value the application uses) to avoid breaking an existing READER_DSN.
"""

import os
from pathlib import Path

import psycopg
import pytest
from dotenv import dotenv_values
from psycopg.conninfo import make_conninfo

from f1_agent.etl import load

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
TEST_DATABASE = "f1_test"


def _setting(name: str, default: str) -> str:
    """Read a value from the environment, then from .env."""
    return os.environ.get(name) or dotenv_values(ROOT / ".env").get(name) or default


def _reader_password() -> str:
    return _setting("READER_PASSWORD", "change-me-reader")


@pytest.fixture(scope="session")
def test_database() -> str:
    """Create an empty f1_test database and return its admin DSN."""
    admin_password = _setting("POSTGRES_PASSWORD", "change-me-admin")
    server = os.environ.get("TEST_ADMIN_DSN") or make_conninfo(
        host="127.0.0.1", port=5433, user="postgres", password=admin_password
    )
    try:
        conn = psycopg.connect(
            make_conninfo(server, dbname="postgres"), autocommit=True, connect_timeout=3
        )
    except psycopg.OperationalError as error:
        pytest.skip(f"PostgreSQL is not reachable (set TEST_ADMIN_DSN): {error}")
    with conn:
        conn.execute(f"DROP DATABASE IF EXISTS {TEST_DATABASE} WITH (FORCE)")
        conn.execute(f"CREATE DATABASE {TEST_DATABASE}")
    return make_conninfo(server, dbname=TEST_DATABASE)


@pytest.fixture(scope="session")
def loaded(test_database) -> dict[str, int]:
    """Apply the schema, load the CSV files and return the rows loaded per table."""
    with psycopg.connect(test_database, autocommit=True) as conn:
        load.apply_schema(conn, _reader_password())
        return load.load_all(conn, DATA)


@pytest.fixture
def admin_conn(test_database, loaded):
    with psycopg.connect(test_database, autocommit=True) as conn:
        yield conn


@pytest.fixture(scope="session")
def reader_dsn(test_database, loaded) -> str:
    return make_conninfo(test_database, user="f1_reader", password=_reader_password())
