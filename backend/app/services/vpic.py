"""NHTSA vPIC: free US government VIN decoder, no API key.
https://vpic.nhtsa.dot.gov/api/  (DecodeVinValues returns one flat record per VIN)
"""
from __future__ import annotations

import re

import httpx

from .copart import norm, to_float, to_int

URL = "https://vpic.nhtsa.dot.gov/api/vehicles/DecodeVinValues/{vin}"
VIN_RE = re.compile(r"^[A-HJ-NPR-Z0-9]{17}$")  # 17 characters, never I, O or Q


class DecoderUnavailable(Exception):
    pass


def normalize_vin(vin: str) -> str | None:
    vin = vin.strip().upper()
    return vin if VIN_RE.match(vin) else None


def parse(record: dict) -> dict | None:
    """vPIC record -> vehicle fields, or None if vPIC couldn't identify the vehicle."""
    make = norm(record.get("Make"))
    year = to_int(record.get("ModelYear"))
    if not make or not year:
        return None
    return {
        "year": year,
        "make": make,
        "model": norm(record.get("Model")) or None,
        "trim": norm(record.get("Trim")) or None,
        "body_style": norm(record.get("BodyClass")) or None,
        "engine_liters": round(v, 1) if (v := to_float(record.get("DisplacementL"))) else None,
        "engine_cylinders": to_int(record.get("EngineCylinders")),
        "drivetrain": record.get("DriveType") or None,
        "transmission": norm(record.get("TransmissionStyle")) or None,
        "fuel_type": norm(record.get("FuelTypePrimary")) or None,
    }


class VpicDecoder:
    def __init__(self, timeout: float = 10.0):
        self.timeout = timeout

    def decode(self, vin: str) -> dict | None:
        try:
            resp = httpx.get(URL.format(vin=vin), params={"format": "json"}, timeout=self.timeout)
            resp.raise_for_status()
            results = resp.json().get("Results") or [{}]
        except (httpx.HTTPError, ValueError) as e:
            raise DecoderUnavailable(str(e)) from e
        return parse(results[0])


def get_decoder() -> VpicDecoder:
    return VpicDecoder()
