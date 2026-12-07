"""Accounts and dealerships: who you are, your dealership, its members, invites and settings."""
from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import func, select

from ..config import get_settings
from ..deps import DB, CurrentUser, Org, OwnerOrg
from ..models import ROLE_OWNER, FeeSchedule, Invite, Membership, Organization, User
from ..schemas import (
    FeeScheduleOut, InviteCreate, InviteCreated, InviteOut, MemberOut, MemberUpdate, MeOut, OrgCreate,
    OrgOut, OrgSettings, OrgUpdate, UserOut,
)

router = APIRouter(tags=["accounts"])


def _hash(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def _utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)  # SQLite drops the zone


@router.get("/me", response_model=MeOut)
def me(db: DB, user: CurrentUser):
    row = db.execute(
        select(Membership.role, Organization)
        .join(Organization, Organization.id == Membership.org_id)
        .where(Membership.user_id == user.id)
    ).first()
    role, org = row if row else (None, None)
    return MeOut(user=UserOut.model_validate(user), org=org and OrgOut.model_validate(org), role=role)


@router.post("/orgs", response_model=OrgOut, status_code=status.HTTP_201_CREATED)
def create_org(body: OrgCreate, db: DB, user: CurrentUser):
    """Create a dealership. The caller becomes its owner."""
    if db.scalar(select(Membership).where(Membership.user_id == user.id)):
        raise HTTPException(status.HTTP_409_CONFLICT, "You are already in a dealership.")
    org = Organization(name=body.name.strip(), settings=OrgSettings().model_dump())
    db.add(org)
    db.flush()
    db.add(Membership(user_id=user.id, org_id=org.id, role=ROLE_OWNER))
    db.commit()
    return org


@router.patch("/orgs", response_model=OrgOut)
def rename_org(body: OrgUpdate, db: DB, ctx: OwnerOrg):
    ctx.org.name = body.name.strip()
    db.commit()
    return ctx.org


@router.get("/orgs/members", response_model=list[MemberOut])
def list_members(db: DB, ctx: Org):
    rows = db.execute(
        select(Membership, User.email).join(User, User.id == Membership.user_id)
        .where(Membership.org_id == ctx.org.id).order_by(Membership.created_at)
    ).all()
    return [MemberOut(user_id=m.user_id, email=email, role=m.role, joined_at=m.created_at) for m, email in rows]


def _get_member(db: DB, ctx: Org, user_id: uuid.UUID) -> Membership:
    m = db.get(Membership, (user_id, ctx.org.id))
    if m is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such member in your dealership.")
    return m


def _owner_count(db: DB, org_id: uuid.UUID) -> int:
    return db.scalar(select(func.count()).select_from(Membership)
                     .where(Membership.org_id == org_id, Membership.role == ROLE_OWNER))


@router.patch("/orgs/members/{user_id}", response_model=MemberOut)
def change_role(user_id: uuid.UUID, body: MemberUpdate, db: DB, ctx: OwnerOrg):
    m = _get_member(db, ctx, user_id)
    if m.role == ROLE_OWNER and body.role != ROLE_OWNER and _owner_count(db, ctx.org.id) == 1:
        raise HTTPException(status.HTTP_409_CONFLICT, "A dealership needs at least one owner.")
    m.role = body.role
    db.commit()
    return MemberOut(user_id=m.user_id, email=db.get(User, m.user_id).email, role=m.role, joined_at=m.created_at)


@router.delete("/orgs/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_member(user_id: uuid.UUID, db: DB, ctx: Org):
    """Owners can remove anyone; members can only remove themselves (leave)."""
    if not ctx.is_owner and user_id != ctx.user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only owners can remove other members.")
    m = _get_member(db, ctx, user_id)
    if m.role == ROLE_OWNER and _owner_count(db, ctx.org.id) == 1:
        raise HTTPException(status.HTTP_409_CONFLICT, "A dealership needs at least one owner. "
                            "Make someone else an owner first.")
    db.delete(m)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- invites -----------------------------------------------------------------------------------

@router.post("/orgs/invites", response_model=InviteCreated, status_code=status.HTTP_201_CREATED)
def create_invite(body: InviteCreate, db: DB, ctx: OwnerOrg):
    """Returns a link for the owner to send. No email is sent in v1."""
    email = body.email.lower()
    already = db.scalar(select(Membership).join(User, User.id == Membership.user_id)
                        .where(Membership.org_id == ctx.org.id, User.email == email))
    if already:
        raise HTTPException(status.HTTP_409_CONFLICT, "That person is already in your dealership.")
    # One open invite per email: a new one replaces the old link.
    for old in db.scalars(select(Invite).where(Invite.org_id == ctx.org.id, Invite.email == email,
                                               Invite.accepted_at.is_(None))):
        db.delete(old)

    settings = get_settings()
    code = secrets.token_urlsafe(24)
    invite = Invite(org_id=ctx.org.id, email=email, role=body.role, code_hash=_hash(code),
                    created_by=ctx.user.id,
                    expires_at=datetime.now(timezone.utc) + timedelta(days=settings.invite_ttl_days))
    db.add(invite)
    db.commit()
    return InviteCreated(**InviteOut.model_validate(invite).model_dump(), code=code,
                         url=f"{settings.frontend_url.rstrip('/')}/invite/{code}")


@router.get("/orgs/invites", response_model=list[InviteOut])
def list_invites(db: DB, ctx: OwnerOrg):
    """Open invites (not yet accepted, not expired)."""
    now = datetime.now(timezone.utc)
    rows = db.scalars(select(Invite).where(Invite.org_id == ctx.org.id, Invite.accepted_at.is_(None))
                      .order_by(Invite.created_at.desc()))
    return [i for i in rows if _utc(i.expires_at) > now]


@router.delete("/orgs/invites/{invite_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_invite(invite_id: uuid.UUID, db: DB, ctx: OwnerOrg):
    invite = db.get(Invite, invite_id)
    if invite is None or invite.org_id != ctx.org.id or invite.accepted_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such open invite.")
    db.delete(invite)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/invites/{code}/accept", response_model=MeOut)
def accept_invite(code: str, db: DB, user: CurrentUser):
    invite = db.scalar(select(Invite).where(Invite.code_hash == _hash(code)))
    if invite is None or invite.accepted_at is not None or _utc(invite.expires_at) <= datetime.now(timezone.utc):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This invite link is invalid, used or expired.")
    if invite.email != user.email:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "This invite is for a different email address. Sign in with that address.")
    if db.scalar(select(Membership).where(Membership.user_id == user.id)):
        raise HTTPException(status.HTTP_409_CONFLICT, "You are already in a dealership.")
    db.add(Membership(user_id=user.id, org_id=invite.org_id, role=invite.role))
    invite.accepted_at = datetime.now(timezone.utc)
    invite.accepted_by = user.id
    db.commit()
    org = db.get(Organization, invite.org_id)
    return MeOut(user=UserOut.model_validate(user), org=OrgOut.model_validate(org), role=invite.role)


# --- settings ----------------------------------------------------------------------------------

@router.get("/orgs/settings", response_model=OrgSettings)
def get_org_settings(ctx: Org):
    return OrgSettings.model_validate(ctx.org.settings or {})


@router.put("/orgs/settings", response_model=OrgSettings)
def put_org_settings(body: OrgSettings, db: DB, ctx: OwnerOrg):
    if body.fee_schedule_id and db.get(FeeSchedule, body.fee_schedule_id) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown fee_schedule_id.")
    ctx.org.settings = body.model_dump()
    db.commit()
    return body


@router.get("/fee-schedules", response_model=list[FeeScheduleOut])
def list_fee_schedules(db: DB, _ctx: Org):
    return db.scalars(select(FeeSchedule).order_by(FeeSchedule.name)).all()
