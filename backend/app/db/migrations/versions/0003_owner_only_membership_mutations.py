"""Restrict workspace membership mutations to owners.

Revision ID: 0003_owner_membership
Revises: 0002_identity_schema
Create Date: 2026-12-23 00:00:00+00:00

Phase 2 originally let admins insert/update non-owner memberships. The product
role model makes membership management owner-only. This migration replaces the
admin write policies, adds an owner delete policy and the DELETE privilege it
needs, and keeps the creator's initial owner membership path intact.

The existing owner/admin SELECT policy is intentionally preserved: admins may
read the member list but cannot mutate it.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0003_owner_membership"
down_revision: str | None = "0002_identity_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("DROP POLICY IF EXISTS workspace_members_insert_admin ON public.workspace_members")
    op.execute("DROP POLICY IF EXISTS workspace_members_update_admin ON public.workspace_members")

    op.execute(
        """
        CREATE POLICY workspace_members_insert_owner ON public.workspace_members
        FOR INSERT
        WITH CHECK (
            workspace_id = app.current_workspace_id()
            AND app.has_workspace_role(
                workspace_id,
                app.current_user_id(),
                ARRAY['owner']::text[]
            )
        )
        """
    )
    op.execute(
        """
        CREATE POLICY workspace_members_update_owner ON public.workspace_members
        FOR UPDATE
        USING (
            workspace_id = app.current_workspace_id()
            AND app.has_workspace_role(
                workspace_id,
                app.current_user_id(),
                ARRAY['owner']::text[]
            )
        )
        WITH CHECK (
            workspace_id = app.current_workspace_id()
            AND app.has_workspace_role(
                workspace_id,
                app.current_user_id(),
                ARRAY['owner']::text[]
            )
        )
        """
    )
    op.execute(
        """
        CREATE POLICY workspace_members_delete_owner ON public.workspace_members
        FOR DELETE
        USING (
            workspace_id = app.current_workspace_id()
            AND app.has_workspace_role(
                workspace_id,
                app.current_user_id(),
                ARRAY['owner']::text[]
            )
        )
        """
    )
    op.execute("GRANT DELETE ON public.workspace_members TO dueboard_app")


def downgrade() -> None:
    op.execute("REVOKE DELETE ON public.workspace_members FROM dueboard_app")
    op.execute("DROP POLICY IF EXISTS workspace_members_delete_owner ON public.workspace_members")
    op.execute("DROP POLICY IF EXISTS workspace_members_update_owner ON public.workspace_members")
    op.execute("DROP POLICY IF EXISTS workspace_members_insert_owner ON public.workspace_members")

    # Restore the Phase 2 admin write policies exactly as revision 0002 left them.
    op.execute(
        """
        CREATE POLICY workspace_members_insert_admin ON public.workspace_members
        FOR INSERT
        WITH CHECK (
            workspace_id = app.current_workspace_id()
            AND app.has_workspace_role(
                workspace_id,
                app.current_user_id(),
                ARRAY['owner', 'admin']::text[]
            )
            AND (
                role <> 'owner'
                OR app.has_workspace_role(
                    workspace_id,
                    app.current_user_id(),
                    ARRAY['owner']::text[]
                )
            )
        )
        """
    )
    op.execute(
        """
        CREATE POLICY workspace_members_update_admin ON public.workspace_members
        FOR UPDATE
        USING (
            workspace_id = app.current_workspace_id()
            AND (
                app.has_workspace_role(
                    workspace_id,
                    app.current_user_id(),
                    ARRAY['owner']::text[]
                )
                OR (
                    app.has_workspace_role(
                        workspace_id,
                        app.current_user_id(),
                        ARRAY['admin']::text[]
                    )
                    AND role <> 'owner'
                )
            )
        )
        WITH CHECK (
            workspace_id = app.current_workspace_id()
            AND (
                app.has_workspace_role(
                    workspace_id,
                    app.current_user_id(),
                    ARRAY['owner']::text[]
                )
                OR (
                    app.has_workspace_role(
                        workspace_id,
                        app.current_user_id(),
                        ARRAY['admin']::text[]
                    )
                    AND role <> 'owner'
                )
            )
        )
        """
    )
