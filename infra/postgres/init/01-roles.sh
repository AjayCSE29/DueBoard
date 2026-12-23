#!/usr/bin/env bash
set -euo pipefail

: "${DB_MIGRATOR_PASSWORD:?DB_MIGRATOR_PASSWORD is required}"
: "${DB_APP_PASSWORD:?DB_APP_PASSWORD is required}"

# Development-only bootstrap. Passwords come from compose/.env and must never
# be reused for a production or Supabase environment.
psql \
  --username "$POSTGRES_USER" \
  --dbname postgres \
  --set ON_ERROR_STOP=1 \
  --set migrator_password="$DB_MIGRATOR_PASSWORD" \
  --set app_password="$DB_APP_PASSWORD" <<'SQL'
CREATE ROLE dueboard_migrator
  LOGIN PASSWORD :'migrator_password'
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;

CREATE ROLE dueboard_app
  LOGIN PASSWORD :'app_password'
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;

CREATE DATABASE dueboard OWNER dueboard_migrator;
SQL

psql \
  --username "$POSTGRES_USER" \
  --dbname dueboard \
  --set ON_ERROR_STOP=1 <<'SQL'
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT CONNECT ON DATABASE dueboard TO dueboard_app;
GRANT USAGE ON SCHEMA public TO dueboard_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO dueboard_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO dueboard_app;

ALTER DEFAULT PRIVILEGES FOR ROLE dueboard_migrator IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO dueboard_app;
ALTER DEFAULT PRIVILEGES FOR ROLE dueboard_migrator IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO dueboard_app;
SQL
