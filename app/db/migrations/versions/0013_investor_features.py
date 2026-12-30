"""Rich investor alerts: multi-type conditions, frequency and personal note.

Adds to target_alerts:
- alert_type (price | change_pct | volume | rsi | sma | sma_cross | per | undervalued)
- frequency (once | daily — daily fires at most once per UTC day while condition holds)
- note (free-text personal reminder attached to the push notification, <=100 chars)
- indicator (auxiliary parameter, e.g. SMA period '20'/'50'/'200')
- last_triggered_date (ISO YYYY-MM-DD of last fire, used for daily frequency cap)

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-29
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import context, op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None

_COLUMNS = (
    ("alert_type", sa.Column("alert_type", sa.Text, nullable=False, server_default="price")),
    ("frequency", sa.Column("frequency", sa.Text, nullable=False, server_default="once")),
    ("note", sa.Column("note", sa.Text, nullable=False, server_default="")),
    ("indicator", sa.Column("indicator", sa.Text, nullable=False, server_default="")),
    ("last_triggered_date", sa.Column("last_triggered_date", sa.Text, nullable=False, server_default="")),
)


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
        for _, ddl in _COLUMNS:
            op.add_column("target_alerts", ddl)
        return
    conn = op.get_bind()
    for name, ddl in _COLUMNS:
        if not _has_column(conn, "target_alerts", name):
            op.add_column("target_alerts", ddl)


def downgrade() -> None:
    if context.is_offline_mode():
        for name, _ in reversed(_COLUMNS):
            op.drop_column("target_alerts", name)
        return
    conn = op.get_bind()
    for name, _ in reversed(_COLUMNS):
        if _has_column(conn, "target_alerts", name):
            op.drop_column("target_alerts", name)
