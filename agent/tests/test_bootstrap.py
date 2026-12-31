"""The one-shot setup command: order, exit codes and reruns."""

import psycopg
import pytest

from conftest import _reader_password
from f1_agent import bootstrap


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)  # so that no .env file is read
    monkeypatch.setenv("ADMIN_DSN", "postgresql://postgres:admin-secret@nowhere/f1")
    monkeypatch.setenv("READER_PASSWORD", "reader-secret")


@pytest.fixture
def steps(monkeypatch, env):
    """Replace the database and the three steps; return the calls made."""
    calls = []

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            calls.append(("close",))

    conn = Connection()

    def connect(dsn, **kwargs):
        calls.append(("connect", dsn, kwargs["autocommit"]))
        return conn

    def apply_schema(used, password):
        calls.append(("schema", used is conn, password))

    def load_all(used, folder):
        calls.append(("load", used is conn, folder))
        return {"dim_driver": 861}

    def index_docs(used, folder, embedder):
        calls.append(("index", used is conn, folder, embedder))
        return 7

    monkeypatch.setattr(psycopg, "connect", connect)
    monkeypatch.setattr(bootstrap, "apply_schema", apply_schema)
    monkeypatch.setattr(bootstrap, "load_all", load_all)
    monkeypatch.setattr(bootstrap, "index_docs", index_docs)
    monkeypatch.setattr(bootstrap, "Embedder", lambda: "embedder")
    return calls


def test_runs_schema_load_and_index_on_the_admin_connection(steps):
    assert bootstrap.main() == 0
    assert steps == [
        ("connect", "postgresql://postgres:admin-secret@nowhere/f1", True),
        ("schema", True, "reader-secret"),
        ("load", True, bootstrap.DATA_DIR),
        ("index", True, bootstrap.KNOWLEDGE_DIR, "embedder"),
        ("close",),
    ]


def test_default_folders_exist():
    assert (bootstrap.DATA_DIR / "results.csv").is_file()
    assert (bootstrap.KNOWLEDGE_DIR / "schema.md").is_file()


@pytest.mark.parametrize("step", ["apply_schema", "load_all", "index_docs", "Embedder"])
def test_a_failing_step_gives_exit_code_1(steps, monkeypatch, caplog, step):
    def fail(*args):
        raise RuntimeError("boom")

    monkeypatch.setattr(bootstrap, step, fail)
    assert bootstrap.main() == 1
    assert "RuntimeError: boom" in caplog.text
    assert "secret" not in caplog.text


@pytest.mark.parametrize("name", ["ADMIN_DSN", "READER_PASSWORD"])
def test_missing_setting_gives_exit_code_1(steps, monkeypatch, caplog, name):
    monkeypatch.delenv(name)
    assert bootstrap.main() == 1
    assert name in caplog.text
    assert steps == []


def test_a_malformed_dsn_is_not_logged(env, monkeypatch, caplog):
    monkeypatch.setenv("ADMIN_DSN", "postgresql://postgres:admin%secret@nowhere/f1")
    assert bootstrap.main() == 1
    assert "ADMIN_DSN" in caplog.text
    assert "secret" not in caplog.text


@pytest.mark.integration
def test_can_run_twice_on_a_real_database(env, monkeypatch, test_database, loaded):
    # The index step needs pgvector and the model, so it is replaced here.
    monkeypatch.setenv("ADMIN_DSN", test_database)
    monkeypatch.setenv("READER_PASSWORD", _reader_password())
    monkeypatch.setattr(bootstrap, "index_docs", lambda conn, folder, embedder: 0)
    monkeypatch.setattr(bootstrap, "Embedder", lambda: None)
    assert bootstrap.main() == 0
    assert bootstrap.main() == 0
    with psycopg.connect(test_database) as conn:
        assert conn.execute("SELECT count(*) FROM f1.dim_driver").fetchone()[0] == 861
