"""Declarative models for the user database.

Schema matches the legacy hand-rolled DDL exactly (table/column names, uniques,
FKs, partial index) so existing SQLite/PostgreSQL databases are adopted as-is
by migration 0001. String columns are Text (legacy PostgreSQL used TEXT).

Mobile app identity: every app user (see AppUser) owns a *principal id* — an
integer used as the ``telegram_id`` key across the legacy tables (the column
names predate the mobile app; kept for back-compat with existing databases).
App-only users get a synthetic negative id. Legacy helpers in
app.utils.user_db therefore work unchanged for mobile users.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Rowid-alias PK on SQLite (INTEGER PRIMARY KEY), BIGSERIAL on PostgreSQL.
_pk_int = BigInteger().with_variant(Integer, "sqlite")
# Legacy users.telegram_id: INTEGER on SQLite, BIGINT on PostgreSQL.
_telegram_id_type = BigInteger().with_variant(Integer, "sqlite")


class Base(DeclarativeBase):
    pass


class AppUser(Base):
    """Mobile app user. ``principal_id`` is the integer identity key used across
    the legacy user tables (telegram_id column): the real Telegram id when
    linked, a synthetic negative id for app-only users."""

    __tablename__ = "app_users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    principal_id: Mapped[int] = mapped_column(BigInteger, nullable=False, unique=True)
    email: Mapped[str | None] = mapped_column(Text, nullable=True, unique=True)
    phone: Mapped[str | None] = mapped_column(Text, nullable=True, unique=True)
    # Real linked Telegram id (== principal_id when linked); NULL for app-only.
    telegram_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True, unique=True)
    # Password auth (scrypt, "salt$hash"); NULL until the user sets one. OTP
    # codes remain available as an alternative once delivery is configured.
    password_hash: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Profil éditable depuis l'app : nom affiché et photo (fichier local,
    # chemin relatif dans le dossier des avatars).
    display_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    photo_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    # 1 once ownership of email/phone has been proven via OTP; 0 for accounts
    # pre-registered by password only (OTP login claims & clears such passwords).
    identifier_verified: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    is_active: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class OtpCode(Base):
    """One-time login codes (email or SMS). Codes are stored hashed."""

    __tablename__ = "otp_codes"

    id: Mapped[int] = mapped_column(_pk_int, primary_key=True, autoincrement=True)
    identifier: Mapped[str] = mapped_column(Text, nullable=False)  # normalized email/phone
    channel: Mapped[str] = mapped_column(Text, nullable=False)  # 'email' | 'phone'
    code_hash: Mapped[str] = mapped_column(Text, nullable=False)
    purpose: Mapped[str] = mapped_column(Text, nullable=False, server_default="login")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class RefreshToken(Base):
    """Hashed refresh tokens for the mobile app (revocable)."""

    __tablename__ = "refresh_tokens"

    id: Mapped[int] = mapped_column(_pk_int, primary_key=True, autoincrement=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("app_users.id"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Device(Base):
    """FCM-registered mobile devices (push notifications)."""

    __tablename__ = "devices"

    id: Mapped[int] = mapped_column(_pk_int, primary_key=True, autoincrement=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("app_users.id"), nullable=False
    )
    fcm_token: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    platform: Mapped[str] = mapped_column(Text, nullable=False)  # 'android' | 'ios'
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class User(Base):
    __tablename__ = "users"

    telegram_id: Mapped[int] = mapped_column(_telegram_id_type, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    # Added by a later ALTER in the legacy code: TEXT on both backends.
    help_sent_at: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Subscription tier (app.services.tiers): free | standard | pro. Paid tiers
    # carry an ISO expiry; the credit cycle downgrades them on access.
    tier: Mapped[str] = mapped_column(Text, nullable=False, server_default="free")
    tier_expires_at: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    # AI credits (app.services.pricing): NULL balance = cycle not yet opened —
    # the first credit check assigns the tier allotment and opens its 30-day
    # cycle.
    credits_balance: Mapped[float | None] = mapped_column(Float, nullable=True)
    credits_reset_at: Mapped[str] = mapped_column(Text, nullable=False, server_default="")


class AppSetting(Base):
    """Admin-editable key/value settings (release metadata etc.). Values
    override env fallbacks where both exist (see app.api.mobile._app_release_meta)."""

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False, server_default="")


class Payment(Base):
    """Mobile-money subscription purchase via YengaPay hosted checkout.

    The provider only notifies our webhook with the merchant ``reference``;
    ``intent_id`` stores the provider's payment-intent id when the creation
    response carries one (used for best-effort live status reconciliation).
    """

    __tablename__ = "payments"
    __table_args__ = (
        Index("idx_payments_user", "principal_id"),
        Index("idx_payments_status", "status"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    principal_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.telegram_id"), nullable=False
    )
    reference: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    intent_id: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    tier_target: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    amount_xof: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    # pending | paid | failed | cancelled
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="pending")
    checkout_url: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    transaction_id: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    raw_json: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    paid_at: Mapped[str] = mapped_column(Text, nullable=False, server_default="")


class Portfolio(Base):
    """Portfolio buy lots: one row per purchase. The same symbol may appear
    many times (each buy at its own price/date/quantity); positions are
    aggregated per symbol (weighted average buy price) by the user_db helpers."""

    __tablename__ = "portfolio"
    __table_args__ = (
        Index("idx_portfolio_telegram", "telegram_id"),
    )

    id: Mapped[int] = mapped_column(_pk_int, primary_key=True, autoincrement=True)
    telegram_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.telegram_id"), nullable=False
    )
    symbol: Mapped[str] = mapped_column(Text, nullable=False)
    sgi: Mapped[str | None] = mapped_column(Text, nullable=True)
    portfolio_name: Mapped[str] = mapped_column(Text, nullable=False, server_default="Principal")
    buy_price: Mapped[float] = mapped_column(Float, nullable=False)
    buy_date: Mapped[str] = mapped_column(Text, nullable=False)
    quantity: Mapped[float] = mapped_column(Float, nullable=False, server_default="1")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class PortfolioImport(Base):
    """Metadata and validated transactions for one imported SGI document."""

    __tablename__ = "portfolio_imports"
    __table_args__ = (
        UniqueConstraint("telegram_id", "content_hash"),
        Index("idx_portfolio_imports_user", "telegram_id"),
    )

    id: Mapped[int] = mapped_column(_pk_int, primary_key=True, autoincrement=True)
    telegram_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.telegram_id"), nullable=False
    )
    content_hash: Mapped[str] = mapped_column(Text, nullable=False)
    transactions_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class PortfolioDividend(Base):
    """Dividend payment extracted from an SGI document."""

    __tablename__ = "portfolio_dividends"
    __table_args__ = (
        Index("idx_dividends_user_sgi", "telegram_id", "sgi"),
    )

    id: Mapped[int] = mapped_column(_pk_int, primary_key=True, autoincrement=True)
    telegram_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.telegram_id"), nullable=False
    )
    import_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("portfolio_imports.id"), nullable=True
    )
    sgi: Mapped[str] = mapped_column(Text, nullable=False)
    symbol: Mapped[str] = mapped_column(Text, nullable=False)
    amount: Mapped[float] = mapped_column(Float, nullable=False)
    portfolio_name: Mapped[str] = mapped_column(Text, nullable=False, server_default="Principal")
    payment_date: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Tracking(Base):
    __tablename__ = "tracking"
    __table_args__ = (
        UniqueConstraint("telegram_id", "symbol"),
        Index("idx_tracking_telegram", "telegram_id"),
    )

    id: Mapped[int] = mapped_column(_pk_int, primary_key=True, autoincrement=True)
    telegram_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.telegram_id"), nullable=False
    )
    symbol: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class TargetAlert(Base):
    __tablename__ = "target_alerts"
    __table_args__ = (
        CheckConstraint("direction IN ('above', 'below')"),
        Index("idx_targets_telegram", "telegram_id"),
        Index(
            "idx_targets_pending",
            "notified",
            sqlite_where=text("notified = 0"),
            postgresql_where=text("notified = 0"),
        ),
    )

    id: Mapped[int] = mapped_column(_pk_int, primary_key=True, autoincrement=True)
    telegram_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.telegram_id"), nullable=False
    )
    symbol: Mapped[str] = mapped_column(Text, nullable=False)
    target_price: Mapped[float] = mapped_column(Float, nullable=False)
    direction: Mapped[str] = mapped_column(Text, nullable=False)
    alert_type: Mapped[str] = mapped_column(Text, nullable=False, server_default="price")
    frequency: Mapped[str] = mapped_column(Text, nullable=False, server_default="once")
    note: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    indicator: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    last_triggered_date: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    notified: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class UsageDaily(Base):
    __tablename__ = "usage_daily"

    user_id: Mapped[str] = mapped_column(Text, primary_key=True)
    day: Mapped[str] = mapped_column(Text, primary_key=True)
    count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    # Token metering + AI-credit spend (app.services.pricing); count doubles as
    # the request counter on both quota modes.
    tokens_in: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    tokens_out: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    credits: Mapped[float] = mapped_column(Float, nullable=False, server_default="0")


class ThreadActivity(Base):
    """Last-activity bookkeeping per conversation thread (ephemeral TTL data).

    Lives in the shared user DB (brvm_bot.db / DATABASE_URL) — moved out of the
    checkpoint DB; no data migration needed for this bookkeeping table.
    """

    __tablename__ = "thread_activity"

    thread_id: Mapped[str] = mapped_column(Text, primary_key=True)
    last_seen: Mapped[float] = mapped_column(Float)


class DigestSubscription(Base):
    __tablename__ = "digest_subscriptions"

    telegram_id: Mapped[int] = mapped_column(
        _telegram_id_type, ForeignKey("users.telegram_id"), primary_key=True
    )
    frequency: Mapped[str] = mapped_column(Text, nullable=False)  # 'daily' | 'weekly'
    enabled: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class MarketSnapshot(Base):
    """Daily post-close snapshot of the full BRVM palmarès (one row per symbol
    per day). Refreshed by the scheduled job after market close; the mobile API
    serves this instead of scraping on every request. ``asset_type`` is 'stock'
    for the actions palmarès and 'bond' for the obligations snapshot."""

    __tablename__ = "market_snapshots"
    __table_args__ = (Index("idx_market_snapshots_day", "day"),)

    id: Mapped[int] = mapped_column(_pk_int, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(Text, nullable=False)
    day: Mapped[str] = mapped_column(Text, nullable=False)  # YYYY-MM-DD (UTC)
    asset_type: Mapped[str] = mapped_column(Text, nullable=False, server_default="stock")
    name: Mapped[str | None] = mapped_column(Text, nullable=True)
    price: Mapped[float | None] = mapped_column(Float, nullable=True)
    prev_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    variation_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    volume: Mapped[float | None] = mapped_column(Float, nullable=True)
    value_fcfa: Mapped[float | None] = mapped_column(Float, nullable=True)
    capitalisation: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class SgiBroker(Base):
    """SGI (courtier) profile stored locally: the app shows details in-app
    instead of sending users to external sites. Refreshed weekly."""

    __tablename__ = "sgi_brokers"

    id: Mapped[int] = mapped_column(_pk_int, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    country: Mapped[str | None] = mapped_column(Text, nullable=True)
    country_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    phone: Mapped[str | None] = mapped_column(Text, nullable=True)
    email: Mapped[str | None] = mapped_column(Text, nullable=True)
    website: Mapped[str | None] = mapped_column(Text, nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    info: Mapped[str | None] = mapped_column(Text, nullable=True)
    min_amount: Mapped[str | None] = mapped_column(Text, nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    other_countries: Mapped[str | None] = mapped_column(Text, nullable=True)
    detail_text: Mapped[str | None] = mapped_column(Text, nullable=True)  # enriched conditions page
    raw_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ScoreSnapshot(Base):
    __tablename__ = "score_snapshots"
    __table_args__ = (Index("idx_snapshots_symbol_day", "symbol", "day"),)

    id: Mapped[int] = mapped_column(_pk_int, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(Text, nullable=False)
    day: Mapped[str] = mapped_column(Text, nullable=False)
    score: Mapped[float] = mapped_column(Float, nullable=False)
    signal: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    details_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class AiPrediction(Base):
    """Daily post-close AI prediction per symbol (direction, confidence,
    targets). Computed by app.services.predictions after market close; the
    mobile API serves the latest day."""

    __tablename__ = "ai_predictions"
    __table_args__ = (Index("idx_predictions_symbol_day", "symbol", "day"),)

    id: Mapped[int] = mapped_column(_pk_int, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(Text, nullable=False)
    day: Mapped[str] = mapped_column(Text, nullable=False)  # YYYY-MM-DD (UTC)
    direction: Mapped[str] = mapped_column(Text, nullable=False, server_default="")  # hausse|baisse|neutre
    confidence_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    expected_move_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    price: Mapped[float | None] = mapped_column(Float, nullable=True)
    target_low: Mapped[float | None] = mapped_column(Float, nullable=True)
    target_high: Mapped[float | None] = mapped_column(Float, nullable=True)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    signal: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    explanation: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    details_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class PortfolioAccount(Base):
    """Named portfolio (real or virtual/simulation) owned by an app user."""

    __tablename__ = "portfolio_accounts"
    __table_args__ = (
        UniqueConstraint("telegram_id", "name"),
        Index("idx_portfolio_accounts_user", "telegram_id"),
    )

    id: Mapped[int] = mapped_column(_pk_int, primary_key=True, autoincrement=True)
    telegram_id: Mapped[int] = mapped_column(_telegram_id_type, ForeignKey("users.telegram_id"), nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    is_virtual: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    goal_type: Mapped[str] = mapped_column(Text, nullable=False, server_default="capital")
    target_amount: Mapped[float | None] = mapped_column(Float, nullable=True)
    target_date: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    expected_return_pct: Mapped[float] = mapped_column(Float, nullable=False, server_default="8")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class PortfolioTransaction(Base):
    """Unified portfolio cash-flow & securities ledger (buy/sell/dividend/deposit/withdrawal)."""

    __tablename__ = "portfolio_transactions"
    __table_args__ = (
        Index("idx_ptx_user_account", "telegram_id", "portfolio_name"),
        Index("idx_ptx_user_side", "telegram_id", "side"),
    )

    id: Mapped[int] = mapped_column(_pk_int, primary_key=True, autoincrement=True)
    telegram_id: Mapped[int] = mapped_column(_telegram_id_type, ForeignKey("users.telegram_id"), nullable=False)
    portfolio_name: Mapped[str] = mapped_column(Text, nullable=False, server_default="Principal")
    side: Mapped[str] = mapped_column(Text, nullable=False)
    symbol: Mapped[str | None] = mapped_column(Text, nullable=True)
    quantity: Mapped[float] = mapped_column(Float, nullable=False, server_default="0")
    price: Mapped[float] = mapped_column(Float, nullable=False, server_default="0")
    amount: Mapped[float] = mapped_column(Float, nullable=False, server_default="0")
    fees: Mapped[float] = mapped_column(Float, nullable=False, server_default="0")
    realized_pl: Mapped[float | None] = mapped_column(Float, nullable=True)
    lot_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ref_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    import_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tx_date: Mapped[str] = mapped_column(Text, nullable=False)
    sgi: Mapped[str] = mapped_column(Text, nullable=False, server_default="Non affecté")
    note: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Notification(Base):
    """Persistent in-app notification inbox (alerts, digests, system notices)."""

    __tablename__ = "notifications"
    __table_args__ = (
        Index("idx_notifications_user_read", "telegram_id", "is_read"),
    )

    id: Mapped[int] = mapped_column(_pk_int, primary_key=True, autoincrement=True)
    telegram_id: Mapped[int] = mapped_column(_telegram_id_type, ForeignKey("users.telegram_id"), nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False, server_default="alert")
    title: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    body: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    symbol: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_read: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
