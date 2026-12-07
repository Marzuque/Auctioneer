"""Request dependencies: who is calling, and which dealership they act for."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from .auth import InvalidToken, TokenVerifier, get_verifier
from .db import get_db
from .models import ROLE_OWNER, Membership, Organization, User
from .valuation import Valuator

_bearer = HTTPBearer(auto_error=False)

DB = Annotated[Session, Depends(get_db)]


def get_current_user(
    db: DB,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    verifier: Annotated[TokenVerifier, Depends(get_verifier)],
) -> User:
    if creds is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing bearer token",
                            headers={"WWW-Authenticate": "Bearer"})
    try:
        claims = verifier.verify(creds.credentials)
    except InvalidToken as e:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, f"Invalid token: {e}",
                            headers={"WWW-Authenticate": "Bearer"}) from e

    user = db.get(User, claims.user_id)
    if user is None:
        user = User(id=claims.user_id, email=claims.email)
        db.add(user)
        db.commit()
    elif user.email != claims.email:
        user.email = claims.email
        db.commit()
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


@dataclass
class OrgContext:
    user: User
    org: Organization
    role: str

    @property
    def is_owner(self) -> bool:
        return self.role == ROLE_OWNER


def get_org_context(db: DB, user: CurrentUser) -> OrgContext:
    row = db.execute(
        select(Membership, Organization)
        .join(Organization, Organization.id == Membership.org_id)
        .where(Membership.user_id == user.id)
    ).first()
    if row is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You are not in a dealership yet. "
                            "Create one or accept an invite.")
    membership, org = row
    return OrgContext(user=user, org=org, role=membership.role)


Org = Annotated[OrgContext, Depends(get_org_context)]


def require_owner(ctx: Org) -> OrgContext:
    if not ctx.is_owner:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the dealership's owners can do this.")
    return ctx


OwnerOrg = Annotated[OrgContext, Depends(require_owner)]


def get_valuator(request: Request) -> Valuator:
    valuator = getattr(request.app.state, "valuator", None)
    if valuator is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "No valuation model is loaded. Set MODEL_PATH and restart.")
    return valuator
