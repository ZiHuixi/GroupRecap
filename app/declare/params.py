"""Parameter schemas and effective per-item values. No algorithm imports."""
from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from types import MappingProxyType
from typing import Any, Mapping

from .parameter_data import PARAMETER_DATA


@dataclass(frozen=True, slots=True)
class ParamSpec:
    key: str
    label: str
    kind: str
    default: Any
    group: str = ""
    field: str = ""
    minimum: float | None = None
    maximum: float | None = None
    step: float | None = None
    scale: float = 1
    unit: str = ""
    level: int = 3
    layer: str = "stats"
    hint: str = ""
    derived: bool = False
    derived_from: str = ""

    def __post_init__(self):
        if isinstance(self.default, list):
            object.__setattr__(self, "default", tuple(self.default))

    def validate(self, value):
        if self.derived:
            raise ValueError(f"{self.key} is derived from {self.derived_from}")
        if self.kind == "bool":
            valid = type(value) is bool
        elif self.kind in ("int", "hour"):
            valid = type(value) is int
        elif self.kind == "float":
            valid = type(value) in (int, float) and isfinite(value)
        elif self.kind in ("str", "text"):
            valid = isinstance(value, str)
        elif self.kind == "strings":
            valid = isinstance(value, (tuple, list)) and all(isinstance(x, str) for x in value)
            if valid:
                value = list(value)
        else:
            valid = False
        if not valid:
            raise ValueError(f"Invalid value for {self.key}: expected {self.kind}")
        if self.kind in ("int", "hour", "float"):
            if self.minimum is not None and value < self.minimum:
                raise ValueError(f"{self.key} must be at least {self.minimum}")
            if self.maximum is not None and value > self.maximum:
                raise ValueError(f"{self.key} must be at most {self.maximum}")
        return value

    def as_dict(self):
        return {"key": self.key, "label": self.label, "kind": self.kind,
                "group": self.group or self.key.partition(".")[0], "field": self.field,
                "level": self.level,
                "unit": self.unit, "scale": self.scale, "step": self.step, "layer": self.layer,
                "default": list(self.default) if isinstance(self.default, tuple) else self.default,
                "min": self.minimum, "max": self.maximum, "hint": self.hint}


PARAMS = MappingProxyType({row["key"]: ParamSpec(**row) for row in PARAMETER_DATA})
if len(PARAMS) != len(PARAMETER_DATA):
    raise ValueError("Duplicate parameter key")


def effective_values(keys, previous: Mapping | None = None, changes: Mapping | None = None):
    keys = tuple(dict.fromkeys(keys))
    previous, changes = previous or {}, changes or {}
    unknown = set(changes) - set(keys)
    if unknown:
        raise ValueError("Parameters not used by this item: " + ", ".join(sorted(unknown)))
    values = {}
    for key in keys:
        spec = PARAMS[key]
        raw = changes.get(key, previous.get(key, spec.default))
        if isinstance(raw, tuple):
            raw = list(raw)
        values[key] = spec.validate(raw)
    if {"night.start_hour", "night.end_hour"} <= values.keys():
        if values["night.start_hour"] == values["night.end_hour"]:
            raise ValueError("Night start and end must differ; use 0–24 for a full day")
    if {"samples.minimum", "samples.maximum"} <= values.keys():
        if values["samples.minimum"] > values["samples.maximum"]:
            raise ValueError("Minimum sample count exceeds maximum")
    return values
