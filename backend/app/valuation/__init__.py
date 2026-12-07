"""The valuation model behind POST /appraisals.

Anything with a `version` and a `predict(VehicleFeatures) -> Valuation` method works. load() picks
the implementation from the model file, so a trained model can replace the baseline without
touching the API: add a branch to load() for its file type.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class VehicleFeatures:
    """The inputs a model gets. Names follow the Copart dataset columns it is trained on."""
    year: int
    make: str
    model: str
    trim: str | None = None
    mileage: int | None = None
    odometer_status: str = "actual"   # actual | not_actual | exceeds_mechanical_limits | other_or_unknown
    damage: str | None = None         # e.g. "FRONT END | SIDE"
    title_type: str | None = None     # e.g. "SV", "CT"
    runs_drives: str | None = None
    has_keys: bool | None = None


@dataclass
class Valuation:
    estimate: int
    low: int
    high: int
    model_version: str
    warnings: list[str] = field(default_factory=list)


class Valuator(Protocol):
    version: str

    def predict(self, features: VehicleFeatures) -> Valuation: ...


def load(path: Path) -> Valuator:
    if path.suffix == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("kind") == "baseline":
            from .baseline import BaselineValuator
            return BaselineValuator(data)
    raise ValueError(f"Don't know how to load a model from {path}")
