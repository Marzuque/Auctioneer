"""Load vehicle details from the Copart dataset into the vehicles table.

    python -m app.scripts.import_vehicles ../copart_modeling_ready.csv

One row per VIN (the most recent sale wins). Safe to run again: rows are updated in place.
Only what a VIN *is* (year, make, model, specs) is stored, not SPV values or sale details.
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

from sqlalchemy.orm import Session

from ..db import get_engine
from ..models import Vehicle
from ..services.copart import model_name, norm, to_float, to_int
from ..services.vpic import normalize_vin

CHUNK = 2000
FIELDS = ["year", "make", "model", "trim", "body_style", "engine_liters", "engine_cylinders",
          "drivetrain", "transmission", "fuel_type"]


def read_vehicles(path: Path) -> tuple[dict[str, dict], int]:
    latest: dict[str, tuple[str, dict]] = {}
    skipped = 0
    with open(path, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            vin = normalize_vin(row.get("vin") or "")
            if vin is None:
                skipped += 1
                continue
            rec = {
                "vin": vin, "source": "copart",
                "year": to_int(row.get("year")),
                "make": norm(row.get("make")) or None,
                "model": model_name(row) or None,
                "trim": norm(row.get("trim")) or None,
                "body_style": norm(row.get("body_style")) or None,
                "engine_liters": to_float(row.get("engine_liters")),
                "engine_cylinders": to_int(row.get("engine_cylinders")),
                "drivetrain": row.get("drivetrain") or None,
                "transmission": norm(row.get("transmission")) or None,
                "fuel_type": norm(row.get("fuel_type")) or None,
            }
            sale_date = row.get("sale_date") or ""
            if vin not in latest or sale_date >= latest[vin][0]:
                latest[vin] = (sale_date, rec)
    return {vin: rec for vin, (_, rec) in latest.items()}, skipped


def upsert(session: Session, records: list[dict]) -> None:
    dialect = session.bind.dialect.name
    if dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    elif dialect == "sqlite":
        from sqlalchemy.dialects.sqlite import insert
    else:
        raise SystemExit(f"Unsupported database: {dialect}")
    for i in range(0, len(records), CHUNK):
        stmt = insert(Vehicle).values(records[i:i + CHUNK])
        stmt = stmt.on_conflict_do_update(
            index_elements=["vin"], set_={c: stmt.excluded[c] for c in FIELDS + ["source"]})
        session.execute(stmt)
    session.commit()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv", type=Path)
    args = ap.parse_args(argv)
    vehicles, skipped = read_vehicles(args.csv)
    with Session(get_engine()) as session:
        upsert(session, list(vehicles.values()))
    print(f"Imported {len(vehicles):,} vehicles ({skipped:,} rows skipped for an invalid VIN).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
