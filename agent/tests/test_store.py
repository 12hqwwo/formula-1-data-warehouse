from contextlib import contextmanager
from pathlib import Path

import fastembed
import psycopg
import pytest

from f1_agent.rag.chunk import Chunk
from f1_agent.rag.store import Embedder, index_docs, search

KNOWLEDGE = Path(__file__).resolve().parents[1] / "docs" / "knowledge"


class FakeEmbedder:
    def embed_docs(self, texts):
        self.texts = list(texts)
        return [[float(i), 0.0] for i, _ in enumerate(self.texts)]

    def embed_query(self, text):
        return [1.0, 0.5]


class FakeConnection:
    """Records the SQL that would run; no database needed."""

    def __init__(self, rows=()):
        self.log = []
        self.rows = list(rows)

    @contextmanager
    def transaction(self):
        self.log.append(("BEGIN", None))
        yield
        self.log.append(("COMMIT", None))

    def execute(self, query, params=None):
        self.log.append((query, params))
        return self

    def fetchall(self):
        return self.rows


def test_embedder_uses_query_embedding_for_questions(monkeypatch):
    class FakeModel:
        def __init__(self, model_name):
            self.name = model_name

        def embed(self, texts):
            return (FakeVector([1.0]) for _ in texts)

        def query_embed(self, text):
            return iter([FakeVector([2.0])])

    class FakeVector(list):
        def tolist(self):
            return list(self)

    monkeypatch.setattr(fastembed, "TextEmbedding", FakeModel)
    embedder = Embedder()
    assert embedder.model.name == "BAAI/bge-small-en-v1.5"
    assert embedder.embed_docs(["a", "b"]) == [[1.0], [1.0]]
    assert embedder.embed_query("q") == [2.0]


def test_index_replaces_all_rows_in_one_transaction(tmp_path):
    (tmp_path / "a.md").write_text("## One\nx\n## Two\ny", encoding="utf-8")
    conn, embedder = FakeConnection(), FakeEmbedder()

    assert index_docs(conn, tmp_path, embedder) == 2

    assert embedder.texts == ["One\nx", "Two\ny"]
    statements = [query.split()[0] for query, _ in conn.log]
    assert statements == ["BEGIN", "DELETE", "INSERT", "INSERT", "COMMIT"]
    assert conn.log[2][1] == ("a.md", "One", "x", "[0.0,0.0]")


def test_index_of_an_empty_folder_keeps_the_old_rows(tmp_path):
    conn = FakeConnection()
    with pytest.raises(FileNotFoundError):
        index_docs(conn, tmp_path, FakeEmbedder())
    assert conn.log == []


def test_search_orders_by_cosine_distance():
    conn = FakeConnection(rows=[("a.md", "One", "x")])

    assert search(conn, "q", FakeEmbedder(), k=2) == [Chunk("a.md", "One", "x")]

    query, params = conn.log[0]
    assert "<=>" in query
    assert params == ("[1.0,0.5]", 2)


@pytest.fixture(scope="module")
def vector_database(test_database, loaded):
    """Admin DSN of the test database, or skip when pgvector is missing."""
    with psycopg.connect(test_database) as conn:
        available = conn.execute(
            "SELECT 1 FROM pg_available_extensions WHERE name = 'vector'"
        ).fetchone()
    if not available:
        pytest.skip("the PostgreSQL server has no pgvector extension (vector)")
    return test_database


@pytest.fixture(scope="module")
def embedder():
    return Embedder()


@pytest.fixture(scope="module")
def indexed(vector_database, embedder):
    with psycopg.connect(vector_database, autocommit=True) as conn:
        return index_docs(conn, KNOWLEDGE, embedder)


@pytest.mark.integration
def test_doc_chunk_table_exists_only_with_pgvector(admin_conn):
    available, table = admin_conn.execute(
        "SELECT EXISTS (SELECT FROM pg_available_extensions WHERE name = 'vector'),"
        " to_regclass('rag.doc_chunk') IS NOT NULL"
    ).fetchone()
    assert table == available


@pytest.mark.integration
@pytest.mark.parametrize(
    "q,file",
    [
        ("How many points for a win in 1995?", "scoring_rules.md"),
        ("What counts as a podium?", "metrics.md"),
        ("From which year is pit stop data available?", "data_coverage.md"),
    ],
)
def test_search_finds_right_file(vector_database, indexed, reader_dsn, embedder, q, file):
    with psycopg.connect(reader_dsn) as conn:
        assert file in {c.file for c in search(conn, q, embedder)}


@pytest.mark.integration
def test_reindex_does_not_duplicate(vector_database, embedder):
    with psycopg.connect(vector_database, autocommit=True) as conn:
        first = index_docs(conn, KNOWLEDGE, embedder)
        second = index_docs(conn, KNOWLEDGE, embedder)
        stored = conn.execute("SELECT count(*) FROM rag.doc_chunk").fetchone()[0]
    assert first == second == stored
