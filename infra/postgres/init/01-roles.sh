#!/usr/bin/env bash
set -euo pipefail

: "${DB_MIGRATOR_PASSWORD:?DB_MIGRATOR_PASSWORD is required}"
: "${DB_APP_PASSWORD:?DB_APP_PASSWORD is required}"
: "${DB_CLEANUP_EXECUTOR_PASSWORD:?DB_CLEANUP_EXECUTOR_PASSWORD is required}"

# Development-only bootstrap. Passwords come from compose/.env and must never
# be reused for a production or Supabase environment.
psql \
  --username "$POSTGRES_USER" \
  --dbname postgres \
  --set ON_ERROR_STOP=1 \
  --set migrator_password="$DB_MIGRATOR_PASSWORD" \
  --set app_password="$DB_APP_PASSWORD" \
  --set cleanup_password="$DB_CLEANUP_EXECUTOR_PASSWORD" \
  <<'SQL'
CREATE ROLE dueboard_migrator
  LOGIN PASSWORD :'migrator_password'
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;

CREATE ROLE dueboard_app
  LOGIN PASSWORD :'app_password'
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;

-- Demo function owners are NOLOGIN and own only fixed SECURITY DEFINER
-- functions. The migrator may SET ROLE to them solely to assign function
-- ownership during migrations. It never inherits their privileges.
CREATE ROLE dueboard_demo_session
  NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT;
CREATE ROLE dueboard_demo_provisioner
  NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT;
CREATE ROLE dueboard_demo_cleanup
  NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT;

-- The cleanup executor can log in but has no table privileges. It can execute
-- only the cleanup function. Its password is supplied by the environment and is
-- never stored in the migration or repository.
CREATE ROLE dueboard_demo_cleanup_executor
  LOGIN PASSWORD :'cleanup_password'
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT;

GRANT dueboard_demo_session TO dueboard_migrator WITH INHERIT FALSE, SET TRUE;
GRANT dueboard_demo_provisioner TO dueboard_migrator WITH INHERIT FALSE, SET TRUE;
GRANT dueboard_demo_cleanup TO dueboard_migrator WITH INHERIT FALSE, SET TRUE;

CREATE DATABASE dueboard OWNER dueboard_migrator;
SQL

psql \
  --username "$POSTGRES_USER" \
  --dbname dueboard \
  --set ON_ERROR_STOP=1 <<'SQL'
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT CONNECT ON DATABASE dueboard TO dueboard_app;
GRANT CONNECT ON DATABASE dueboard TO dueboard_demo_cleanup_executor;
GRANT USAGE ON SCHEMA public TO dueboard_app;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO dueboard_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO dueboard_app;

ALTER DEFAULT PRIVILEGES FOR ROLE dueboard_migrator IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE ON TABLES TO dueboard_app;
ALTER DEFAULT PRIVILEGES FOR ROLE dueboard_migrator IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO dueboard_app;
SQL
