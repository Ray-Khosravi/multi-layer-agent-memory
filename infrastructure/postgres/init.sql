-- Memora Travel — PostgreSQL initialization.
--
-- Runs once, the first time the postgres container initializes an empty data
-- directory. The database, user, and password are created by the container's
-- POSTGRES_* environment variables; this script only adds settings and
-- extensions the application relies on.
--
-- Schema tables are created by Alembic migrations (Phase 14), NOT here. Keeping
-- DDL in migrations means the schema is versioned and reproducible.

-- Ensure a sane default timezone for stored timestamps.
SET TIME ZONE 'UTC';

-- pgcrypto provides gen_random_uuid() and digest(), useful for audit hashing.
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- A lightweight marker so we can verify init ran (and when).
CREATE TABLE IF NOT EXISTS _bootstrap (
    id          integer PRIMARY KEY DEFAULT 1,
    initialized_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT single_row CHECK (id = 1)
);

INSERT INTO _bootstrap (id) VALUES (1)
ON CONFLICT (id) DO NOTHING;
