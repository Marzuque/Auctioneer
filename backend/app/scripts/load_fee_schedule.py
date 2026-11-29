"""Add or replace an auction fee schedule from a JSON file.

    python -m app.scripts.load_fee_schedule data/fee_schedules/my-schedule.json

File format (amounts in dollars; percent_fee 5.5 means 5.5 % of the winning bid):
    {"id": "copart-standard-2026", "name": "Copart standard buyer fees (2026)",
     "notes": "Source and date checked", "fixed_fees": 0,
     "bands": [{"min_price": 0, "flat_fee": 25, "percent_fee": 0}, ...]}
A band applies from its min_price up to the next band's min_price.
"""
from __future__ import annotations

import argparse
import json
import sys
from decimal import Decimal
from pathlib import Path

from sqlalchemy import delete
from sqlalchemy.orm import Session

from ..db import get_engine
from ..models import FeeBand, FeeSchedule
from ..services.fees import validate_bands
from ..services.max_bid import Band


def parse(data: dict) -> tuple[FeeSchedule, list[Band]]:
    bands = sorted((Band(Decimal(str(b["min_price"])), Decimal(str(b.get("flat_fee", 0))),
                         Decimal(str(b.get("percent_fee", 0)))) for b in data["bands"]),
                   key=lambda b: b.min_price)
    validate_bands(bands)
    schedule = FeeSchedule(id=data["id"], name=data["name"], notes=data.get("notes", ""),
                           fixed_fees=Decimal(str(data.get("fixed_fees", 0))))
    return schedule, bands


def save(session: Session, schedule: FeeSchedule, bands: list[Band]) -> None:
    session.merge(schedule)
    session.flush()
    session.execute(delete(FeeBand).where(FeeBand.schedule_id == schedule.id))
    session.add_all(FeeBand(schedule_id=schedule.id, min_price=b.min_price, flat_fee=b.flat_fee,
                            percent_fee=b.percent_fee) for b in bands)
    session.commit()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", type=Path)
    args = ap.parse_args(argv)
    try:
        schedule, bands = parse(json.loads(args.file.read_text(encoding="utf-8")))
    except (KeyError, ValueError) as e:
        raise SystemExit(f"Bad fee schedule file: {e}")
    with Session(get_engine()) as session:
        save(session, schedule, bands)
    print(f"Saved fee schedule {schedule.id!r} with {len(bands)} bands.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
