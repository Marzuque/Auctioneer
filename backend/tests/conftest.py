"""Tests run on in-memory SQLite by default. Set TEST_DATABASE_URL to run them on Postgres
(the database is wiped for every test)."""
from __future__ import annotations

import os

os.environ.update(SUPABASE_JWT_SECRET="test-secret-" + "x" * 32, SUPABASE_URL="",
                  MODEL_PATH="does-not-exist.json", FRONTEND_URL="https://app.example")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth import TokenVerifier, get_verifier
from app.config import get_settings
from app.db import get_db
from app.deps import get_valuator
from app.main import create_app
from app.models import Base
from app.scripts.dev_token import make_token
from app.services.vpic import get_decoder
from app.valuation import Valuation, VehicleFeatures

get_settings.cache_clear()
SECRET = os.environ["SUPABASE_JWT_SECRET"]


class FakeDecoder:
    def __init__(self):
        self.known: dict[str, dict] = {}
        self.calls: list[str] = []
        self.down = False

    def decode(self, vin):
        from app.services.vpic import DecoderUnavailable
        self.calls.append(vin)
        if self.down:
            raise DecoderUnavailable("down")
        return self.known.get(vin)


class FakeValuator:
    version = "fake-1"

    def __init__(self):
        self.seen: list[VehicleFeatures] = []

    def predict(self, f):
        self.seen.append(f)
        return Valuation(estimate=10_000, low=8_000, high=12_000, model_version=self.version,
                         warnings=["fake model"])


@pytest.fixture
def engine():
    url = os.environ.get("TEST_DATABASE_URL")
    if url:
        eng = create_engine(url.replace("postgresql://", "postgresql+psycopg://", 1))
        Base.metadata.drop_all(eng)
    else:
        eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(eng)
    yield eng
    Base.metadata.drop_all(eng)
    eng.dispose()


@pytest.fixture
def db_session(engine):
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    with Session() as s:
        yield s


@pytest.fixture
def decoder():
    return FakeDecoder()


@pytest.fixture
def valuator():
    return FakeValuator()


@pytest.fixture
def client(engine, decoder, valuator):
    Session = sessionmaker(bind=engine, expire_on_commit=False)

    def _db():
        with Session() as s:
            yield s

    app = create_app()
    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_verifier] = lambda: TokenVerifier(get_settings())
    app.dependency_overrides[get_decoder] = lambda: decoder
    app.dependency_overrides[get_valuator] = lambda: valuator
    with TestClient(app) as c:
        yield c


def auth(email: str) -> dict:
    return {"Authorization": f"Bearer {make_token(email, SECRET)}"}


@pytest.fixture
def owner(client):
    """alice@dealer-a.com, owner of Dealer A."""
    h = auth("alice@dealer-a.com")
    assert client.post("/orgs", json={"name": "Dealer A"}, headers=h).status_code == 201
    return h


@pytest.fixture
def rival(client):
    """Someone at a different dealership, for checking data isolation."""
    h = auth("rob@dealer-b.com")
    assert client.post("/orgs", json={"name": "Dealer B"}, headers=h).status_code == 201
    return h
