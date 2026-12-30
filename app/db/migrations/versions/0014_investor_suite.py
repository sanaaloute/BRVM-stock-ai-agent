"""Portfolio pro suite (named/virtual portfolios, goals, unified transaction
ledger), notification inbox, and OTP-verified identifier flag.

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-30
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import context, op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None

_PK = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def _tables(conn) -> set[str]:
    if context.is_offline_mode():
        return set()
    return set(sa.inspect(conn).get_table_names())


def _cols(conn, table: str) -> set[str]:
    if context.is_offline_mode():
        return set()
    return {c["name"] for c in sa.inspect(conn).get_columns(table)}


def upgrade() -> None:
    offline = context.is_offline_mode()
    conn = op.get_bind()

    # app_users.identifier_verified (+ mark pre-existing OTP accounts verified)
    if offline or "identifier_verified" not in _cols(conn, "app_users"):
        op.add_column(
            "app_users",
            sa.Column("identifier_verified", sa.Integer(), nullable=False, server_default="0"),
        )
    if not offline:
        # Existing accounts predate the pre-hijacking guard: keep their
        # credentials intact. Only new password-only registrations after
        # this migration start with identifier_verified = 0. Runs even when
        # an earlier create_all already created the column.
        op.execute("UPDATE app_users SET identifier_verified = 1")

    if offline or "portfolio_name" not in _cols(conn, "portfolio"):
        op.add_column(
            "portfolio",
            sa.Column("portfolio_name", sa.Text(), nullable=False, server_default="Principal"),
        )
    if offline or "portfolio_name" not in _cols(conn, "portfolio_dividends"):
        op.add_column(
            "portfolio_dividends",
            sa.Column("portfolio_name", sa.Text(), nullable=False, server_default="Principal"),
        )

    if offline or "portfolio_accounts" not in _tables(conn):
        op.create_table(
            "portfolio_accounts",
            sa.Column("id", _PK, primary_key=True, autoincrement=True),
            sa.Column("telegram_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), sa.ForeignKey("users.telegram_id"), nullable=False),
            sa.Column("name", sa.Text(), nullable=False),
            sa.Column("is_virtual", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("goal_type", sa.Text(), nullable=False, server_default="capital"),
            sa.Column("target_amount", sa.Float(), nullable=True),
            sa.Column("target_date", sa.Text(), nullable=False, server_default=""),
            sa.Column("expected_return_pct", sa.Float(), nullable=False, server_default="8"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("telegram_id", "name"),
        )
        op.create_index("idx_portfolio_accounts_user", "portfolio_accounts", ["telegram_id"])

    if offline or "portfolio_transactions" not in _tables(conn):
        op.create_table(
            "portfolio_transactions",
            sa.Column("id", _PK, primary_key=True, autoincrement=True),
            sa.Column("telegram_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), sa.ForeignKey("users.telegram_id"), nullable=False),
            sa.Column("portfolio_name", sa.Text(), nullable=False, server_default="Principal"),
            sa.Column("side", sa.Text(), nullable=False),
            sa.Column("symbol", sa.Text(), nullable=True),
            sa.Column("quantity", sa.Float(), nullable=False, server_default="0"),
            sa.Column("price", sa.Float(), nullable=False, server_default="0"),
            sa.Column("amount", sa.Float(), nullable=False, server_default="0"),
            sa.Column("fees", sa.Float(), nullable=False, server_default="0"),
            sa.Column("realized_pl", sa.Float(), nullable=True),
            sa.Column("lot_id", sa.Integer(), nullable=True),
            sa.Column("ref_id", sa.Integer(), nullable=True),
            sa.Column("import_id", sa.Integer(), nullable=True),
            sa.Column("tx_date", sa.Text(), nullable=False),
            sa.Column("sgi", sa.Text(), nullable=False, server_default="Non affecté"),
            sa.Column("note", sa.Text(), nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("idx_ptx_user_account", "portfolio_transactions", ["telegram_id", "portfolio_name"])
        op.create_index("idx_ptx_user_side", "portfolio_transactions", ["telegram_id", "side"])

    if offline or "notifications" not in _tables(conn):
        op.create_table(
            "notifications",
            sa.Column("id", _PK, primary_key=True, autoincrement=True),
            sa.Column("telegram_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), sa.ForeignKey("users.telegram_id"), nullable=False),
            sa.Column("kind", sa.Text(), nullable=False, server_default="alert"),
            sa.Column("title", sa.Text(), nullable=False, server_default=""),
            sa.Column("body", sa.Text(), nullable=False, server_default=""),
            sa.Column("symbol", sa.Text(), nullable=True),
            sa.Column("is_read", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("idx_notifications_user_read", "notifications", ["telegram_id", "is_read"])


def downgrade() -> None:
    offline = context.is_offline_mode()
    conn = op.get_bind()
    for table in ("notifications", "portfolio_transactions", "portfolio_accounts"):
        if offline or table in _tables(conn):
            op.drop_table(table)
    if offline or "portfolio_name" in _cols(conn, "portfolio_dividends"):
        op.drop_column("portfolio_dividends", "portfolio_name")
    if offline or "portfolio_name" in _cols(conn, "portfolio"):
        op.drop_column("portfolio", "portfolio_name")
    if offline or "identifier_verified" in _cols(conn, "app_users"):
        op.drop_column("app_users", "identifier_verified")
