from .conftest import auth

VIN = "1HGCM82633A004352"


def test_watchlist_crud(client, owner):
    r = client.post("/watchlist", headers=owner, json={"vin": VIN.lower(), "notes": "check photos",
                                                       "sale_date": "2026-12-01"})
    assert r.status_code == 201 and r.json()["vin"] == VIN and r.json()["latest_appraisal"] is None
    item = r.json()

    # Same VIN again updates the entry instead of duplicating it.
    r = client.post("/watchlist", headers=owner, json={"vin": VIN, "lot_id": "12345678"})
    assert r.status_code == 200 and r.json()["id"] == item["id"]
    assert r.json()["notes"] == "check photos" and r.json()["lot_id"] == "12345678"

    r = client.patch(f"/watchlist/{item['id']}", headers=owner, json={"notes": "bid max 8k", "sale_date": None})
    assert r.json()["notes"] == "bid max 8k" and r.json()["sale_date"] is None and r.json()["lot_id"] == "12345678"

    assert client.delete(f"/watchlist/{item['id']}", headers=owner).status_code == 204
    assert client.get("/watchlist", headers=owner).json() == []


def test_watchlist_shows_latest_appraisal(client, owner):
    client.post("/watchlist", headers=owner, json={"vin": VIN})
    body = {"vin": VIN, "year": 2003, "make": "HONDA", "model": "ACCORD"}
    client.post("/appraisals", headers=owner, json=body)
    second = client.post("/appraisals", headers=owner, json=body).json()
    [entry] = client.get("/watchlist", headers=owner).json()
    assert entry["latest_appraisal"]["id"] == second["id"]
    assert entry["latest_appraisal"]["max_bid"] == second["max_bid"]


def test_watchlist_order(client, owner):
    for vin, day in (("1HGCM82633A000001", None), ("1HGCM82633A000002", "2026-12-05"),
                     ("1HGCM82633A000003", "2026-12-01")):
        client.post("/watchlist", headers=owner, json={"vin": vin, "sale_date": day})
    vins = [i["vin"][-1] for i in client.get("/watchlist", headers=owner).json()]
    assert vins == ["3", "2", "1"]


def test_watchlist_shared_within_dealership_only(client, owner, rival):
    inv = client.post("/orgs/invites", headers=owner, json={"email": "bob@dealer-a.com"}).json()
    bob = auth("bob@dealer-a.com")
    client.post(f"/invites/{inv['code']}/accept", headers=bob)
    item = client.post("/watchlist", headers=owner, json={"vin": VIN}).json()

    assert [i["id"] for i in client.get("/watchlist", headers=bob).json()] == [item["id"]]
    assert client.get("/watchlist", headers=rival).json() == []
    assert client.patch(f"/watchlist/{item['id']}", headers=rival, json={"notes": "x"}).status_code == 404
    assert client.delete(f"/watchlist/{item['id']}", headers=rival).status_code == 404
    # The rival's own entry for the same VIN is separate.
    assert client.post("/watchlist", headers=rival, json={"vin": VIN}).status_code == 201


def test_watchlist_rejects_bad_vin(client, owner):
    assert client.post("/watchlist", headers=owner, json={"vin": "Q" * 17}).status_code == 422
