"""demo authorization database boundary

Revision ID: 0004_demo_authorization
Revises: 0003_owner_membership
Create Date: 2026-12-23 00:00:00+00:00

Implements the PostgreSQL side of ADR 0019 without enabling the public demo.
The template is stored as an immutable, checksummed JSONB synthetic snapshot
because it is non-tenant reference data and the clone function can copy it with
fixed, fully-qualified SQL. Demo rows are cloned into ordinary workspace-scoped
tables so every existing foreign key and constraint remains in force.

Roles are cluster-scoped and are normally created by
``infra/postgres/init/01-roles.sh`` because ``dueboard_migrator`` is deliberately
NOCREATEROLE. This migration creates missing roles only when the migration
principal has CREATEROLE/SUPERUSER, then validates the intended attributes and
the migration-only SET ROLE memberships.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_demo_authorization"
down_revision: str | None = "0003_owner_membership"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DEMO_USER_ID = "3e490fde-a6fd-5240-be52-364b267849f4"
DEMO_SEED_VERSION = "demo.v1"

DEMO_OWNER_ROLES = (
    "dueboard_demo_session",
    "dueboard_demo_provisioner",
    "dueboard_demo_cleanup",
)
DEMO_EXECUTOR_ROLE = "dueboard_demo_cleanup_executor"

DEMO_CORE_TABLES = (
    "students",
    "fee_structures",
    "fee_obligations",
    "statement_imports",
    "imported_transactions",
    "reconciliation_candidates",
)

DEMO_PROVISIONER_INSERT_TABLES = DEMO_CORE_TABLES


def _template_payload() -> dict[str, Any]:
    statement_sha = hashlib.sha256(b"dueboard-demo-statement-v1").hexdigest()
    fingerprint_a = hashlib.sha256(b"2026-01-03|450000|credit|DEMO-UPI-001").hexdigest()
    fingerprint_b = hashlib.sha256(b"2026-01-04|500000|credit|DEMO-UPI-002").hexdigest()
    return {
        "workspace": {
            "name": "DueBoard Demo (Synthetic)",
            "timezone": "Asia/Kolkata",
            "currency": "INR",
        },
        "students": [
            {"key": "student-1", "display_name": "Demo Student A", "status": "active"},
            {"key": "student-2", "display_name": "Demo Student B", "status": "active"},
            {"key": "student-3", "display_name": "Demo Student C", "status": "active"},
        ],
        "fee_structures": [
            {
                "key": "structure-1",
                "student_key": "student-1",
                "amount_paise": 450000,
                "cadence": "monthly",
                "due_day": 5,
                "start_date": "2026-01-01",
                "end_date": None,
                "is_active": True,
            },
            {
                "key": "structure-2",
                "student_key": "student-2",
                "amount_paise": 500000,
                "cadence": "monthly",
                "due_day": 5,
                "start_date": "2026-01-01",
                "end_date": None,
                "is_active": True,
            },
            {
                "key": "structure-3",
                "student_key": "student-3",
                "amount_paise": 600000,
                "cadence": "monthly",
                "due_day": 5,
                "start_date": "2026-01-01",
                "end_date": None,
                "is_active": True,
            },
        ],
        "fee_obligations": [
            {
                "key": "obligation-1",
                "student_key": "student-1",
                "structure_key": "structure-1",
                "period_start": "2026-01-01",
                "period_end": "2026-01-31",
                "due_date": "2026-01-05",
                "amount_paise": 450000,
                "lifecycle_status": "active",
            },
            {
                "key": "obligation-2",
                "student_key": "student-2",
                "structure_key": "structure-2",
                "period_start": "2026-01-01",
                "period_end": "2026-01-31",
                "due_date": "2026-01-05",
                "amount_paise": 500000,
                "lifecycle_status": "active",
            },
            {
                "key": "obligation-3",
                "student_key": "student-3",
                "structure_key": "structure-3",
                "period_start": "2026-01-01",
                "period_end": "2026-01-31",
                "due_date": "2026-01-05",
                "amount_paise": 600000,
                "lifecycle_status": "active",
            },
        ],
        "statement_imports": [
            {
                "key": "import-1",
                "original_filename": "synthetic-demo-statement.csv",
                "file_sha256": statement_sha,
                "status": "committed",
                "row_count": 2,
                "accepted_count": 2,
                "rejected_count": 0,
                "duplicate_count": 0,
            }
        ],
        "imported_transactions": [
            {
                "key": "transaction-1",
                "import_key": "import-1",
                "source_row_number": 1,
                "txn_date": "2026-01-03",
                "amount_paise": 450000,
                "direction": "credit",
                "reference": "DEMO-UPI-001",
                "description_raw": "Synthetic demo payment A",
                "description_normalized": "synthetic demo payment a",
                "dedupe_fingerprint": fingerprint_a,
                "status": "candidate_found",
            },
            {
                "key": "transaction-2",
                "import_key": "import-1",
                "source_row_number": 2,
                "txn_date": "2026-01-04",
                "amount_paise": 500000,
                "direction": "credit",
                "reference": "DEMO-UPI-002",
                "description_raw": "Synthetic demo payment B",
                "description_normalized": "synthetic demo payment b",
                "dedupe_fingerprint": fingerprint_b,
                "status": "candidate_found",
            },
        ],
        "reconciliation_candidates": [
            {
                "key": "candidate-1",
                "transaction_key": "transaction-1",
                "obligation_key": "obligation-1",
                "score": 82,
                "score_version": "recon.v1",
                "signals": {
                    "amount_exact": True,
                    "date_within_window": True,
                    "synthetic": True,
                },
                "status": "suggested",
            }
        ],
    }


def _payload_text() -> str:
    return json.dumps(_template_payload(), sort_keys=True, separators=(",", ":"))


def _payload_checksum() -> str:
    return hashlib.sha256(_payload_text().encode("utf-8")).hexdigest()


def _ensure_roles_and_memberships() -> None:
    op.execute(
        f"""
        DO $$
        DECLARE
            v_can_create boolean;
        BEGIN
            SELECT rolsuper OR rolcreaterole INTO v_can_create
            FROM pg_roles WHERE rolname = current_user;

            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{DEMO_OWNER_ROLES[0]}') THEN
                IF NOT COALESCE(v_can_create, false) THEN
                    RAISE EXCEPTION
                        'Missing demo role {DEMO_OWNER_ROLES[0]}; run infra/postgres/init/01-roles.sh with an administrative role first.'
                        USING ERRCODE = '42501';
                END IF;
                EXECUTE 'CREATE ROLE {DEMO_OWNER_ROLES[0]} NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT';
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{DEMO_OWNER_ROLES[1]}') THEN
                IF NOT COALESCE(v_can_create, false) THEN
                    RAISE EXCEPTION
                        'Missing demo role {DEMO_OWNER_ROLES[1]}; run infra/postgres/init/01-roles.sh with an administrative role first.'
                        USING ERRCODE = '42501';
                END IF;
                EXECUTE 'CREATE ROLE {DEMO_OWNER_ROLES[1]} NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT';
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{DEMO_OWNER_ROLES[2]}') THEN
                IF NOT COALESCE(v_can_create, false) THEN
                    RAISE EXCEPTION
                        'Missing demo role {DEMO_OWNER_ROLES[2]}; run infra/postgres/init/01-roles.sh with an administrative role first.'
                        USING ERRCODE = '42501';
                END IF;
                EXECUTE 'CREATE ROLE {DEMO_OWNER_ROLES[2]} NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT';
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{DEMO_EXECUTOR_ROLE}') THEN
                IF NOT COALESCE(v_can_create, false) THEN
                    RAISE EXCEPTION
                        'Missing demo role {DEMO_EXECUTOR_ROLE}; run infra/postgres/init/01-roles.sh with an administrative role first.'
                        USING ERRCODE = '42501';
                END IF;
                EXECUTE 'CREATE ROLE {DEMO_EXECUTOR_ROLE} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT';
            END IF;

            IF EXISTS (
                SELECT 1 FROM pg_roles
                WHERE rolname IN (
                    '{DEMO_OWNER_ROLES[0]}',
                    '{DEMO_OWNER_ROLES[1]}',
                    '{DEMO_OWNER_ROLES[2]}',
                    '{DEMO_EXECUTOR_ROLE}'
                )
                  AND (
                      rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole OR rolreplication
                  )
            ) THEN
                RAISE EXCEPTION 'Demo roles must not be superuser/BYPASSRLS/CREATEDB/CREATEROLE/REPLICATION'
                    USING ERRCODE = '42501';
            END IF;

            IF EXISTS (
                SELECT 1 FROM pg_roles
                WHERE rolname IN ('{DEMO_OWNER_ROLES[0]}', '{DEMO_OWNER_ROLES[1]}', '{DEMO_OWNER_ROLES[2]}')
                  AND (rolcanlogin OR rolinherit)
            ) THEN
                RAISE EXCEPTION 'Demo function-owner roles must be NOLOGIN and NOINHERIT'
                    USING ERRCODE = '42501';
            END IF;

            IF EXISTS (
                SELECT 1 FROM pg_roles
                WHERE rolname = '{DEMO_EXECUTOR_ROLE}' AND NOT rolcanlogin
            ) OR EXISTS (
                SELECT 1 FROM pg_roles
                WHERE rolname = '{DEMO_EXECUTOR_ROLE}' AND rolinherit
            ) THEN
                RAISE EXCEPTION 'The cleanup executor must be LOGIN and NOINHERIT'
                    USING ERRCODE = '42501';
            END IF;

            IF EXISTS (
                SELECT 1
                FROM pg_auth_members m
                JOIN pg_roles granted ON granted.oid = m.roleid
                JOIN pg_roles member ON member.oid = m.member
                WHERE granted.rolname IN (
                    '{DEMO_OWNER_ROLES[0]}',
                    '{DEMO_OWNER_ROLES[1]}',
                    '{DEMO_OWNER_ROLES[2]}'
                )
                  AND member.rolname IN ('dueboard_app', '{DEMO_EXECUTOR_ROLE}')
            ) THEN
                RAISE EXCEPTION 'Runtime roles must not be members of demo function owners'
                    USING ERRCODE = '42501';
            END IF;

            IF (
                SELECT count(*)
                FROM pg_auth_members m
                JOIN pg_roles granted ON granted.oid = m.roleid
                JOIN pg_roles member ON member.oid = m.member
                WHERE granted.rolname IN (
                    '{DEMO_OWNER_ROLES[0]}',
                    '{DEMO_OWNER_ROLES[1]}',
                    '{DEMO_OWNER_ROLES[2]}'
                )
                  AND member.rolname = 'dueboard_migrator'
                  AND m.inherit_option = false
                  AND m.set_option = true
            ) <> 3 THEN
                IF NOT COALESCE(v_can_create, false) THEN
                    RAISE EXCEPTION
                        'dueboard_migrator must be a SET-only, non-inheriting member of each demo owner role; run the role bootstrap.'
                        USING ERRCODE = '42501';
                END IF;
                EXECUTE 'GRANT dueboard_demo_session TO dueboard_migrator WITH INHERIT FALSE, SET TRUE';
                EXECUTE 'GRANT dueboard_demo_provisioner TO dueboard_migrator WITH INHERIT FALSE, SET TRUE';
                EXECUTE 'GRANT dueboard_demo_cleanup TO dueboard_migrator WITH INHERIT FALSE, SET TRUE';
            END IF;

            IF EXISTS (
                SELECT 1
                FROM pg_roles
                WHERE rolname IN ('dueboard_app', 'dueboard_migrator')
                  AND (rolsuper OR rolbypassrls)
            ) THEN
                RAISE EXCEPTION 'Existing runtime/migration roles must remain non-superuser and NOBYPASSRLS'
                    USING ERRCODE = '42501';
            END IF;
        END
        $$
        """
    )


def _create_tables() -> None:
    op.create_table(
        "demo_template_versions",
        sa.Column("version", sa.Text(), nullable=False),
        sa.Column("checksum", sa.Text(), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "version <> ''", name=op.f("ck_demo_template_versions_version_nonempty")
        ),
        sa.CheckConstraint(
            "checksum ~ '^[0-9a-f]{64}$'",
            name=op.f("ck_demo_template_versions_checksum_format"),
        ),
        sa.CheckConstraint(
            "jsonb_typeof(payload) = 'object'",
            name=op.f("ck_demo_template_versions_payload_object"),
        ),
        sa.PrimaryKeyConstraint("version", name=op.f("pk_demo_template_versions")),
    )
    op.create_table(
        "demo_sessions",
        sa.Column(
            "id",
            sa.UUID(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("seed_version", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'active'"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_ip_hash", sa.Text(), nullable=False),
        sa.Column("cleanup_attempts", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("last_cleanup_error", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "token_hash ~ '^[0-9a-f]{64}$'",
            name=op.f("ck_demo_sessions_token_hash_format"),
        ),
        sa.CheckConstraint(
            "status IN ('active', 'revoked', 'expired', 'cleaned')",
            name=op.f("ck_demo_sessions_status_allowed"),
        ),
        sa.CheckConstraint(
            "expires_at > created_at", name=op.f("ck_demo_sessions_expiry_after_creation")
        ),
        sa.CheckConstraint(
            "revoked_at IS NULL OR revoked_at >= created_at",
            name=op.f("ck_demo_sessions_revocation_after_creation"),
        ),
        sa.CheckConstraint(
            "status <> 'revoked' OR revoked_at IS NOT NULL",
            name=op.f("ck_demo_sessions_revocation_time_required"),
        ),
        sa.CheckConstraint(
            "created_ip_hash ~ '^[0-9a-f]{64}$'",
            name=op.f("ck_demo_sessions_created_ip_hash_format"),
        ),
        sa.CheckConstraint(
            "cleanup_attempts >= 0",
            name=op.f("ck_demo_sessions_cleanup_attempts_non_negative"),
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_demo_sessions_workspace_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["seed_version"],
            ["demo_template_versions.version"],
            name=op.f("fk_demo_sessions_seed_version"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_demo_sessions")),
        sa.UniqueConstraint("token_hash", name="uq_demo_sessions_token_hash"),
        sa.UniqueConstraint("workspace_id", name="uq_demo_sessions_workspace_id"),
    )
    op.create_index(
        "ix_demo_sessions_status_expires",
        "demo_sessions",
        ["status", "expires_at"],
        unique=False,
    )
    op.create_index(
        "ix_demo_sessions_created_ip_hash_created_at",
        "demo_sessions",
        ["created_ip_hash", "created_at"],
        unique=False,
    )
    op.create_table(
        "demo_issuance_events",
        sa.Column(
            "id",
            sa.UUID(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("ip_hash", sa.Text(), nullable=False),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("issue_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "ip_hash ~ '^[0-9a-f]{64}$'",
            name=op.f("ck_demo_issuance_events_ip_hash_format"),
        ),
        sa.CheckConstraint(
            "issue_count >= 0",
            name=op.f("ck_demo_issuance_events_issue_count_non_negative"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_demo_issuance_events")),
        sa.UniqueConstraint(
            "ip_hash",
            "window_start",
            name="uq_demo_issuance_events_ip_hash_window_start",
        ),
    )
    op.create_index(
        "ix_demo_issuance_events_window_start",
        "demo_issuance_events",
        ["window_start"],
        unique=False,
    )


def _seed_template() -> None:
    op.get_bind().execute(
        sa.text(
            """
            INSERT INTO public.demo_template_versions (version, checksum, payload)
            VALUES (:version, :checksum, CAST(:payload AS jsonb))
            """
        ),
        {
            "version": DEMO_SEED_VERSION,
            "checksum": _payload_checksum(),
            "payload": _payload_text(),
        },
    )


def _create_functions() -> None:
    op.execute(
        """
        CREATE FUNCTION app.current_demo_session_id() RETURNS uuid
        LANGUAGE sql STABLE
        SET search_path = pg_catalog
        AS $$ SELECT NULLIF(current_setting('app.current_demo_session_id', true), '')::uuid $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION app.current_demo_workspace_id() RETURNS uuid
        LANGUAGE sql STABLE
        SET search_path = pg_catalog
        AS $$ SELECT NULLIF(current_setting('app.current_demo_workspace_id', true), '')::uuid $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION app.current_demo_token_hash() RETURNS text
        LANGUAGE sql STABLE
        SET search_path = pg_catalog
        AS $$ SELECT NULLIF(current_setting('app.current_demo_token_hash', true), '') $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION app.prevent_demo_template_mutation() RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog
        AS $$
        BEGIN
            RAISE EXCEPTION 'demo template versions are immutable'
                USING ERRCODE = '42501';
        END
        $$
        """
    )
    op.execute(
        """
        CREATE TRIGGER demo_template_versions_immutable
        BEFORE UPDATE OR DELETE ON public.demo_template_versions
        FOR EACH ROW EXECUTE FUNCTION app.prevent_demo_template_mutation()
        """
    )
    op.execute(
        """
        CREATE FUNCTION app.prevent_demo_session_identity_change() RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog
        AS $$
        BEGIN
            IF NEW.token_hash IS DISTINCT FROM OLD.token_hash
               OR NEW.workspace_id IS DISTINCT FROM OLD.workspace_id
               OR NEW.seed_version IS DISTINCT FROM OLD.seed_version
               OR NEW.created_at IS DISTINCT FROM OLD.created_at
               OR NEW.expires_at IS DISTINCT FROM OLD.expires_at
               OR NEW.created_ip_hash IS DISTINCT FROM OLD.created_ip_hash THEN
                RAISE EXCEPTION 'demo session identity fields are immutable'
                    USING ERRCODE = '42501';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        """
        CREATE TRIGGER demo_sessions_identity_immutable
        BEFORE UPDATE ON public.demo_sessions
        FOR EACH ROW EXECUTE FUNCTION app.prevent_demo_session_identity_change()
        """
    )
    op.execute(
        f"""
        CREATE FUNCTION app.clone_demo_workspace(p_seed_version text)
        RETURNS uuid
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog
        AS $$
        DECLARE
            v_payload jsonb;
            v_workspace_id uuid := gen_random_uuid();
            v_demo_user_id constant uuid := '{DEMO_USER_ID}'::uuid;
            v_student jsonb;
            v_structure jsonb;
            v_obligation jsonb;
            v_import jsonb;
            v_transaction jsonb;
            v_candidate jsonb;
            v_student_ids jsonb := '{{}}'::jsonb;
            v_structure_ids jsonb := '{{}}'::jsonb;
            v_obligation_ids jsonb := '{{}}'::jsonb;
            v_import_ids jsonb := '{{}}'::jsonb;
            v_transaction_ids jsonb := '{{}}'::jsonb;
            v_row_id uuid;
            v_key text;
        BEGIN
            IF p_seed_version IS NULL OR p_seed_version = '' THEN
                RAISE EXCEPTION 'demo seed version is required'
                    USING ERRCODE = '22023';
            END IF;

            SELECT t.payload INTO v_payload
            FROM public.demo_template_versions t
            WHERE t.version = p_seed_version;

            IF v_payload IS NULL THEN
                RAISE EXCEPTION 'unknown demo template version: %', p_seed_version
                    USING ERRCODE = '22023';
            END IF;

            PERFORM set_config(
                'app.demo_provisioning_workspace_id',
                v_workspace_id::text,
                true
            );

            INSERT INTO public.workspaces (
                id, name, timezone, currency, is_demo, demo_seed_version, created_by
            ) VALUES (
                v_workspace_id,
                v_payload->'workspace'->>'name',
                v_payload->'workspace'->>'timezone',
                v_payload->'workspace'->>'currency',
                true,
                p_seed_version,
                v_demo_user_id
            );

            FOR v_student IN
                SELECT value FROM jsonb_array_elements(v_payload->'students')
            LOOP
                v_key := v_student->>'key';
                v_row_id := gen_random_uuid();
                INSERT INTO public.students (
                    id, workspace_id, display_name, status
                ) VALUES (
                    v_row_id,
                    v_workspace_id,
                    v_student->>'display_name',
                    v_student->>'status'
                );
                v_student_ids := v_student_ids
                    || jsonb_build_object(v_key, v_row_id::text);
            END LOOP;

            FOR v_structure IN
                SELECT value FROM jsonb_array_elements(v_payload->'fee_structures')
            LOOP
                v_key := v_structure->>'key';
                v_row_id := gen_random_uuid();
                INSERT INTO public.fee_structures (
                    id, workspace_id, student_id, amount_paise, cadence,
                    due_day, start_date, end_date, is_active
                ) VALUES (
                    v_row_id,
                    v_workspace_id,
                    (v_student_ids->>(v_structure->>'student_key'))::uuid,
                    (v_structure->>'amount_paise')::bigint,
                    v_structure->>'cadence',
                    (v_structure->>'due_day')::integer,
                    (v_structure->>'start_date')::date,
                    NULLIF(v_structure->>'end_date', '')::date,
                    (v_structure->>'is_active')::boolean
                );
                v_structure_ids := v_structure_ids
                    || jsonb_build_object(v_key, v_row_id::text);
            END LOOP;

            FOR v_obligation IN
                SELECT value FROM jsonb_array_elements(v_payload->'fee_obligations')
            LOOP
                v_key := v_obligation->>'key';
                v_row_id := gen_random_uuid();
                INSERT INTO public.fee_obligations (
                    id, workspace_id, student_id, fee_structure_id,
                    period_start, period_end, due_date, amount_paise, lifecycle_status
                ) VALUES (
                    v_row_id,
                    v_workspace_id,
                    (v_student_ids->>(v_obligation->>'student_key'))::uuid,
                    (v_structure_ids->>(v_obligation->>'structure_key'))::uuid,
                    (v_obligation->>'period_start')::date,
                    (v_obligation->>'period_end')::date,
                    (v_obligation->>'due_date')::date,
                    (v_obligation->>'amount_paise')::bigint,
                    v_obligation->>'lifecycle_status'
                );
                v_obligation_ids := v_obligation_ids
                    || jsonb_build_object(v_key, v_row_id::text);
            END LOOP;

            FOR v_import IN
                SELECT value FROM jsonb_array_elements(v_payload->'statement_imports')
            LOOP
                v_key := v_import->>'key';
                v_row_id := gen_random_uuid();
                INSERT INTO public.statement_imports (
                    id, workspace_id, original_filename, storage_path, file_sha256,
                    status, row_count, accepted_count, rejected_count,
                    duplicate_count, created_by, committed_at
                ) VALUES (
                    v_row_id,
                    v_workspace_id,
                    v_import->>'original_filename',
                    NULL,
                    v_import->>'file_sha256',
                    v_import->>'status',
                    (v_import->>'row_count')::integer,
                    (v_import->>'accepted_count')::integer,
                    (v_import->>'rejected_count')::integer,
                    (v_import->>'duplicate_count')::integer,
                    v_demo_user_id,
                    now()
                );
                v_import_ids := v_import_ids
                    || jsonb_build_object(v_key, v_row_id::text);
            END LOOP;

            FOR v_transaction IN
                SELECT value FROM jsonb_array_elements(v_payload->'imported_transactions')
            LOOP
                v_key := v_transaction->>'key';
                v_row_id := gen_random_uuid();
                INSERT INTO public.imported_transactions (
                    id, workspace_id, origin, import_id, source_row_number,
                    txn_date, amount_paise, direction, reference,
                    description_raw, description_normalized, dedupe_fingerprint,
                    duplicate_of_transaction_id, created_by, status
                ) VALUES (
                    v_row_id,
                    v_workspace_id,
                    'statement',
                    (v_import_ids->>(v_transaction->>'import_key'))::uuid,
                    (v_transaction->>'source_row_number')::integer,
                    (v_transaction->>'txn_date')::date,
                    (v_transaction->>'amount_paise')::bigint,
                    v_transaction->>'direction',
                    v_transaction->>'reference',
                    v_transaction->>'description_raw',
                    v_transaction->>'description_normalized',
                    v_transaction->>'dedupe_fingerprint',
                    NULL,
                    NULL,
                    v_transaction->>'status'
                );
                v_transaction_ids := v_transaction_ids
                    || jsonb_build_object(v_key, v_row_id::text);
            END LOOP;

            FOR v_candidate IN
                SELECT value FROM jsonb_array_elements(v_payload->'reconciliation_candidates')
            LOOP
                v_row_id := gen_random_uuid();
                INSERT INTO public.reconciliation_candidates (
                    id, workspace_id, transaction_id, obligation_id, score,
                    score_version, signals, status, reviewed_by, reviewed_at, review_note
                ) VALUES (
                    v_row_id,
                    v_workspace_id,
                    (v_transaction_ids->>(v_candidate->>'transaction_key'))::uuid,
                    (v_obligation_ids->>(v_candidate->>'obligation_key'))::uuid,
                    (v_candidate->>'score')::integer,
                    v_candidate->>'score_version',
                    v_candidate->'signals',
                    v_candidate->>'status',
                    NULL,
                    NULL,
                    NULL
                );
            END LOOP;

            RETURN v_workspace_id;
        END
        $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION app.is_active_demo_session(
            p_session_id uuid,
            p_workspace_id uuid,
            p_token_hash text
        ) RETURNS boolean
        LANGUAGE sql STABLE SECURITY DEFINER
        SET search_path = pg_catalog
        AS $$
            SELECT EXISTS (
                SELECT 1
                FROM public.demo_sessions d
                WHERE d.id = p_session_id
                  AND d.workspace_id = p_workspace_id
                  AND d.token_hash = p_token_hash
                  AND d.status = 'active'
                  AND d.expires_at > now()
                  AND app.is_demo_workspace(d.workspace_id)
            )
        $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION app.create_demo_session(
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
        $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION app.resolve_demo_session(p_token_hash text)
        RETURNS TABLE (
            session_id uuid,
            workspace_id uuid,
            expires_at timestamptz,
            seed_version text
        )
        LANGUAGE sql STABLE SECURITY DEFINER
        SET search_path = pg_catalog
        AS $$
            SELECT d.id, d.workspace_id, d.expires_at, d.seed_version
            FROM public.demo_sessions d
            WHERE p_token_hash IS NOT NULL
              AND p_token_hash ~ '^[0-9a-f]{64}$'
              AND d.token_hash = p_token_hash
              AND d.status = 'active'
              AND d.expires_at > now()
              AND app.is_demo_workspace(d.workspace_id)
        $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION app.revoke_demo_session(p_token_hash text)
        RETURNS boolean
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog
        AS $$
        BEGIN
            IF p_token_hash IS NULL OR p_token_hash !~ '^[0-9a-f]{64}$' THEN
                RETURN false;
            END IF;
            UPDATE public.demo_sessions d
            SET status = 'revoked',
                revoked_at = now(),
                updated_at = now()
            WHERE d.token_hash = p_token_hash
              AND d.status = 'active'
              AND d.expires_at > now();
            RETURN FOUND;
        END
        $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION app.cleanup_demo_sessions(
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
        $$
        """
    )


def _create_rls_policies() -> None:
    for table in (
        "demo_template_versions",
        "demo_sessions",
        "demo_issuance_events",
    ):
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON TABLE public.{table} FROM PUBLIC")
        op.execute(f"REVOKE ALL ON TABLE public.{table} FROM dueboard_app")
        op.execute(f"REVOKE ALL ON TABLE public.{table} FROM {DEMO_EXECUTOR_ROLE}")

    op.execute(
        """
        CREATE POLICY demo_template_versions_provisioner_select
        ON public.demo_template_versions
        FOR SELECT TO dueboard_demo_provisioner
        USING (true)
        """
    )

    op.execute(
        """
        CREATE POLICY demo_sessions_session_select
        ON public.demo_sessions
        FOR SELECT TO dueboard_demo_session
        USING (true)
        """
    )
    op.execute(
        """
        CREATE POLICY demo_sessions_session_insert
        ON public.demo_sessions
        FOR INSERT TO dueboard_demo_session
        WITH CHECK (status = 'active' AND expires_at > now())
        """
    )
    op.execute(
        """
        CREATE POLICY demo_sessions_session_update
        ON public.demo_sessions
        FOR UPDATE TO dueboard_demo_session
        USING (true)
        WITH CHECK (
            status IN ('active', 'revoked')
            AND expires_at > created_at
        )
        """
    )
    op.execute(
        """
        CREATE POLICY demo_sessions_cleanup_select
        ON public.demo_sessions
        FOR SELECT TO dueboard_demo_cleanup
        USING (true)
        """
    )
    op.execute(
        """
        CREATE POLICY demo_sessions_cleanup_update
        ON public.demo_sessions
        FOR UPDATE TO dueboard_demo_cleanup
        USING (true)
        WITH CHECK (true)
        """
    )
    op.execute(
        """
        CREATE POLICY demo_sessions_cleanup_delete
        ON public.demo_sessions
        FOR DELETE TO dueboard_demo_cleanup
        USING (true)
        """
    )

    op.execute(
        """
        CREATE POLICY demo_issuance_events_session_select
        ON public.demo_issuance_events
        FOR SELECT TO dueboard_demo_session
        USING (true)
        """
    )
    op.execute(
        """
        CREATE POLICY demo_issuance_events_session_insert
        ON public.demo_issuance_events
        FOR INSERT TO dueboard_demo_session
        WITH CHECK (issue_count >= 0)
        """
    )
    op.execute(
        """
        CREATE POLICY demo_issuance_events_session_update
        ON public.demo_issuance_events
        FOR UPDATE TO dueboard_demo_session
        USING (true)
        WITH CHECK (issue_count >= 0)
        """
    )
    op.execute(
        """
        CREATE POLICY demo_issuance_events_cleanup_select
        ON public.demo_issuance_events
        FOR SELECT TO dueboard_demo_cleanup
        USING (true)
        """
    )
    op.execute(
        """
        CREATE POLICY demo_issuance_events_cleanup_delete
        ON public.demo_issuance_events
        FOR DELETE TO dueboard_demo_cleanup
        USING (true)
        """
    )

    op.execute(
        f"""
        CREATE POLICY workspaces_demo_provisioner_insert
        ON public.workspaces
        FOR INSERT TO dueboard_demo_provisioner
        WITH CHECK (
            is_demo = true
            AND created_by = '{DEMO_USER_ID}'::uuid
            AND id = NULLIF(
                current_setting('app.demo_provisioning_workspace_id', true),
                ''
            )::uuid
        )
        """
    )
    op.execute(
        """
        CREATE POLICY workspaces_demo_cleanup_select
        ON public.workspaces
        FOR SELECT TO dueboard_demo_cleanup
        USING (is_demo = true)
        """
    )
    op.execute(
        """
        CREATE POLICY workspaces_demo_cleanup_delete
        ON public.workspaces
        FOR DELETE TO dueboard_demo_cleanup
        USING (is_demo = true)
        """
    )
    for table in DEMO_PROVISIONER_INSERT_TABLES:
        op.execute(
            f"""
            CREATE POLICY {table}_demo_provisioner_insert
            ON public.{table}
            FOR INSERT TO dueboard_demo_provisioner
            WITH CHECK (
                workspace_id = NULLIF(
                    current_setting('app.demo_provisioning_workspace_id', true),
                    ''
                )::uuid
            )
            """
        )

    op.execute(
        """
        CREATE POLICY workspaces_demo_select
        ON public.workspaces
        FOR SELECT TO dueboard_app
        USING (
            id = app.current_demo_workspace_id()
            AND is_demo = true
            AND app.is_active_demo_session(
                app.current_demo_session_id(),
                app.current_demo_workspace_id(),
                app.current_demo_token_hash()
            )
        )
        """
    )
    for table in DEMO_CORE_TABLES:
        op.execute(
            f"""
            CREATE POLICY {table}_demo_select
            ON public.{table}
            FOR SELECT TO dueboard_app
            USING (
                workspace_id = app.current_demo_workspace_id()
                AND app.is_active_demo_session(
                    app.current_demo_session_id(),
                    app.current_demo_workspace_id(),
                    app.current_demo_token_hash()
                )
            )
            """
        )


def _scope_tenant_write_policies() -> None:
    # Existing tenant INSERT policies were created for PUBLIC. RLS evaluates
    # every permissive policy that applies to the current role, so the demo
    # provisioner must not inherit those policies or it would need EXECUTE on
    # tenant membership helpers. Scoping them to the runtime role is a
    # tightening, not a relaxation, and leaves their predicates unchanged.
    op.execute("ALTER POLICY workspaces_insert ON public.workspaces TO dueboard_app")
    op.execute("ALTER POLICY workspaces_select ON public.workspaces TO dueboard_app")
    for table in DEMO_PROVISIONER_INSERT_TABLES:
        op.execute(f"ALTER POLICY {table}_insert ON public.{table} TO dueboard_app")


def _grant_privileges() -> None:
    for role in (*DEMO_OWNER_ROLES, DEMO_EXECUTOR_ROLE):
        op.execute(f"GRANT USAGE ON SCHEMA public TO {role}")
        op.execute(f"GRANT USAGE ON SCHEMA app TO {role}")

    op.execute("GRANT SELECT ON TABLE public.demo_template_versions TO dueboard_demo_provisioner")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE ON TABLE public.demo_sessions TO dueboard_demo_session"
    )
    op.execute(
        "GRANT SELECT, UPDATE, DELETE ON TABLE public.demo_sessions TO dueboard_demo_cleanup"
    )
    op.execute(
        "GRANT SELECT, INSERT, UPDATE ON TABLE public.demo_issuance_events TO dueboard_demo_session"
    )
    op.execute("GRANT SELECT, DELETE ON TABLE public.demo_issuance_events TO dueboard_demo_cleanup")

    op.execute("GRANT INSERT ON TABLE public.workspaces TO dueboard_demo_provisioner")
    op.execute(
        "GRANT INSERT ON TABLE "
        + ", ".join(f"public.{table}" for table in DEMO_PROVISIONER_INSERT_TABLES)
        + " TO dueboard_demo_provisioner"
    )
    op.execute("GRANT SELECT, DELETE ON TABLE public.workspaces TO dueboard_demo_cleanup")

    for function_name in (
        "current_demo_session_id()",
        "current_demo_workspace_id()",
        "current_demo_token_hash()",
    ):
        op.execute(f"REVOKE ALL ON FUNCTION app.{function_name} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION app.{function_name} TO dueboard_app")

    for trigger_function in (
        "app.prevent_demo_template_mutation()",
        "app.prevent_demo_session_identity_change()",
    ):
        op.execute(f"REVOKE ALL ON FUNCTION {trigger_function} FROM PUBLIC")

    op.execute(
        "GRANT EXECUTE ON FUNCTION app.is_demo_workspace(uuid) "
        "TO dueboard_demo_session, dueboard_demo_cleanup"
    )

    session_functions = (
        "app.create_demo_session(text, timestamptz, text, text, integer, integer, integer, integer)",
        "app.resolve_demo_session(text)",
        "app.revoke_demo_session(text)",
        "app.is_active_demo_session(uuid, uuid, text)",
    )
    for signature in session_functions:
        op.execute(f"REVOKE ALL ON FUNCTION {signature} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {signature} TO dueboard_app")

    op.execute("REVOKE ALL ON FUNCTION app.clone_demo_workspace(text) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION app.clone_demo_workspace(text) TO dueboard_demo_session")
    op.execute("REVOKE ALL ON FUNCTION app.cleanup_demo_sessions(integer, timestamptz) FROM PUBLIC")
    op.execute(
        "GRANT EXECUTE ON FUNCTION "
        "app.cleanup_demo_sessions(integer, timestamptz) "
        "TO dueboard_demo_cleanup_executor"
    )


def _assign_function_owners() -> None:
    # PostgreSQL requires the new owner to hold CREATE on the function's schema.
    # These roles are NOLOGIN and never runtime connections. CREATE is granted
    # only for the ownership transfer and revoked immediately afterwards.
    for role in DEMO_OWNER_ROLES:
        op.execute(f"GRANT CREATE ON SCHEMA app TO {role}")

    op.execute(
        "ALTER FUNCTION app.create_demo_session(text, timestamptz, text, text, integer, integer, integer, integer) "
        "OWNER TO dueboard_demo_session"
    )
    op.execute("ALTER FUNCTION app.resolve_demo_session(text) OWNER TO dueboard_demo_session")
    op.execute("ALTER FUNCTION app.revoke_demo_session(text) OWNER TO dueboard_demo_session")
    op.execute(
        "ALTER FUNCTION app.is_active_demo_session(uuid, uuid, text) OWNER TO dueboard_demo_session"
    )
    op.execute("ALTER FUNCTION app.clone_demo_workspace(text) OWNER TO dueboard_demo_provisioner")
    op.execute(
        "ALTER FUNCTION app.cleanup_demo_sessions(integer, timestamptz) "
        "OWNER TO dueboard_demo_cleanup"
    )

    for role in DEMO_OWNER_ROLES:
        op.execute(f"REVOKE CREATE ON SCHEMA app FROM {role}")


def upgrade() -> None:
    _ensure_roles_and_memberships()
    _create_tables()
    _seed_template()
    _create_functions()
    _create_rls_policies()
    _scope_tenant_write_policies()
    _grant_privileges()
    _assign_function_owners()


def downgrade() -> None:
    for table in DEMO_CORE_TABLES:
        op.execute(f"DROP POLICY IF EXISTS {table}_demo_select ON public.{table}")
    op.execute("DROP POLICY IF EXISTS workspaces_demo_select ON public.workspaces")
    for table in DEMO_PROVISIONER_INSERT_TABLES:
        op.execute(f"ALTER POLICY {table}_insert ON public.{table} TO PUBLIC")
        op.execute(f"DROP POLICY IF EXISTS {table}_demo_provisioner_insert ON public.{table}")
    op.execute("DROP POLICY IF EXISTS workspaces_demo_provisioner_insert ON public.workspaces")
    op.execute("ALTER POLICY workspaces_insert ON public.workspaces TO PUBLIC")
    op.execute("ALTER POLICY workspaces_select ON public.workspaces TO PUBLIC")
    op.execute("DROP POLICY IF EXISTS workspaces_demo_cleanup_select ON public.workspaces")
    op.execute("DROP POLICY IF EXISTS workspaces_demo_cleanup_delete ON public.workspaces")
    op.execute("REVOKE SELECT, DELETE ON TABLE public.workspaces FROM dueboard_demo_cleanup")
    op.execute("REVOKE INSERT ON TABLE public.workspaces FROM dueboard_demo_provisioner")
    op.execute(
        "REVOKE INSERT ON TABLE "
        + ", ".join(f"public.{table}" for table in DEMO_PROVISIONER_INSERT_TABLES)
        + " FROM dueboard_demo_provisioner"
    )

    op.execute(
        "REVOKE EXECUTE ON FUNCTION app.is_demo_workspace(uuid) "
        "FROM dueboard_demo_session, dueboard_demo_cleanup"
    )
    for function_name in (
        "current_demo_session_id()",
        "current_demo_workspace_id()",
        "current_demo_token_hash()",
    ):
        op.execute(f"REVOKE EXECUTE ON FUNCTION app.{function_name} FROM dueboard_app")

    for signature in (
        "app.create_demo_session(text, timestamptz, text, text, integer, integer, integer, integer)",
        "app.resolve_demo_session(text)",
        "app.revoke_demo_session(text)",
        "app.is_active_demo_session(uuid, uuid, text)",
        "app.clone_demo_workspace(text)",
        "app.cleanup_demo_sessions(integer, timestamptz)",
    ):
        op.execute(f"DROP FUNCTION IF EXISTS {signature}")

    for function_name in (
        "app.current_demo_session_id()",
        "app.current_demo_workspace_id()",
        "app.current_demo_token_hash()",
    ):
        op.execute(f"DROP FUNCTION IF EXISTS {function_name}")

    op.execute(
        "DROP TRIGGER IF EXISTS demo_template_versions_immutable ON public.demo_template_versions"
    )
    op.execute("DROP FUNCTION IF EXISTS app.prevent_demo_template_mutation()")
    op.execute("DROP TRIGGER IF EXISTS demo_sessions_identity_immutable ON public.demo_sessions")
    op.execute("DROP FUNCTION IF EXISTS app.prevent_demo_session_identity_change()")

    op.execute("DROP TABLE IF EXISTS public.demo_sessions")
    op.execute("DROP TABLE IF EXISTS public.demo_issuance_events")
    op.execute("DROP TABLE IF EXISTS public.demo_template_versions")

    for role in (*DEMO_OWNER_ROLES, DEMO_EXECUTOR_ROLE):
        op.execute(f"REVOKE USAGE ON SCHEMA app FROM {role}")
        op.execute(f"REVOKE USAGE ON SCHEMA public FROM {role}")
