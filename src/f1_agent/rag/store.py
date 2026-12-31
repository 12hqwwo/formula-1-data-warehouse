"""Embed the knowledge documents, store them in pgvector and search them."""

from pathlib import Path

import psycopg
from pgvector import Vector

from f1_agent.rag.chunk import Chunk, split_markdown

MODEL_NAME = "BAAI/bge-small-en-v1.5"  # 384 dimensions, see sql/03_rag.sql


class Embedder:
    """Local embedding model; the first use downloads it."""

    def __init__(self):
        # Imported here: loading onnxruntime is slow and only this class needs it.
        import fastembed

        self.model = fastembed.TextEmbedding(model_name=MODEL_NAME)

    def embed_docs(self, texts: list[str]) -> list[list[float]]:
        return [vector.tolist() for vector in self.model.embed(texts)]

    def embed_query(self, text: str) -> list[float]:
        # query_embed adds the instruction this model expects in front of a question.
        return next(iter(self.model.query_embed(text))).tolist()


def index_docs(conn: psycopg.Connection, folder: Path, embedder: Embedder) -> int:
    """Replace all stored chunks with those of folder/*.md and return how many.

    Needs an admin connection. If the caller already has a transaction open,
    the caller must commit it.
    """
    chunks = [
        chunk
        for path in sorted(Path(folder).glob("*.md"))
        for chunk in split_markdown(path.name, path.read_text(encoding="utf-8"))
    ]
    if not chunks:
        raise FileNotFoundError(f"no documents to index in {folder}")
    # The heading is embedded too: it often holds the words of the question.
    vectors = embedder.embed_docs([f"{chunk.heading}\n{chunk.text}" for chunk in chunks])
    with conn.transaction():
        conn.execute("DELETE FROM rag.doc_chunk")
        for chunk, vector in zip(chunks, vectors, strict=True):
            conn.execute(
                "INSERT INTO rag.doc_chunk (file, heading, content, embedding)"
                " VALUES (%s, %s, %s, %s::vector)",
                (chunk.file, chunk.heading, chunk.text, Vector(vector).to_text()),
            )
    return len(chunks)


def search(conn: psycopg.Connection, query: str, embedder: Embedder, k: int = 4) -> list[Chunk]:
    """Return the k chunks closest to the query by cosine distance, best first."""
    rows = conn.execute(
        "SELECT file, heading, content FROM rag.doc_chunk"
        " ORDER BY embedding <=> %s::vector LIMIT %s",
        (Vector(embedder.embed_query(query)).to_text(), k),
    ).fetchall()
    return [Chunk(*row) for row in rows]
