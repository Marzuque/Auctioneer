"""Valuations and the maximum bid."""
from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select

from ..deps import DB, Org, OrgContext, get_valuator
from ..models import Appraisal
from ..schemas import AppraisalCreate, AppraisalOut, CostInputs, MaxBidOut, MaxBidRequest, OrgSettings
from ..services import max_bid
from ..services.fees import load_chart
from ..valuation import Valuator, VehicleFeatures
from ..services.vpic import normalize_vin
from .vehicles import Decoder, find_vehicle

router = APIRouter(tags=["appraisals"])

ODOMETER_WARNINGS = {
    "not_actual": "The odometer is branded not actual, so the mileage can't be trusted.",
    "exceeds_mechanical_limits": "The mileage exceeds the odometer's mechanical limits, so the true mileage is unknown.",
    "other_or_unknown": "The odometer status is unknown, so the mileage may be wrong.",
}


def _costs(settings: OrgSettings, c: CostInputs) -> max_bid.Costs:
    def pick(override, default):
        return default if override is None else override
    return max_bid.Costs(
        repair=c.repair_cost,
        recon=pick(c.recon_cost, settings.recon_cost),
        transport=pick(c.transport_cost, settings.transport_cost),
        profit_min_amount=pick(c.profit_min_amount, settings.profit_min_amount),
        profit_percent=pick(c.profit_percent, settings.profit_percent),
    )


def _max_bid(db: DB, ctx: OrgContext, estimate: int, costs_in: CostInputs) -> tuple[dict, max_bid.Costs]:
    settings = OrgSettings.model_validate(ctx.org.settings or {})
    costs = _costs(settings, costs_in)
    chart = load_chart(db, settings.fee_schedule_id)
    result = max_bid.compute(estimate, costs, chart)
    if settings.fee_schedule_id and chart is None:
        result["warnings"].insert(0, "The selected fee schedule no longer exists, so auction fees are not included.")
    return result, costs


def _condition_warnings(f: VehicleFeatures) -> list[str]:
    warnings = []
    if f.odometer_status in ODOMETER_WARNINGS:
        warnings.append(ODOMETER_WARNINGS[f.odometer_status])
    if not f.mileage:
        warnings.append("No mileage given, so the estimate assumes typical mileage.")
    if date.today().year - f.year >= 25:
        warnings.append("Vehicles 25+ years old have little price data; treat the estimate as rough.")
    return warnings


@router.post("/appraisals", response_model=AppraisalOut, status_code=status.HTTP_201_CREATED)
def create_appraisal(body: AppraisalCreate, db: DB, ctx: Org, decoder: Decoder,
                     valuator: Annotated[Valuator, Depends(get_valuator)]):
    """Value a car, work out the maximum bid, and save both to the dealership's history."""
    vin = normalize_vin(body.vin)
    if vin is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            "A VIN is 17 letters and digits, without I, O or Q.")
    year, make, model, trim = body.year, body.make, body.model, body.trim
    if year is None or not make or not model:
        _, vehicle = find_vehicle(db, decoder, vin)
        if vehicle is not None:
            year, make, model = year or vehicle.year, make or vehicle.make, model or vehicle.model
            trim = trim or vehicle.trim
        if year is None or not make or not model:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                                "Couldn't identify this vehicle from its VIN. Send year, make and model.")

    features = VehicleFeatures(
        year=year, make=make, model=model, trim=trim, mileage=body.mileage,
        odometer_status=body.odometer_status, damage=body.damage, title_type=body.title_type,
        runs_drives=body.runs_drives, has_keys=body.has_keys,
    )
    valuation = valuator.predict(features)
    bid, costs = _max_bid(db, ctx, valuation.estimate, body.costs)

    appraisal = Appraisal(
        org_id=ctx.org.id, user_id=ctx.user.id, vin=vin,
        inputs={"vehicle": features.__dict__, "costs": costs.__dict__,
                "fee_schedule_id": bid["fee_schedule_id"]},
        estimate=valuation.estimate, range_low=valuation.low, range_high=valuation.high,
        warnings=_condition_warnings(features) + valuation.warnings,
        model_version=valuation.model_version, max_bid=bid["max_bid"], max_bid_breakdown=bid,
    )
    db.add(appraisal)
    db.commit()
    return appraisal


@router.get("/appraisals", response_model=list[AppraisalOut])
def list_appraisals(db: DB, ctx: Org, vin: str | None = None,
                    limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    """The dealership's appraisal history, newest first."""
    q = select(Appraisal).where(Appraisal.org_id == ctx.org.id)
    if vin:
        q = q.where(Appraisal.vin == vin.strip().upper())
    return db.scalars(q.order_by(Appraisal.created_at.desc()).limit(limit).offset(offset)).all()


@router.get("/appraisals/{appraisal_id}", response_model=AppraisalOut)
def get_appraisal(appraisal_id: uuid.UUID, db: DB, ctx: Org):
    a = db.get(Appraisal, appraisal_id)
    if a is None or a.org_id != ctx.org.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such appraisal.")
    return a


@router.post("/max-bid", response_model=MaxBidOut)
def what_if_max_bid(body: MaxBidRequest, db: DB, ctx: Org):
    """Recalculate the maximum bid with different costs. Nothing is saved."""
    result, _ = _max_bid(db, ctx, body.estimate, body.costs)
    return result
