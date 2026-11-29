from .conftest import auth

BOB = "bob@dealer-a.com"


def _invite(client, owner, email=BOB, role="member"):
    r = client.post("/orgs/invites", json={"email": email, "role": role}, headers=owner)
    assert r.status_code == 201, r.text
    return r.json()


def test_cannot_create_second_dealership(client, owner):
    assert client.post("/orgs", json={"name": "Again"}, headers=owner).status_code == 409


def test_invite_flow(client, owner):
    inv = _invite(client, owner)
    assert inv["url"] == f"https://app.example/invite/{inv['code']}"
    assert [i["email"] for i in client.get("/orgs/invites", headers=owner).json()] == [BOB]

    # Wrong person can't use it.
    assert client.post(f"/invites/{inv['code']}/accept", headers=auth("eve@x.com")).status_code == 403
    r = client.post(f"/invites/{inv['code']}/accept", headers=auth(BOB))
    assert r.status_code == 200 and r.json()["role"] == "member" and r.json()["org"]["name"] == "Dealer A"
    # Used up.
    assert client.post(f"/invites/{inv['code']}/accept", headers=auth(BOB)).status_code == 404
    assert client.get("/orgs/invites", headers=owner).json() == []

    members = client.get("/orgs/members", headers=auth(BOB)).json()
    assert sorted((m["email"], m["role"]) for m in members) == [("alice@dealer-a.com", "owner"), (BOB, "member")]
    # Already a member.
    assert client.post("/orgs/invites", json={"email": BOB}, headers=owner).status_code == 409


def test_new_invite_replaces_old_and_revoke(client, owner):
    old = _invite(client, owner)
    new = _invite(client, owner)
    assert client.post(f"/invites/{old['code']}/accept", headers=auth(BOB)).status_code == 404
    assert client.delete(f"/orgs/invites/{new['id']}", headers=owner).status_code == 204
    assert client.post(f"/invites/{new['code']}/accept", headers=auth(BOB)).status_code == 404


def test_expired_invite(client, owner, db_session):
    from datetime import datetime, timedelta, timezone
    from app.models import Invite
    inv = _invite(client, owner)
    row = db_session.get(Invite, __import__("uuid").UUID(inv["id"]))
    row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db_session.commit()
    assert client.post(f"/invites/{inv['code']}/accept", headers=auth(BOB)).status_code == 404


def test_cannot_join_while_in_another_dealership(client, owner, rival):
    inv = _invite(client, owner, email="rob@dealer-b.com")
    assert client.post(f"/invites/{inv['code']}/accept", headers=rival).status_code == 409


def test_members_cannot_manage(client, owner):
    client.post(f"/invites/{_invite(client, owner)['code']}/accept", headers=auth(BOB))
    bob = auth(BOB)
    assert client.post("/orgs/invites", json={"email": "z@z.com"}, headers=bob).status_code == 403
    assert client.put("/orgs/settings", json={}, headers=bob).status_code == 403
    assert client.patch("/orgs", json={"name": "Mine now"}, headers=bob).status_code == 403
    alice_id = client.get("/me", headers=owner).json()["user"]["id"]
    assert client.delete(f"/orgs/members/{alice_id}", headers=bob).status_code == 403


def test_roles_and_removal(client, owner):
    client.post(f"/invites/{_invite(client, owner)['code']}/accept", headers=auth(BOB))
    alice_id = client.get("/me", headers=owner).json()["user"]["id"]
    bob_id = client.get("/me", headers=auth(BOB)).json()["user"]["id"]

    # The last owner can't step down or leave.
    assert client.patch(f"/orgs/members/{alice_id}", json={"role": "member"}, headers=owner).status_code == 409
    assert client.delete(f"/orgs/members/{alice_id}", headers=owner).status_code == 409
    # Promote Bob, then Alice can leave.
    assert client.patch(f"/orgs/members/{bob_id}", json={"role": "owner"}, headers=owner).json()["role"] == "owner"
    assert client.delete(f"/orgs/members/{alice_id}", headers=owner).status_code == 204
    assert client.get("/me", headers=owner).json()["org"] is None


def test_member_can_leave(client, owner):
    client.post(f"/invites/{_invite(client, owner)['code']}/accept", headers=auth(BOB))
    bob_id = client.get("/me", headers=auth(BOB)).json()["user"]["id"]
    assert client.delete(f"/orgs/members/{bob_id}", headers=auth(BOB)).status_code == 204


def test_cannot_touch_other_dealerships_members(client, owner, rival):
    rob_id = client.get("/me", headers=rival).json()["user"]["id"]
    assert client.delete(f"/orgs/members/{rob_id}", headers=owner).status_code == 404
    assert client.patch(f"/orgs/members/{rob_id}", json={"role": "member"}, headers=owner).status_code == 404


def test_settings(client, owner, db_session):
    assert client.get("/orgs/settings", headers=owner).json()["recon_cost"] == 0
    new = {"recon_cost": 600, "transport_cost": 250, "profit_min_amount": 1000, "profit_percent": 10,
           "fee_schedule_id": None}
    assert client.put("/orgs/settings", json=new, headers=owner).json() == new
    assert client.get("/orgs/settings", headers=owner).json() == new
    assert client.put("/orgs/settings", json={**new, "fee_schedule_id": "nope"}, headers=owner).status_code == 422
    assert client.put("/orgs/settings", json={**new, "recon_cost": -1}, headers=owner).status_code == 422
