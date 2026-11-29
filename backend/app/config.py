"""Settings, read from environment variables (or a .env file next to this backend)."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # postgresql://... as Supabase shows it is fine; it is converted for the psycopg driver.
    database_url: str = "postgresql+psycopg://auctioneer:auctioneer@localhost:5432/auctioneer"

    # Supabase project URL, e.g. https://abcd1234.supabase.co. Used to check the token issuer
    # and to fetch the project's public signing keys (JWKS).
    supabase_url: str = ""
    # Only for projects still on the legacy shared secret (HS256), and for local development.
    # Leave empty to verify tokens with the project's signing keys instead.
    supabase_jwt_secret: str = ""

    # The valuation model file loaded at startup. Missing file = appraisals return 503.
    model_path: Path = Path("models/baseline.json")

    # Where the web app lives: invite links point here, and CORS allows it.
    frontend_url: str = "http://localhost:3000"
    cors_origins: list[str] = ["http://localhost:3000", "http://localhost:5173"]

    invite_ttl_days: int = 7

    @property
    def sqlalchemy_url(self) -> str:
        url = self.database_url
        for prefix in ("postgresql://", "postgres://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url[len(prefix):]
        return url


@lru_cache
def get_settings() -> Settings:
    return Settings()
