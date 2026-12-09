-- Runs once when the Postgres volume is first created.
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
-- Separate database for the pytest suite.
CREATE DATABASE tenderpulse_test OWNER tenderpulse;
\c tenderpulse_test
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
