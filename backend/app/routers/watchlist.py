"""The dealership's shared list of cars to keep an eye on."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import select

from ..deps import DB, Org
from ..models import Appraisal, WatchlistItem
from ..schemas import AppraisalSummary, WatchlistCreate, WatchlistOut, WatchlistUpdate
from ..services.vpic import normalize_vin

router = APIRouter(tags=["watchlist"])


def _latest_appraisals(db: DB, org_id: uuid.UUID, vins: list[str]) -> dict[str, Appraisal]:
    latest: dict[str, Appraisal] = {}
    if vins:
        rows = db.scalars(select(Appraisal).where(Appraisal.org_id == org_id, Appraisal.vin.in_(vins))
                          .order_by(Appraisal.created_at.desc()))
        for a in rows:
            latest.setdefault(a.vin, a)
    return latest


def _out(item: WatchlistItem, appraisal: Appraisal | None) -> WatchlistOut:
    return WatchlistOut(
        id=item.id, vin=item.vin, lot_id=item.lot_id, notes=item.notes, sale_date=item.sale_date,
        added_by=item.added_by, created_at=item.created_at, updated_at=item.updated_at,
        latest_appraisal=AppraisalSummary.model_validate(appraisal) if appraisal else None,
    )


def _get(db: DB, ctx: Org, item_id: uuid.UUID) -> WatchlistItem:
    item = db.get(WatchlistItem, item_id)
    if item is None or item.org_id != ctx.org.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such watchlist entry.")
    return item


@router.get("/watchlist", response_model=list[WatchlistOut])
def list_watchlist(db: DB, ctx: Org):
    """Soonest sale date first; entries without a date at the end."""
    items = db.scalars(select(WatchlistItem).where(WatchlistItem.org_id == ctx.org.id)).all()
    items = sorted(items, key=lambda i: (i.sale_date is None, i.sale_date or i.created_at.date(), i.created_at))
    latest = _latest_appraisals(db, ctx.org.id, [i.vin for i in items])
    return [_out(i, latest.get(i.vin)) for i in items]


@router.post("/watchlist", response_model=WatchlistOut, status_code=status.HTTP_201_CREATED,
             responses={200: {"description": "The VIN was already on the list; that entry was updated."}})
def add_to_watchlist(body: WatchlistCreate, db: DB, ctx: Org, response: Response):
    vin = normalize_vin(body.vin)
    if vin is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            "A VIN is 17 letters and digits, without I, O or Q.")
    item = db.scalar(select(WatchlistItem).where(WatchlistItem.org_id == ctx.org.id, WatchlistItem.vin == vin))
    if item is None:
        item = WatchlistItem(org_id=ctx.org.id, vin=vin, added_by=ctx.user.id, notes=body.notes,
                             lot_id=body.lot_id, sale_date=body.sale_date)
        db.add(item)
    else:
        response.status_code = status.HTTP_200_OK
        for field in body.model_fields_set - {"vin"}:
            setattr(item, field, getattr(body, field))
    db.commit()
    db.refresh(item)
    return _out(item, _latest_appraisals(db, ctx.org.id, [vin]).get(vin))


@router.patch("/watchlist/{item_id}", response_model=WatchlistOut)
def update_watchlist_item(item_id: uuid.UUID, body: WatchlistUpdate, db: DB, ctx: Org):
    item = _get(db, ctx, item_id)
    for field in body.model_fields_set:
        value = getattr(body, field)
        setattr(item, field, "" if field == "notes" and value is None else value)
    db.commit()
    db.refresh(item)
    return _out(item, _latest_appraisals(db, ctx.org.id, [item.vin]).get(item.vin))


@router.delete("/watchlist/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_from_watchlist(item_id: uuid.UUID, db: DB, ctx: Org):
    db.delete(_get(db, ctx, item_id))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
