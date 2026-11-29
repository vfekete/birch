"""dict <-> dataclass conversion that tolerates missing and unknown keys."""

from __future__ import annotations

import dataclasses
import uuid
from typing import Any, TypeVar

T = TypeVar("T")


def new_id() -> str:
    return uuid.uuid4().hex


def to_dict(instance: Any) -> dict:
    return dataclasses.asdict(instance)


def from_dict(cls: type[T], data: dict, nested: dict[str, type] | None = None) -> T:
    """Builds cls from data; unknown keys are dropped, missing ones get defaults.

    nested maps a field name to the dataclass type of its list items.
    """
    nested = nested or {}
    known = {field.name for field in dataclasses.fields(cls)}
    values = {}
    for key, value in data.items():
        if key not in known:
            continue
        if key in nested:
            value = [from_dict(nested[key], item) for item in value]
        values[key] = value
    return cls(**values)
