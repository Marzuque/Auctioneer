from decimal import Decimal

from app.models import Vehicle
from app.scripts.load_fee_schedule import parse, save

VIN = "JTHBK1EGXB2421163"
VPIC_VIN = "1HGCM82633A004352"


def _seed_vehicle(db):
    db.add(Vehicle(vin=VIN, year=2011, make="LEXUS", model="ES350", trim="350", source="copart"))
    db.commit()


def test_vehicle_from_dataset(client, owner, db_session, decoder):
    _seed_vehicle(db_session)
    r = client.get(f"/vehicles/{VIN.lower()}", headers=owner)
    assert r.status_code == 200 and r.json()["model"] == "ES350" and r.json()["source"] == "copart"
    assert decoder.calls == []


def test_vehicle_from_vpic_is_cached(client, owner, decoder):
    decoder.known[VPIC_VIN] = {"year": 2003, "make": "HONDA", "model": "ACCORD", "trim": "EX"}
    for _ in range(2):
        r = client.get(f"/vehicles/{VPIC_VIN}", headers=owner)
        assert r.status_code == 200 and r.json()["source"] == "vpic" and r.json()["make"] == "HONDA"
    assert decoder.calls == [VPIC_VIN]


def test_vehicle_errors(client, owner, decoder):
    assert client.get("/vehicles/SHORT", headers=owner).status_code == 422
    assert client.get("/vehicles/1HGCM82633A00435O", headers=owner).status_code == 422  # letter O
    assert client.get(f"/vehicles/{VPIC_VIN}", headers=owner).status_code == 404
    decoder.down = True
    assert client.get("/vehicles/2HGCM82633A004352", headers=owner).status_code == 502


def test_appraisal_fills_vehicle_and_saves(client, owner, db_session, valuator):
    _seed_vehicle(db_session)
    client.put("/orgs/settings", headers=owner, json={"recon_cost": 500, "transport_cost": 200,
                                                      "profit_min_amount": 1000, "profit_percent": 0})
    r = client.post("/appraisals", headers=owner, json={
        "vin": VIN, "mileage": 167218, "odometer_status": "not_actual", "damage": "SIDE", "title_type": "CT",
        "costs": {"repair_cost": 1500, "transport_cost": 0}})
    assert r.status_code == 201, r.text
    a = r.json()
    assert valuator.seen[0].model == "ES350" and valuator.seen[0].year == 2011
    assert (a["estimate"], a["range_low"], a["range_high"], a["model_version"]) == (10_000, 8_000, 12_000, "fake-1")
    # Transport overridden to 0, recon and profit from settings, no fee schedule.
    assert a["max_bid"] == 10_000 - 1500 - 500 - 0 - 1000
    assert a["inputs"]["costs"] == {"repair": 1500, "recon": 500, "transport": 0,
                                    "profit_min_amount": 1000, "profit_percent": 0}
    assert any("not actual" in w for w in a["warnings"]) and "fake model" in a["warnings"]
    assert any("fee schedule" in w for w in a["max_bid_breakdown"]["warnings"])

    assert client.get(f"/appraisals/{a['id']}", headers=owner).json()["id"] == a["id"]
    assert [x["id"] for x in client.get("/appraisals", headers=owner).json()] == [a["id"]]
    assert client.get("/appraisals", params={"vin": "1HGCM82633A004352"}, headers=owner).json() == []


def test_appraisal_with_fee_schedule(client, owner, db_session):
    schedule, bands = parse({"id": "test", "name": "Test", "fixed_fees": 0,
                             "bands": [{"min_price": 0, "flat_fee": 100}, {"min_price": 5000, "percent_fee": 5}]})
    save(db_session, schedule, bands)
    assert [s["id"] for s in client.get("/fee-schedules", headers=owner).json()] == ["test"]
    client.put("/orgs/settings", headers=owner, json={"fee_schedule_id": "test"})
    r = client.post("/max-bid", headers=owner, json={"estimate": 10_000, "costs": {"repair_cost": 2000}})
    body = r.json()
    assert body["fee_schedule_id"] == "test" and body["warnings"] == []
    bid = body["max_bid"]
    assert bid + body["fees_at_max_bid"] <= 8000 and body["fees_at_max_bid"] == round(Decimal(bid) * 5 / 100 + Decimal("0.49"))


def test_appraisal_needs_identifiable_vehicle(client, owner):
    r = client.post("/appraisals", headers=owner, json={"vin": VPIC_VIN})
    assert r.status_code == 422
    r = client.post("/appraisals", headers=owner,
                    json={"vin": VPIC_VIN, "year": 2003, "make": "Honda", "model": "Accord"})
    assert r.status_code == 201
    assert any("No mileage" in w for w in r.json()["warnings"])
    assert client.post("/appraisals", headers=owner, json={"vin": "I" * 17, "year": 2003, "make": "x",
                                                           "model": "y"}).status_code == 422


def test_no_model_loaded(client, owner):
    from app.deps import get_valuator
    del client.app.dependency_overrides[get_valuator]
    r = client.post("/appraisals", headers=owner, json={"vin": VPIC_VIN, "year": 2003, "make": "H", "model": "A"})
    assert r.status_code == 503
    assert client.get("/health").json() == {"status": "ok", "model_version": None}


def test_appraisals_are_private_to_the_dealership(client, owner, rival):
    a = client.post("/appraisals", headers=owner,
                    json={"vin": VPIC_VIN, "year": 2003, "make": "H", "model": "A"}).json()
    assert client.get(f"/appraisals/{a['id']}", headers=rival).status_code == 404
    assert client.get("/appraisals", headers=rival).json() == []
