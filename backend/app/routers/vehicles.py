from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from ..deps import DB, Org
from ..schemas import VehicleOut
from ..services import vehicles
from ..services.vpic import DecoderUnavailable, VpicDecoder, get_decoder, normalize_vin

router = APIRouter(tags=["vehicles"])
Decoder = Annotated[VpicDecoder, Depends(get_decoder)]


def find_vehicle(db: DB, decoder: VpicDecoder, raw_vin: str):
    vin = normalize_vin(raw_vin)
    if vin is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            "A VIN is 17 letters and digits, without I, O or Q.")
    try:
        vehicle = vehicles.lookup(db, decoder, vin)
    except DecoderUnavailable as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY,
                            "The VIN decoder (NHTSA) is not responding. Try again shortly.") from e
    return vin, vehicle


@router.get("/vehicles/{vin}", response_model=VehicleOut)
def get_vehicle(vin: str, db: DB, decoder: Decoder, _ctx: Org):
    """What this VIN is: from our dataset, or decoded by NHTSA vPIC."""
    vin, vehicle = find_vehicle(db, decoder, vin)
    if vehicle is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This VIN could not be decoded.")
    return vehicle
