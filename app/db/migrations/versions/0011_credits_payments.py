"""AI credits + subscriptions: tier/credit columns on users, token columns on
usage_daily, and the payments table (YengaPay mobile-money purchases).

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-06
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import context, op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

# Legacy users.telegram_id: INTEGER on SQLite, BIGINT on PostgreSQL.
_telegram_id_type = sa.BigInteger().with_variant(sa.Integer, "sqlite")


def _has_column(conn, table: str, column: str) -> bool:
    if context.is_offline_mode():
        return False
    if conn.dialect.name == "postgresql":
        columns = {c["name"] for c in sa.inspect(conn).get_columns(table)}
    else:
        columns = {row[1] for row in conn.exec_driver_sql(f"PRAGMA table_info({table})").fetchall()}
    return column in columns


def _has_table(conn, table: str) -> bool:
    if context.is_offline_mode():
        return False
    return table in sa.inspect(conn).get_table_names()


def upgrade() -> None:
    if context.is_offline_mode():
        op.add_column("users", sa.Column("tier", sa.Text, nullable=False, server_default="free"))
        op.add_column("users", sa.Column("tier_expires_at", sa.Text, nullable=False, server_default=""))
        op.add_column("users", sa.Column("credits_balance", sa.Float, nullable=True))
        op.add_column("users", sa.Column("credits_reset_at", sa.Text, nullable=False, server_default=""))
        op.add_column("usage_daily", sa.Column("tokens_in", sa.Integer, nullable=False, server_default="0"))
        op.add_column("usage_daily", sa.Column("tokens_out", sa.Integer, nullable=False, server_default="0"))
        op.add_column("usage_daily", sa.Column("credits", sa.Float, nullable=False, server_default="0"))
        op.create_table(
            "payments",
            sa.Column("id", sa.Text, primary_key=True),
            sa.Column("principal_id", _telegram_id_type, sa.ForeignKey("users.telegram_id"), nullable=False),
            sa.Column("reference", sa.Text, nullable=False, unique=True),
            sa.Column("intent_id", sa.Text, nullable=False, server_default=""),
            sa.Column("tier_target", sa.Text, nullable=False, server_default=""),
            sa.Column("amount_xof", sa.Integer, nullable=False, server_default="0"),
            sa.Column("status", sa.Text, nullable=False, server_default="pending"),
            sa.Column("checkout_url", sa.Text, nullable=False, server_default=""),
            sa.Column("transaction_id", sa.Text, nullable=False, server_default=""),
            sa.Column("raw_json", sa.Text, nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("paid_at", sa.Text, nullable=False, server_default=""),
        )
        return
    conn = op.get_bind()
    for column, ddl in (
        ("tier", sa.Column("tier", sa.Text, nullable=False, server_default="free")),
        ("tier_expires_at", sa.Column("tier_expires_at", sa.Text, nullable=False, server_default="")),
        ("credits_balance", sa.Column("credits_balance", sa.Float, nullable=True)),
        ("credits_reset_at", sa.Column("credits_reset_at", sa.Text, nullable=False, server_default="")),
    ):
        if not _has_column(conn, "users", column):
            op.add_column("users", ddl)
    for column, ddl in (
        ("tokens_in", sa.Column("tokens_in", sa.Integer, nullable=False, server_default="0")),
        ("tokens_out", sa.Column("tokens_out", sa.Integer, nullable=False, server_default="0")),
        ("credits", sa.Column("credits", sa.Float, nullable=False, server_default="0")),
    ):
        if not _has_column(conn, "usage_daily", column):
            op.add_column("usage_daily", ddl)
    if not _has_table(conn, "payments"):
        op.create_table(
            "payments",
            sa.Column("id", sa.Text, primary_key=True),
            sa.Column("principal_id", _telegram_id_type, sa.ForeignKey("users.telegram_id"), nullable=False),
            sa.Column("reference", sa.Text, nullable=False, unique=True),
            sa.Column("intent_id", sa.Text, nullable=False, server_default=""),
            sa.Column("tier_target", sa.Text, nullable=False, server_default=""),
            sa.Column("amount_xof", sa.Integer, nullable=False, server_default="0"),
            sa.Column("status", sa.Text, nullable=False, server_default="pending"),
            sa.Column("checkout_url", sa.Text, nullable=False, server_default=""),
            sa.Column("transaction_id", sa.Text, nullable=False, server_default=""),
            sa.Column("raw_json", sa.Text, nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("paid_at", sa.Text, nullable=False, server_default=""),
        )
        op.create_index("idx_payments_user", "payments", ["principal_id"])
        op.create_index("idx_payments_status", "payments", ["status"])


def downgrade() -> None:
    if context.is_offline_mode():
        op.drop_table("payments")
        for column in ("credits", "tokens_out", "tokens_in"):
            op.drop_column("usage_daily", column)
        for column in ("credits_reset_at", "credits_balance", "tier_expires_at", "tier"):
            op.drop_column("users", column)
        return
    conn = op.get_bind()
    if _has_table(conn, "payments"):
        op.drop_table("payments")
    for column in ("credits", "tokens_out", "tokens_in"):
        if _has_column(conn, "usage_daily", column):
            op.drop_column("usage_daily", column)
    for column in ("credits_reset_at", "credits_balance", "tier_expires_at", "tier"):
        if _has_column(conn, "users", column):
            op.drop_column("users", column)
