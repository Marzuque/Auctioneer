"""Checks Supabase access tokens. The frontend logs users in with Supabase and sends the
session's access token as `Authorization: Bearer <token>`; this module confirms it is genuine.

Two modes, picked by settings:
- SUPABASE_JWT_SECRET set: HS256 with that shared secret (legacy Supabase projects, local dev, tests).
- Otherwise: the project's public signing keys from <SUPABASE_URL>/auth/v1/.well-known/jwks.json.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from functools import lru_cache

import jwt
from jwt import PyJWKClient

from .config import Settings, get_settings

AUDIENCE = "authenticated"


class InvalidToken(Exception):
    pass


@dataclass(frozen=True)
class TokenClaims:
    user_id: uuid.UUID
    email: str


class TokenVerifier:
    def __init__(self, settings: Settings):
        self.secret = settings.supabase_jwt_secret
        base = settings.supabase_url.rstrip("/")
        self.issuer = f"{base}/auth/v1" if base else None
        self._jwks = None
        if not self.secret:
            if not base:
                raise RuntimeError("Set SUPABASE_URL (or SUPABASE_JWT_SECRET for local development).")
            self._jwks = PyJWKClient(f"{self.issuer}/.well-known/jwks.json", cache_keys=True)

    def verify(self, token: str) -> TokenClaims:
        try:
            if self.secret:
                key, algorithms = self.secret, ["HS256"]
            else:
                key, algorithms = self._jwks.get_signing_key_from_jwt(token).key, ["RS256", "ES256"]
            payload = jwt.decode(
                token, key, algorithms=algorithms, audience=AUDIENCE, issuer=self.issuer,
                options={"require": ["exp", "sub", "aud"]},
            )
        except jwt.PyJWKClientError as e:
            raise InvalidToken(f"could not get signing key: {e}") from e
        except jwt.InvalidTokenError as e:
            raise InvalidToken(str(e)) from e

        # Anonymous Supabase sessions also carry tokens; only real signed-in users get through.
        if payload.get("role") != AUDIENCE or payload.get("is_anonymous"):
            raise InvalidToken("not a signed-in user")
        email = (payload.get("email") or "").strip().lower()
        if not email:
            raise InvalidToken("token has no email")
        try:
            user_id = uuid.UUID(payload["sub"])
        except ValueError as e:
            raise InvalidToken("sub is not a user id") from e
        return TokenClaims(user_id=user_id, email=email)


@lru_cache
def get_verifier() -> TokenVerifier:
    return TokenVerifier(get_settings())
