"""Placeholder model: the typical SPV of similar vehicles, from the labelled dataset.

It looks for the narrowest group with enough examples: make+model+year, then make+year, then make,
then everything. It ignores mileage and condition, so it is only good enough to build the app
against until the real model is trained.

Build the file:  python -m app.valuation.baseline ../copart_with_spv.csv models/baseline.json
"""
from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from ..services.copart import model_name, norm, to_int
from . import Valuation, VehicleFeatures

MIN_GROUP_SIZE = 20


def _keys(make: str, model: str, year: int | None) -> list[tuple[str, str]]:
    """(group key, description), narrowest first."""
    keys = []
    if year is not None:
        keys.append((f"{make}|{model}|{year}", "same make, model and year"))
        keys.append((f"{make}||{year}", "same make and year"))
    keys.append((f"{make}||", "same make"))
    keys.append(("*", "all vehicles"))
    return keys


class BaselineValuator:
    def __init__(self, data: dict):
        self.version = data["version"]
        self.min_group_size = data.get("min_group_size", MIN_GROUP_SIZE)
        self.groups: dict[str, list[int]] = data["groups"]  # key -> [n, p10, p50, p90]

    def predict(self, f: VehicleFeatures) -> Valuation:
        for i, (key, desc) in enumerate(_keys(norm(f.make), norm(f.model), f.year)):
            g = self.groups.get(key)
            if g is None or g[0] < self.min_group_size:
                continue
            n, p10, p50, p90 = g
            warnings = ["Placeholder model: based only on make, model and year; "
                        "mileage and condition are not taken into account yet."]
            if i > 0:
                warnings.append(f"Few examples of this exact vehicle; estimated from {desc} ({n:,} vehicles).")
            return Valuation(estimate=p50, low=p10, high=p90, model_version=self.version, warnings=warnings)
        raise ValueError("baseline model has no '*' group")


def build(source: Path) -> dict:
    """Compute the groups from a CSV with Copart columns plus spv_private_value.

    Works with merge.py's copart_with_spv.csv (only spv_status=ok rows are used) and with
    cleaned files that have no spv_status column (every row with a value is used)."""
    values: dict[str, list[int]] = defaultdict(list)
    with open(source, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            if row.get("spv_status") not in (None, "ok"):  # None: the file has no such column
                continue
            value = to_int(row.get("spv_private_value"))
            if not value or value <= 0:
                continue
            for key, _ in _keys(norm(row.get("make")), model_name(row), to_int(row.get("year"))):
                values[key].append(value)

    if "*" not in values:
        raise SystemExit(f"No priced rows (spv_private_value > 0, spv_status ok if present) in {source}")
    groups = {}
    for key, vals in values.items():
        if len(vals) < 2:
            continue
        deciles = statistics.quantiles(vals, n=10)
        groups[key] = [len(vals), round(deciles[0]), round(statistics.median(vals)), round(deciles[-1])]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d")
    return {"kind": "baseline", "version": f"baseline-{stamp}", "min_group_size": MIN_GROUP_SIZE,
            "groups": groups}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", type=Path,
                    help="copart_with_spv.csv from spv_scraper.merge, or a cleaned file like copart_ml_dataset.csv")
    ap.add_argument("out", type=Path, nargs="?", default=Path("models/baseline.json"))
    args = ap.parse_args(argv)
    data = build(args.source)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(data), encoding="utf-8")
    print(f"Wrote {args.out}: {len(data['groups']):,} groups, "
          f"{data['groups']['*'][0]:,} priced vehicles, version {data['version']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
