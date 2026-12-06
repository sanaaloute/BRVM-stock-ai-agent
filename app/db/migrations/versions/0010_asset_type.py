"""Asset type on market snapshots (stocks vs bonds/obligations).

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-06
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import context, op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def _has_column(conn, table: str, column: str) -> bool:
    if context.is_offline_mode():
        return False
    if conn.dialect.name == "postgresql":
        columns = {c["name"] for c in sa.inspect(conn).get_columns(table)}
    else:
        columns = {row[1] for row in conn.exec_driver_sql(f"PRAGMA table_info({table})").fetchall()}
    return column in columns


def upgrade() -> None:
    if context.is_offline_mode():
        op.add_column("market_snapshots", sa.Column("asset_type", sa.Text, nullable=False, server_default="stock"))
        return
    conn = op.get_bind()
    if not _has_column(conn, "market_snapshots", "asset_type"):
        op.add_column("market_snapshots", sa.Column("asset_type", sa.Text, nullable=False, server_default="stock"))


def downgrade() -> None:
    if context.is_offline_mode():
        op.drop_column("market_snapshots", "asset_type")
        return
    conn = op.get_bind()
    if _has_column(conn, "market_snapshots", "asset_type"):
        op.drop_column("market_snapshots", "asset_type")
