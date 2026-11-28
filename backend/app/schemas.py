"""Request and response bodies. These are what the frontend sees in /docs."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

Role = Literal["owner", "member"]
OdometerStatus = Literal["actual", "not_actual", "exceeds_mechanical_limits", "other_or_unknown"]


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- accounts and dealerships ------------------------------------------------------------------

class UserOut(_Out):
    id: uuid.UUID
    email: str


class OrgOut(_Out):
    id: uuid.UUID
    name: str
    created_at: datetime


class MeOut(BaseModel):
    user: UserOut
    org: OrgOut | None
    role: Role | None


class OrgCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class OrgUpdate(OrgCreate):
    pass


class MemberOut(BaseModel):
    user_id: uuid.UUID
    email: str
    role: Role
    joined_at: datetime


class MemberUpdate(BaseModel):
    role: Role


class InviteCreate(BaseModel):
    email: EmailStr
    role: Role = "member"


class InviteOut(_Out):
    id: uuid.UUID
    email: str
    role: Role
    expires_at: datetime
    created_at: datetime


class InviteCreated(InviteOut):
    code: str = Field(description="Shown once. Send the url to the invitee; only a hash is stored.")
    url: str


class OrgSettings(BaseModel):
    """Defaults for the max-bid calculation. Each appraisal can override them."""
    recon_cost: int = Field(default=0, ge=0, le=10_000_000)
    transport_cost: int = Field(default=0, ge=0, le=10_000_000)
    profit_min_amount: int = Field(default=0, ge=0, le=10_000_000,
                                   description="Minimum profit per car, in dollars.")
    profit_percent: float = Field(default=0, ge=0, le=100,
                                  description="Target profit as % of the estimated value. "
                                              "The larger of this and profit_min_amount is used.")
    fee_schedule_id: str | None = Field(default=None, description="From GET /fee-schedules.")


class FeeScheduleOut(_Out):
    id: str
    name: str
    notes: str


# --- vehicles ----------------------------------------------------------------------------------

class VehicleOut(_Out):
    vin: str
    year: int | None
    make: str | None
    model: str | None
    trim: str | None
    body_style: str | None
    engine_liters: float | None
    engine_cylinders: int | None
    drivetrain: str | None
    transmission: str | None
    fuel_type: str | None
    source: Literal["copart", "vpic"]


# --- appraisals and max bid --------------------------------------------------------------------

class CostInputs(BaseModel):
    """Costs for this car. Leave a field out to use the dealership's default from settings."""
    repair_cost: int = Field(default=0, ge=0, le=10_000_000)
    recon_cost: int | None = Field(default=None, ge=0, le=10_000_000)
    transport_cost: int | None = Field(default=None, ge=0, le=10_000_000)
    profit_min_amount: int | None = Field(default=None, ge=0, le=10_000_000)
    profit_percent: float | None = Field(default=None, ge=0, le=100)


class AppraisalCreate(BaseModel):
    vin: str = Field(min_length=17, max_length=17)
    # Leave year/make/model out to fill them from GET /vehicles/{vin}.
    year: int | None = Field(default=None, ge=1900, le=2100)
    make: str | None = Field(default=None, max_length=100)
    model: str | None = Field(default=None, max_length=100)
    trim: str | None = Field(default=None, max_length=100)
    mileage: int | None = Field(default=None, ge=0, le=2_000_000)
    odometer_status: OdometerStatus = "actual"
    damage: str | None = Field(default=None, max_length=200, examples=["FRONT END | SIDE"])
    title_type: str | None = Field(default=None, max_length=10, examples=["SV", "CT"])
    runs_drives: str | None = Field(default=None, max_length=50, examples=["Run & Drive Verified"])
    has_keys: bool | None = None
    costs: CostInputs = CostInputs()


class BreakdownLine(BaseModel):
    label: str
    amount: int


class MaxBidOut(BaseModel):
    estimate: int
    max_bid: int
    fees_at_max_bid: int
    profit_target: int
    budget_before_fees: int
    fee_schedule_id: str | None
    lines: list[BreakdownLine]
    warnings: list[str]


class MaxBidRequest(BaseModel):
    estimate: int = Field(ge=0, le=10_000_000)
    costs: CostInputs = CostInputs()


class AppraisalOut(_Out):
    id: uuid.UUID
    vin: str
    user_id: uuid.UUID | None
    created_at: datetime
    inputs: dict
    estimate: int
    range_low: int
    range_high: int
    warnings: list[str]
    model_version: str
    max_bid: int
    max_bid_breakdown: MaxBidOut


class AppraisalSummary(_Out):
    id: uuid.UUID
    estimate: int
    max_bid: int
    created_at: datetime


# --- watchlist ---------------------------------------------------------------------------------

class WatchlistCreate(BaseModel):
    vin: str = Field(min_length=17, max_length=17)
    lot_id: str | None = Field(default=None, max_length=32)
    notes: str = Field(default="", max_length=5000)
    sale_date: date | None = None


class WatchlistUpdate(BaseModel):
    """Only the fields sent are changed. Send null to clear one."""
    lot_id: str | None = Field(default=None, max_length=32)
    notes: str | None = Field(default=None, max_length=5000)
    sale_date: date | None = None


class WatchlistOut(BaseModel):
    id: uuid.UUID
    vin: str
    lot_id: str | None
    notes: str
    sale_date: date | None
    added_by: uuid.UUID | None
    created_at: datetime
    updated_at: datetime
    latest_appraisal: AppraisalSummary | None = Field(
        description="The dealership's newest appraisal of this VIN, if any.")
