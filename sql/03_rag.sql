-- Document chunks for search. Safe to run again.
-- Skipped on a server without pgvector, so the warehouse still works there.
DO $$
BEGIN
    IF EXISTS (SELECT FROM pg_available_extensions WHERE name = 'vector') THEN
        CREATE EXTENSION IF NOT EXISTS vector;

        CREATE TABLE IF NOT EXISTS rag.doc_chunk (
            chunk_id  integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            file      text        NOT NULL,
            heading   text        NOT NULL,
            content   text        NOT NULL,
            embedding vector(384) NOT NULL
        );
    ELSE
        RAISE NOTICE 'pgvector is not available: rag.doc_chunk was not created';
    END IF;
END
$$;
