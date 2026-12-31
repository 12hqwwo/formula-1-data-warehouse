-- Read-only role for the API. Safe to run again.
-- The password is set by load.apply_schema, never written in this file.
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'f1_reader') THEN
        CREATE ROLE f1_reader LOGIN;
    END IF;
END
$$;

-- Filled by the document index.
CREATE SCHEMA IF NOT EXISTS rag;

GRANT USAGE ON SCHEMA f1, rag TO f1_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA f1, rag TO f1_reader;

-- Tables that the same admin user creates later are readable too.
ALTER DEFAULT PRIVILEGES IN SCHEMA f1, rag GRANT SELECT ON TABLES TO f1_reader;

-- PostgreSQL lets every role (PUBLIC) write temporary tables and large objects.
-- Take that away, so the reader cannot create anything.
REVOKE EXECUTE ON FUNCTION
    pg_catalog.lo_creat(integer),
    pg_catalog.lo_create(oid),
    pg_catalog.lo_from_bytea(oid, bytea)
FROM PUBLIC;

DO $$
BEGIN
    EXECUTE format('REVOKE TEMPORARY ON DATABASE %I FROM PUBLIC', current_database());
END
$$;
