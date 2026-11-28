"""Make a login token for local development, without Supabase.

    python -m app.scripts.dev_token alice@example.com

Needs SUPABASE_JWT_SECRET in .env (any long random string locally). Paste the output into the
Authorize button on /docs. The same email always gets the same user id.
"""
from __future__ import annotations

import argparse
import sys
import time
import uuid

import jwt

from ..auth import AUDIENCE
from ..config import get_settings


def make_token(email: str, secret: str, issuer: str | None = None, hours: float = 12) -> str:
    now = int(time.time())
    claims = {
        "sub": str(uuid.uuid5(uuid.NAMESPACE_URL, f"auctioneer-dev:{email.lower()}")),
        "email": email.lower(), "aud": AUDIENCE, "role": AUDIENCE,
        "iat": now, "exp": now + int(hours * 3600),
    }
    if issuer:
        claims["iss"] = issuer
    return jwt.encode(claims, secret, algorithm="HS256")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("email")
    args = ap.parse_args(argv)
    s = get_settings()
    if not s.supabase_jwt_secret:
        raise SystemExit("Set SUPABASE_JWT_SECRET in .env first.")
    issuer = f"{s.supabase_url.rstrip('/')}/auth/v1" if s.supabase_url else None
    print(make_token(args.email, s.supabase_jwt_secret, issuer))
    return 0


if __name__ == "__main__":
    sys.exit(main())
