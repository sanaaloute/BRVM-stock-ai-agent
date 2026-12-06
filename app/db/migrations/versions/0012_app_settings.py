"""Generic key/value settings store (admin-editable, e.g. the mobile app
release metadata served by GET /mobile/v1/app-version).

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-06
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import context, op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def _has_table(conn, table: str) -> bool:
    if context.is_offline_mode():
        return False
    return table in sa.inspect(conn).get_table_names()


def upgrade() -> None:
    if context.is_offline_mode():
        op.create_table(
            "app_settings",
            sa.Column("key", sa.Text, primary_key=True),
            sa.Column("value", sa.Text, nullable=False, server_default=""),
        )
        return
    conn = op.get_bind()
    if not _has_table(conn, "app_settings"):
        op.create_table(
            "app_settings",
            sa.Column("key", sa.Text, primary_key=True),
            sa.Column("value", sa.Text, nullable=False, server_default=""),
        )


def downgrade() -> None:
    if context.is_offline_mode():
        op.drop_table("app_settings")
        return
    conn = op.get_bind()
    if _has_table(conn, "app_settings"):
        op.drop_table("app_settings")
