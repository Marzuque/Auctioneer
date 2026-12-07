"""Database tables.

Every table that holds a dealership's data has an org_id, and every query on it filters by
the caller's org (see deps.OrgContext). Money is stored in whole dollars.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    JSON, Date, DateTime, Float, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint,
    Uuid, func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

ROLE_OWNER = "owner"
ROLE_MEMBER = "member"
ROLES = (ROLE_OWNER, ROLE_MEMBER)


class Base(DeclarativeBase):
    pass


def _now_col() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class User(Base):
    """Mirror of a Supabase auth user, created the first time they call the API."""
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)  # Supabase auth.users.id (token "sub")
    email: Mapped[str] = mapped_column(String(320), nullable=False, index=True)
    created_at: Mapped[datetime] = _now_col()


class Organization(Base):
    """A dealership: the paying customer."""
    __tablename__ = "organizations"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    settings: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)  # schemas.OrgSettings
    created_at: Mapped[datetime] = _now_col()


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (
        # v1: a user belongs to exactly one dealership. Drop this constraint to allow several.
        UniqueConstraint("user_id", name="uq_memberships_one_org_per_user"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    org_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), primary_key=True, index=True)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    created_at: Mapped[datetime] = _now_col()


class Invite(Base):
    """An owner invites a colleague by email. Only a hash of the code is stored."""
    __tablename__ = "invites"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(320), nullable=False)  # stored lower-case
    role: Mapped[str] = mapped_column(String(20), nullable=False, default=ROLE_MEMBER)
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    accepted_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _now_col()


class Vehicle(Base):
    """What a VIN is. Seeded from the Copart dataset, filled in from NHTSA vPIC on demand."""
    __tablename__ = "vehicles"

    vin: Mapped[str] = mapped_column(String(17), primary_key=True)
    year: Mapped[int | None] = mapped_column(Integer)
    make: Mapped[str | None] = mapped_column(String(100))
    model: Mapped[str | None] = mapped_column(String(100))
    trim: Mapped[str | None] = mapped_column(String(100))
    body_style: Mapped[str | None] = mapped_column(String(100))
    engine_liters: Mapped[float | None] = mapped_column(Float)
    engine_cylinders: Mapped[int | None] = mapped_column(Integer)
    drivetrain: Mapped[str | None] = mapped_column(String(100))
    transmission: Mapped[str | None] = mapped_column(String(100))
    fuel_type: Mapped[str | None] = mapped_column(String(100))
    source: Mapped[str] = mapped_column(String(20), nullable=False)  # "copart" | "vpic"
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class FeeSchedule(Base):
    """An auction's buyer-fee chart. Maintained by us, picked by each dealership in its settings."""
    __tablename__ = "fee_schedules"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # slug, e.g. "copart-standard-2026"
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # Per-purchase fees charged at any price (gate fee, internet bid fee, ...), added to every band.
    fixed_fees: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    created_at: Mapped[datetime] = _now_col()


class FeeBand(Base):
    """One row of a fee chart. A band runs from min_price up to the next band's min_price."""
    __tablename__ = "fee_bands"
    __table_args__ = (UniqueConstraint("schedule_id", "min_price", name="uq_fee_bands_schedule_min"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    schedule_id: Mapped[str] = mapped_column(
        ForeignKey("fee_schedules.id", ondelete="CASCADE"), nullable=False, index=True)
    min_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    flat_fee: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    percent_fee: Mapped[Decimal] = mapped_column(Numeric(7, 4), nullable=False, default=0)  # 5.5 = 5.5 %


class Appraisal(Base):
    """One valuation, kept as it was produced. Never updated."""
    __tablename__ = "appraisals"
    __table_args__ = (Index("ix_appraisals_org_created", "org_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    vin: Mapped[str] = mapped_column(String(17), nullable=False, index=True)
    inputs: Mapped[dict] = mapped_column(JSON, nullable=False)          # vehicle + condition + costs used
    estimate: Mapped[int] = mapped_column(Integer, nullable=False)
    range_low: Mapped[int] = mapped_column(Integer, nullable=False)
    range_high: Mapped[int] = mapped_column(Integer, nullable=False)
    warnings: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    model_version: Mapped[str] = mapped_column(String(100), nullable=False)
    max_bid: Mapped[int] = mapped_column(Integer, nullable=False)
    max_bid_breakdown: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = _now_col()


class WatchlistItem(Base):
    """A car the dealership is keeping an eye on. One entry per VIN per dealership."""
    __tablename__ = "watchlist_items"
    __table_args__ = (UniqueConstraint("org_id", "vin", name="uq_watchlist_org_vin"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    vin: Mapped[str] = mapped_column(String(17), nullable=False)
    lot_id: Mapped[str | None] = mapped_column(String(32))
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    sale_date: Mapped[date | None] = mapped_column(Date)
    added_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _now_col()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
