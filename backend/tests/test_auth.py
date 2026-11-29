import time

import jwt

from app.auth import AUDIENCE
from .conftest import SECRET, auth


def test_missing_token(client):
    assert client.get("/me").status_code == 401


def test_garbage_token(client):
    assert client.get("/me", headers={"Authorization": "Bearer nope"}).status_code == 401


def _token(**overrides):
    now = int(time.time())
    claims = {"sub": "6f1c2a8e-0000-4000-8000-000000000001", "email": "x@y.com", "aud": AUDIENCE,
              "role": AUDIENCE, "iat": now, "exp": now + 60, **overrides}
    claims = {k: v for k, v in claims.items() if v is not None}
    return {"Authorization": "Bearer " + jwt.encode(claims, overrides.pop("key", SECRET), algorithm="HS256")}


def test_rejects_bad_tokens(client):
    assert client.get("/me", headers=_token()).status_code == 200
    for bad in (dict(exp=int(time.time()) - 10), dict(aud="other"), dict(role="anon"),
                dict(is_anonymous=True), dict(email=None), dict(sub="not-a-uuid"), dict(sub=None)):
        assert client.get("/me", headers=_token(**bad)).status_code == 401, bad
    wrong_key = jwt.encode({"sub": "6f1c2a8e-0000-4000-8000-000000000001", "email": "x@y.com",
                            "aud": AUDIENCE, "role": AUDIENCE, "exp": int(time.time()) + 60},
                           "another-secret-" + "y" * 32, algorithm="HS256")
    assert client.get("/me", headers={"Authorization": f"Bearer {wrong_key}"}).status_code == 401


def test_me_before_and_after_joining(client):
    h = auth("Alice@Dealer-A.com")
    body = client.get("/me", headers=h).json()
    assert body["user"]["email"] == "alice@dealer-a.com" and body["org"] is None and body["role"] is None
    client.post("/orgs", json={"name": "Dealer A"}, headers=h)
    body = client.get("/me", headers=h).json()
    assert body["org"]["name"] == "Dealer A" and body["role"] == "owner"


def test_org_endpoints_need_a_dealership(client):
    h = auth("nobody@x.com")
    for path in ("/orgs/members", "/watchlist", "/appraisals", "/orgs/settings"):
        assert client.get(path, headers=h).status_code == 403, path
