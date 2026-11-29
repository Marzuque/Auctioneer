"""Turns an estimated value into the most a dealer should bid.

    budget  = estimate - repair - reconditioning - transport - target profit
    max bid = the largest bid where  bid + auction fees(bid) <= budget

Fees depend on the winning price, so the bid is found by binary search. That needs fees to never
go down as the price goes up, which holds for tiered buyer-fee charts; load_fee_schedule checks it.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class Band:
    min_price: Decimal
    flat_fee: Decimal
    percent_fee: Decimal  # 5.5 means 5.5 %


@dataclass(frozen=True)
class FeeChart:
    id: str
    fixed_fees: Decimal
    bands: tuple[Band, ...]  # sorted by min_price, first one at 0

    def fee(self, price: int) -> int:
        """Total buyer fees for a winning bid of `price`, rounded up to whole dollars."""
        band = self.bands[0]
        for b in self.bands:
            if b.min_price <= price:
                band = b
            else:
                break
        total = self.fixed_fees + band.flat_fee + Decimal(price) * band.percent_fee / 100
        return math.ceil(total)


@dataclass(frozen=True)
class Costs:
    repair: int = 0
    recon: int = 0
    transport: int = 0
    profit_min_amount: int = 0
    profit_percent: float = 0.0  # of the estimated value


def profit_target(estimate: int, costs: Costs) -> int:
    return max(costs.profit_min_amount, math.ceil(estimate * costs.profit_percent / 100))


def compute(estimate: int, costs: Costs, chart: FeeChart | None) -> dict:
    profit = profit_target(estimate, costs)
    budget = estimate - costs.repair - costs.recon - costs.transport - profit
    fee = chart.fee if chart else (lambda _price: 0)
    warnings: list[str] = []
    if chart is None:
        warnings.append("No auction fee schedule is selected in the dealership settings, "
                        "so auction fees are not included.")

    bid = 0
    if budget > 0 and fee(0) <= budget:
        lo, hi = 0, budget  # invariant: lo fits
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if mid + fee(mid) <= budget:
                lo = mid
            else:
                hi = mid - 1
        bid = lo
    if bid == 0:
        warnings.append("At these costs this car is not profitable at any price.")

    fees_at_bid = fee(bid) if bid > 0 else 0
    lines = [
        {"label": "Estimated value", "amount": estimate},
        {"label": "Repairs", "amount": -costs.repair},
        {"label": "Reconditioning", "amount": -costs.recon},
        {"label": "Transport", "amount": -costs.transport},
        {"label": "Target profit", "amount": -profit},
        {"label": "Auction fees at the maximum bid", "amount": -fees_at_bid},
    ]
    return {
        "estimate": estimate,
        "max_bid": bid,
        "fees_at_max_bid": fees_at_bid,
        "profit_target": profit,
        "budget_before_fees": budget,
        "fee_schedule_id": chart.id if chart else None,
        "lines": lines,
        "warnings": warnings,
    }
