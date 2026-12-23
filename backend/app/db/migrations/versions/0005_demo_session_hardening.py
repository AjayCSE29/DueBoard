"""Harden demo session issuance and cleanup functions.

Revision ID: 0005_demo_session_hardening
Revises: 0004_demo_authorization
Create Date: 2026-12-23 00:00:00+00:00

The API layer is trusted to choose stricter demo limits, but the database is
authoritative. Session issuance now rejects any per-IP window/limit, active
session limit, or daily limit above the ADR 0019 ceilings. Cleanup uses database
time internally; the caller can only choose a bounded batch size.

This migration never modifies 0004. Its downgrade restores the exact 0004
function signatures and bodies so the migration pair is reversible.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0005_demo_session_hardening"
down_revision: str | None = "0004_demo_authorization"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CREATE_SIGNATURE = (
    "app.create_demo_session(text, timestamptz, text, text, integer, integer, integer, integer)"
)
CLEANUP_LEGACY_SIGNATURE = "app.cleanup_demo_sessions(integer, timestamptz)"
CLEANUP_HARDENED_SIGNATURE = "app.cleanup_demo_sessions(integer)"

LEGACY_CREATE_DEMO_SESSION = r"""CREATE FUNCTION app.create_demo_session(
    p_token_hash text,
    p_expires_at timestamptz,
    p_ip_hash text,
    p_seed_version text,
    p_ip_window_seconds integer DEFAULT 900,
    p_ip_limit integer DEFAULT 5,
    p_active_limit integer DEFAULT 50,
    p_daily_limit integer DEFAULT 500
) RETURNS TABLE (
    session_id uuid,
    workspace_id uuid,
    expires_at timestamptz,
    seed_version text
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog
AS $$
DECLARE
    v_workspace_id uuid;
    v_session_id uuid := gen_random_uuid();
    v_window_start timestamptz;
    v_window_count integer;
    v_active_count bigint;
    v_daily_count bigint;
BEGIN
    IF p_token_hash IS NULL OR p_token_hash !~ '^[0-9a-f]{64}$' THEN
        RAISE EXCEPTION 'token hash must be 64 lowercase hex characters'
            USING ERRCODE = '22023';
    END IF;
    IF p_ip_hash IS NULL OR p_ip_hash !~ '^[0-9a-f]{64}$' THEN
        RAISE EXCEPTION 'ip hash must be 64 lowercase hex characters'
            USING ERRCODE = '22023';
    END IF;
    IF p_expires_at IS NULL
       OR p_expires_at <= now()
       OR p_expires_at > now() + interval '30 minutes' THEN
        RAISE EXCEPTION 'demo session expiry must be within the next 30 minutes'
            USING ERRCODE = '22023';
    END IF;
    IF p_seed_version IS NULL OR p_seed_version = '' THEN
        RAISE EXCEPTION 'demo seed version is required'
            USING ERRCODE = '22023';
    END IF;
    IF p_ip_window_seconds IS NULL OR p_ip_window_seconds <= 0
       OR p_ip_limit IS NULL OR p_ip_limit <= 0
       OR p_active_limit IS NULL OR p_active_limit <= 0
       OR p_daily_limit IS NULL OR p_daily_limit <= 0 THEN
        RAISE EXCEPTION 'demo rate limit parameters must be positive'
            USING ERRCODE = '22023';
    END IF;

    PERFORM pg_advisory_xact_lock(
        hashtextextended('dueboard.demo.issuance', 0)
    );

    SELECT count(*) INTO v_active_count
    FROM public.demo_sessions d
    WHERE d.status = 'active' AND d.expires_at > now();
    IF v_active_count >= p_active_limit THEN
        RAISE EXCEPTION 'demo active session capacity reached'
            USING ERRCODE = '53400';
    END IF;

    SELECT COALESCE(sum(e.issue_count), 0) INTO v_daily_count
    FROM public.demo_issuance_events e
    WHERE e.window_start >= date_trunc('day', now());
    IF v_daily_count >= p_daily_limit THEN
        RAISE EXCEPTION 'demo daily issuance capacity reached'
            USING ERRCODE = '53400';
    END IF;

    v_window_start := to_timestamp(
        (
            floor(extract(epoch FROM now()) / p_ip_window_seconds)
            * p_ip_window_seconds
        )::double precision
    );

    INSERT INTO public.demo_issuance_events AS e (
        ip_hash, window_start, issue_count
    ) VALUES (
        p_ip_hash, v_window_start, 1
    )
    ON CONFLICT (ip_hash, window_start)
    DO UPDATE SET
        issue_count = e.issue_count + 1,
        updated_at = now()
    RETURNING e.issue_count INTO v_window_count;

    IF v_window_count > p_ip_limit THEN
        RAISE EXCEPTION 'demo issuance rate limit exceeded'
            USING ERRCODE = '53400';
    END IF;

    v_workspace_id := app.clone_demo_workspace(p_seed_version);
    IF v_workspace_id IS NULL
       OR NOT app.is_demo_workspace(v_workspace_id) THEN
        RAISE EXCEPTION 'demo workspace verification failed'
            USING ERRCODE = '55000';
    END IF;

    INSERT INTO public.demo_sessions (
        id, token_hash, workspace_id, seed_version, status,
        expires_at, created_ip_hash
    ) VALUES (
        v_session_id, p_token_hash, v_workspace_id, p_seed_version,
        'active', p_expires_at, p_ip_hash
    );

    RETURN QUERY SELECT
        v_session_id, v_workspace_id, p_expires_at, p_seed_version;
END
$$"""

HARDENED_CREATE_DEMO_SESSION = r"""CREATE FUNCTION app.create_demo_session(
    p_token_hash text,
    p_expires_at timestamptz,
    p_ip_hash text,
    p_seed_version text,
    p_ip_window_seconds integer DEFAULT 900,
    p_ip_limit integer DEFAULT 5,
    p_active_limit integer DEFAULT 50,
    p_daily_limit integer DEFAULT 500
) RETURNS TABLE (
    session_id uuid,
    workspace_id uuid,
    expires_at timestamptz,
    seed_version text
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog
AS $$
DECLARE
    v_workspace_id uuid;
    v_session_id uuid := gen_random_uuid();
    v_window_start timestamptz;
    v_window_count integer;
    v_active_count bigint;
    v_daily_count bigint;
BEGIN
    IF p_token_hash IS NULL OR p_token_hash !~ '^[0-9a-f]{64}$' THEN
        RAISE EXCEPTION 'token hash must be 64 lowercase hex characters'
            USING ERRCODE = '22023';
    END IF;
    IF p_ip_hash IS NULL OR p_ip_hash !~ '^[0-9a-f]{64}$' THEN
        RAISE EXCEPTION 'ip hash must be 64 lowercase hex characters'
            USING ERRCODE = '22023';
    END IF;
    IF p_expires_at IS NULL
       OR p_expires_at <= now()
       OR p_expires_at > now() + interval '30 minutes' THEN
        RAISE EXCEPTION 'demo session expiry must be within the next 30 minutes'
            USING ERRCODE = '22023';
    END IF;
    IF p_seed_version IS NULL OR p_seed_version = '' THEN
        RAISE EXCEPTION 'demo seed version is required'
            USING ERRCODE = '22023';
    END IF;
    IF p_ip_window_seconds IS NULL
       OR p_ip_window_seconds <= 0
       OR p_ip_window_seconds > 900 THEN
        RAISE EXCEPTION 'demo IP window must be between 1 and 900 seconds'
            USING ERRCODE = '22023';
    END IF;
    IF p_ip_limit IS NULL OR p_ip_limit <= 0 OR p_ip_limit > 5 THEN
        RAISE EXCEPTION 'demo per-IP limit must be between 1 and 5'
            USING ERRCODE = '22023';
    END IF;
    IF p_active_limit IS NULL OR p_active_limit <= 0 OR p_active_limit > 50 THEN
        RAISE EXCEPTION 'demo active-session limit must be between 1 and 50'
            USING ERRCODE = '22023';
    END IF;
    IF p_daily_limit IS NULL OR p_daily_limit <= 0 OR p_daily_limit > 500 THEN
        RAISE EXCEPTION 'demo daily limit must be between 1 and 500'
            USING ERRCODE = '22023';
    END IF;

    PERFORM pg_advisory_xact_lock(
        hashtextextended('dueboard.demo.issuance', 0)
    );

    SELECT count(*) INTO v_active_count
    FROM public.demo_sessions d
    WHERE d.status = 'active' AND d.expires_at > now();
    IF v_active_count >= p_active_limit THEN
        RAISE EXCEPTION 'demo active session capacity reached'
            USING ERRCODE = '53400';
    END IF;

    SELECT COALESCE(sum(e.issue_count), 0) INTO v_daily_count
    FROM public.demo_issuance_events e
    WHERE e.window_start >= date_trunc('day', now());
    IF v_daily_count >= p_daily_limit THEN
        RAISE EXCEPTION 'demo daily issuance capacity reached'
            USING ERRCODE = '53400';
    END IF;

    v_window_start := to_timestamp(
        (
            floor(extract(epoch FROM now()) / p_ip_window_seconds)
            * p_ip_window_seconds
        )::double precision
    );

    INSERT INTO public.demo_issuance_events AS e (
        ip_hash, window_start, issue_count
    ) VALUES (
        p_ip_hash, v_window_start, 1
    )
    ON CONFLICT (ip_hash, window_start)
    DO UPDATE SET
        issue_count = e.issue_count + 1,
        updated_at = now()
    RETURNING e.issue_count INTO v_window_count;

    IF v_window_count > p_ip_limit THEN
        RAISE EXCEPTION 'demo issuance rate limit exceeded'
            USING ERRCODE = '53400';
    END IF;

    v_workspace_id := app.clone_demo_workspace(p_seed_version);
    IF v_workspace_id IS NULL
       OR NOT app.is_demo_workspace(v_workspace_id) THEN
        RAISE EXCEPTION 'demo workspace verification failed'
            USING ERRCODE = '55000';
    END IF;

    INSERT INTO public.demo_sessions (
        id, token_hash, workspace_id, seed_version, status,
        expires_at, created_ip_hash
    ) VALUES (
        v_session_id, p_token_hash, v_workspace_id, p_seed_version,
        'active', p_expires_at, p_ip_hash
    );

    RETURN QUERY SELECT
        v_session_id, v_workspace_id, p_expires_at, p_seed_version;
END
$$"""

LEGACY_CLEANUP_DEMO_SESSIONS = r"""CREATE FUNCTION app.cleanup_demo_sessions(
    p_batch_size integer DEFAULT 100,
    p_now timestamptz DEFAULT now()
) RETURNS integer
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog
AS $$
DECLARE
    v_deleted integer := 0;
    v_rows integer;
    v_session record;
BEGIN
    IF p_batch_size IS NULL OR p_batch_size < 1 OR p_batch_size > 1000 THEN
        RAISE EXCEPTION 'cleanup batch size must be between 1 and 1000'
            USING ERRCODE = '22023';
    END IF;
    IF p_now IS NULL THEN
        RAISE EXCEPTION 'cleanup timestamp is required'
            USING ERRCODE = '22023';
    END IF;

    UPDATE public.demo_sessions d
    SET status = 'expired',
        updated_at = now()
    WHERE d.status = 'active'
      AND d.expires_at <= p_now;

    FOR v_session IN
        SELECT d.id, d.workspace_id
        FROM public.demo_sessions d
        WHERE d.status IN ('expired', 'revoked')
        ORDER BY d.expires_at
        LIMIT p_batch_size
        FOR UPDATE SKIP LOCKED
    LOOP
        IF app.is_demo_workspace(v_session.workspace_id) THEN
            DELETE FROM public.workspaces w
            WHERE w.id = v_session.workspace_id
              AND w.is_demo = true;
            GET DIAGNOSTICS v_rows = ROW_COUNT;
            IF v_rows > 0 THEN
                v_deleted := v_deleted + 1;
            ELSE
                UPDATE public.demo_sessions d
                SET cleanup_attempts = d.cleanup_attempts + 1,
                    last_cleanup_error = 'demo workspace delete was denied'
                WHERE d.id = v_session.id;
            END IF;
        ELSE
            UPDATE public.demo_sessions d
            SET cleanup_attempts = d.cleanup_attempts + 1,
                last_cleanup_error = 'session is not bound to a demo workspace'
            WHERE d.id = v_session.id;
        END IF;
    END LOOP;

    DELETE FROM public.demo_issuance_events e
    WHERE e.window_start < p_now - interval '2 days';

    RETURN v_deleted;
END
$$"""

HARDENED_CLEANUP_DEMO_SESSIONS = r"""CREATE FUNCTION app.cleanup_demo_sessions(
    p_batch_size integer DEFAULT 100
) RETURNS integer
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog
AS $$
DECLARE
    v_deleted integer := 0;
    v_rows integer;
    v_session record;
    v_now timestamptz := now();
BEGIN
    IF p_batch_size IS NULL OR p_batch_size < 1 OR p_batch_size > 1000 THEN
        RAISE EXCEPTION 'cleanup batch size must be between 1 and 1000'
            USING ERRCODE = '22023';
    END IF;
    UPDATE public.demo_sessions d
    SET status = 'expired',
        updated_at = now()
    WHERE d.status = 'active'
      AND d.expires_at <= v_now;

    FOR v_session IN
        SELECT d.id, d.workspace_id
        FROM public.demo_sessions d
        WHERE d.status IN ('expired', 'revoked')
        ORDER BY d.expires_at
        LIMIT p_batch_size
        FOR UPDATE SKIP LOCKED
    LOOP
        IF app.is_demo_workspace(v_session.workspace_id) THEN
            DELETE FROM public.workspaces w
            WHERE w.id = v_session.workspace_id
              AND w.is_demo = true;
            GET DIAGNOSTICS v_rows = ROW_COUNT;
            IF v_rows > 0 THEN
                v_deleted := v_deleted + 1;
            ELSE
                UPDATE public.demo_sessions d
                SET cleanup_attempts = d.cleanup_attempts + 1,
                    last_cleanup_error = 'demo workspace delete was denied'
                WHERE d.id = v_session.id;
            END IF;
        ELSE
            UPDATE public.demo_sessions d
            SET cleanup_attempts = d.cleanup_attempts + 1,
                last_cleanup_error = 'session is not bound to a demo workspace'
            WHERE d.id = v_session.id;
        END IF;
    END LOOP;

    DELETE FROM public.demo_issuance_events e
    WHERE e.window_start < v_now - interval '2 days';

    RETURN v_deleted;
END
$$"""


def _drop_functions(cleanup_signature: str) -> None:
    op.execute(f"DROP FUNCTION IF EXISTS {CREATE_SIGNATURE}")
    op.execute(f"DROP FUNCTION IF EXISTS {cleanup_signature}")


def _install_functions(create_sql: str, cleanup_sql: str, cleanup_signature: str) -> None:
    op.execute(create_sql)
    op.execute(cleanup_sql)

    op.execute(f"REVOKE ALL ON FUNCTION {CREATE_SIGNATURE} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {CREATE_SIGNATURE} TO dueboard_app")
    op.execute(f"REVOKE ALL ON FUNCTION {cleanup_signature} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {cleanup_signature} TO dueboard_demo_cleanup_executor")

    # PostgreSQL requires the new owner to hold CREATE on the function schema.
    # These roles are NOLOGIN and are not runtime connections.
    op.execute("GRANT CREATE ON SCHEMA app TO dueboard_demo_session")
    op.execute("GRANT CREATE ON SCHEMA app TO dueboard_demo_cleanup")
    op.execute(f"ALTER FUNCTION {CREATE_SIGNATURE} OWNER TO dueboard_demo_session")
    op.execute(f"ALTER FUNCTION {cleanup_signature} OWNER TO dueboard_demo_cleanup")
    op.execute("REVOKE CREATE ON SCHEMA app FROM dueboard_demo_session")
    op.execute("REVOKE CREATE ON SCHEMA app FROM dueboard_demo_cleanup")


def upgrade() -> None:
    _drop_functions(CLEANUP_LEGACY_SIGNATURE)
    _install_functions(
        HARDENED_CREATE_DEMO_SESSION,
        HARDENED_CLEANUP_DEMO_SESSIONS,
        CLEANUP_HARDENED_SIGNATURE,
    )


def downgrade() -> None:
    _drop_functions(CLEANUP_HARDENED_SIGNATURE)
    _install_functions(
        LEGACY_CREATE_DEMO_SESSION,
        LEGACY_CLEANUP_DEMO_SESSIONS,
        CLEANUP_LEGACY_SIGNATURE,
    )
