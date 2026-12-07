from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import FeeBand, FeeSchedule
from .max_bid import Band, FeeChart


def validate_bands(bands: list[Band]) -> None:
    """Bands must start at 0, be sorted, and fees must never drop as the price rises."""
    if not bands or bands[0].min_price != 0:
        raise ValueError("the first fee band must start at 0")
    for prev, cur in zip(bands, bands[1:]):
        if cur.min_price <= prev.min_price:
            raise ValueError(f"fee bands are not in increasing order at {cur.min_price}")
        # Fee just below the boundary vs at it. Bands are linear, so checking edges is enough.
        below = prev.flat_fee + (cur.min_price - Decimal("0.01")) * prev.percent_fee / 100
        at = cur.flat_fee + cur.min_price * cur.percent_fee / 100
        if at < below:
            raise ValueError(f"fees go down at {cur.min_price}; the max-bid search needs them to rise")
    if any(b.flat_fee < 0 or b.percent_fee < 0 for b in bands):
        raise ValueError("fees cannot be negative")


def load_chart(db: Session, schedule_id: str | None) -> FeeChart | None:
    if not schedule_id:
        return None
    schedule = db.get(FeeSchedule, schedule_id)
    if schedule is None:
        return None
    rows = db.scalars(select(FeeBand).where(FeeBand.schedule_id == schedule_id).order_by(FeeBand.min_price))
    bands = tuple(Band(r.min_price, r.flat_fee, r.percent_fee) for r in rows)
    if not bands:
        return None
    return FeeChart(id=schedule.id, fixed_fees=schedule.fixed_fees, bands=bands)
