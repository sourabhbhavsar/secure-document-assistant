-- Runs once, as the owner, when the database is first created.
CREATE EXTENSION IF NOT EXISTS vector;

-- The role the API connects as. It is not a superuser, owns no tables and cannot bypass
-- row-level security. A superuser or table owner would silently skip the policies.
-- The password is for local development only.
CREATE ROLE app LOGIN PASSWORD 'change-me' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
