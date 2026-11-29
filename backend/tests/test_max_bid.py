from decimal import Decimal

import pytest

from app.services.fees import validate_bands
from app.services.max_bid import Band, Costs, FeeChart, compute

D = Decimal
CHART = FeeChart(id="t", fixed_fees=D(100), bands=(
    Band(D(0), D(50), D(0)), Band(D(1000), D(300), D(0)), Band(D(8000), D(0), D(6)),
))


def test_fee_lookup():
    assert CHART.fee(0) == 150
    assert CHART.fee(999) == 150
    assert CHART.fee(1000) == 400
    assert CHART.fee(10_000) == 100 + 600


def test_no_fees():
    r = compute(10_000, Costs(repair=2000, recon=500, transport=300, profit_min_amount=1000), None)
    assert r["max_bid"] == 10_000 - 2000 - 500 - 300 - 1000
    assert r["fees_at_max_bid"] == 0 and r["warnings"]


def test_max_bid_is_the_largest_that_fits():
    costs = Costs(repair=1000, profit_percent=10)
    r = compute(20_000, costs, CHART)
    budget = 20_000 - 1000 - 2000
    assert r["profit_target"] == 2000 and r["budget_before_fees"] == budget
    bid = r["max_bid"]
    assert bid + CHART.fee(bid) <= budget < (bid + 1) + CHART.fee(bid + 1)
    assert r["warnings"] == []


def test_lines_add_up():
    r = compute(20_000, Costs(repair=1000, recon=400, transport=200, profit_min_amount=1500), CHART)
    leftover = sum(line["amount"] for line in r["lines"]) - r["max_bid"]
    assert 0 <= leftover < 2  # rounding slack only


def test_profit_uses_larger_of_amount_and_percent():
    assert compute(10_000, Costs(profit_min_amount=500, profit_percent=10), None)["profit_target"] == 1000
    assert compute(10_000, Costs(profit_min_amount=1500, profit_percent=10), None)["profit_target"] == 1500


def test_unprofitable():
    r = compute(3000, Costs(repair=4000), CHART)
    assert r["max_bid"] == 0 and r["fees_at_max_bid"] == 0
    assert any("not profitable" in w for w in r["warnings"])
    # Budget positive but smaller than the minimum fee.
    assert compute(1000, Costs(repair=900), CHART)["max_bid"] == 0


def test_band_validation():
    validate_bands(list(CHART.bands))
    with pytest.raises(ValueError):
        validate_bands([Band(D(100), D(0), D(0))])
    with pytest.raises(ValueError):
        validate_bands([Band(D(0), D(500), D(0)), Band(D(1000), D(100), D(0))])  # fee drops
