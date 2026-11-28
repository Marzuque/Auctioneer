from __future__ import annotations

from sqlalchemy.orm import Session

from ..models import Vehicle
from .vpic import VpicDecoder


def lookup(db: Session, decoder: VpicDecoder, vin: str) -> Vehicle | None:
    """Our database first, then vPIC (saved, so each VIN is decoded once).
    Raises vpic.DecoderUnavailable if vPIC can't be reached."""
    vehicle = db.get(Vehicle, vin)
    if vehicle is not None:
        return vehicle
    fields = decoder.decode(vin)
    if fields is None:
        return None
    vehicle = db.merge(Vehicle(vin=vin, source="vpic", **fields))
    db.commit()
    return vehicle
