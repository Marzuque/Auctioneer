import csv
import json

import pytest

from app.models import Vehicle
from app.scripts.import_vehicles import read_vehicles, upsert
from app.scripts.load_fee_schedule import parse
from app.valuation import VehicleFeatures, load
from app.valuation.baseline import build

COLUMNS = ["lot_id", "vin", "sale_date", "year", "make", "model_group", "model_detail", "trim", "body_style",
           "engine_liters", "engine_cylinders", "drivetrain", "transmission", "fuel_type",
           "spv_status", "spv_private_value"]


def _csv(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        for r in rows:
            w.writerow({c: r.get(c, "") for c in COLUMNS})
    return path


def test_import_vehicles(tmp_path, db_session):
    path = _csv(tmp_path / "c.csv", [
        {"vin": "1C6RR6FG0FS518330", "sale_date": "2025-11-01", "year": "2015", "make": "ram",
         "model_group": "1500", "engine_liters": "3.6", "engine_cylinders": "6"},
        {"vin": "1C6RR6FG0FS518330", "sale_date": "2025-12-01", "year": "2015", "make": "RAM",
         "model_group": "1500", "trim": "ST"},                                  # newer sale wins
        {"vin": "1GCRAAED9RZ182134", "year": "2024", "make": "CHEVROLET",
         "model_group": "ALL Models", "model_detail": "SILVERADO"},             # model fallback
        {"vin": "BADVIN", "year": "2020", "make": "X"},
    ])
    vehicles, skipped = read_vehicles(path)
    assert skipped == 1 and len(vehicles) == 2
    upsert(db_session, list(vehicles.values()))
    upsert(db_session, list(vehicles.values()))  # re-runnable
    ram = db_session.get(Vehicle, "1C6RR6FG0FS518330")
    assert (ram.make, ram.trim, ram.engine_liters) == ("RAM", "ST", None)
    assert db_session.get(Vehicle, "1GCRAAED9RZ182134").model == "SILVERADO"


def test_baseline_build_and_predict(tmp_path):
    rows = [{"make": "TOYOTA", "model_group": "CAMRY", "year": "2018", "spv_status": "ok",
             "spv_private_value": str(10_000 + i * 100)} for i in range(25)]
    rows += [{"make": "TOYOTA", "model_group": "PRIUS", "year": "2018", "spv_status": "ok",
              "spv_private_value": "9000"} for _ in range(3)]
    rows += [{"make": "TOYOTA", "model_group": "CAMRY", "year": "2018", "spv_status": "not_found"}]
    data = build(_csv(tmp_path / "spv.csv", rows))
    path = tmp_path / "baseline.json"
    path.write_text(json.dumps(data))
    model = load(path)

    camry = model.predict(VehicleFeatures(year=2018, make="Toyota", model="camry"))
    assert camry.low < camry.estimate < camry.high and camry.estimate == 11_200
    assert len(camry.warnings) == 1
    # Only 3 Priuses: falls back to make + year.
    prius = model.predict(VehicleFeatures(year=2018, make="TOYOTA", model="PRIUS"))
    assert any("same make and year" in w for w in prius.warnings)
    # Unknown make: falls back to everything.
    other = model.predict(VehicleFeatures(year=2018, make="ZZZ", model="Q"))
    assert any("all vehicles" in w for w in other.warnings)


def test_baseline_from_file_without_status_column(tmp_path):
    path = tmp_path / "ml.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["make", "model_group", "year", "spv_private_value"])
        w.writeheader()
        w.writerows({"make": "FORD", "model_group": "F150", "year": "2019", "spv_private_value": str(20_000 + i)}
                    for i in range(21))
        w.writerow({"make": "FORD", "model_group": "F150", "year": "2019", "spv_private_value": ""})
    n, _p10, median, _p90 = build(path)["groups"]["FORD|F150|2019"]
    assert (n, median) == (21, 20_010)  # the row with no value is skipped


def test_fee_schedule_file(tmp_path):
    from pathlib import Path
    example = json.loads((Path(__file__).parent.parent / "data/fee_schedules/example-not-real.json").read_text())
    schedule, bands = parse(example)
    assert schedule.id == "example-not-real" and bands[0].min_price == 0
    with pytest.raises(ValueError):
        parse({**example, "bands": [{"min_price": 10, "flat_fee": 1}]})
