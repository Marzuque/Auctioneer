"""Helpers for reading the Copart dataset (copart_modeling_ready.csv / copart_with_spv.csv)."""
from __future__ import annotations


def norm(text: str | None) -> str:
    """Upper-case, single-spaced. Used for every make/model key so lookups match."""
    return " ".join((text or "").upper().split())


def model_name(row: dict) -> str:
    """Copart's model_group, except ~4% of rows say "ALL Models" there; use model_detail for those."""
    group = norm(row.get("model_group"))
    if not group or group == "ALL MODELS":
        return norm(row.get("model_detail"))
    return group


def to_int(text: str | None) -> int | None:
    try:
        return int(float(text)) if text not in (None, "") else None
    except ValueError:
        return None


def to_float(text: str | None) -> float | None:
    try:
        return float(text) if text not in (None, "") else None
    except ValueError:
        return None
