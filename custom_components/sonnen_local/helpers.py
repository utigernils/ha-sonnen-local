"""Small value helpers shared by the platforms."""

from __future__ import annotations

import math
from typing import Any


def to_float(value: Any) -> float | None:
    """Convert API values ("12", 12, "nan", None) to float or None."""
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(result) or math.isinf(result) else result


def to_int(value: Any) -> int | None:
    """Convert to int or None."""
    result = to_float(value)
    return None if result is None else int(round(result))


def to_bool(value: Any) -> bool | None:
    """Convert API booleans (true, 1, "1", "true") to bool or None."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in ("1", "true", "on", "yes"):
            return True
        if lowered in ("0", "false", "off", "no"):
            return False
    return None


def slug(text: str) -> str:
    """Make a key from free text like 'DC Shutdown Reason'."""
    out = "".join(ch.lower() if ch.isalnum() else "_" for ch in str(text))
    while "__" in out:
        out = out.replace("__", "_")
    return out.strip("_")
