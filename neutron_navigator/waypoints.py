"""Validation shared by Spansh, stored navigation and clipboard providers."""
import math


def valid_name(value: object) -> bool:
    return (isinstance(value, str) and 0 < len(value) <= 128
            and bool(value.strip()) and value.isprintable())


def normalize_jumps(jumps: object) -> bool:
    if not isinstance(jumps, list) or not jumps:
        return False
    for jump in jumps:
        if not isinstance(jump, dict) or not valid_name(jump.get("name")):
            return False
        jump["name"] = jump["name"].strip()
        if "distance" in jump:
            value = jump["distance"]
            try:
                distance = float(value) if not isinstance(value, bool) else -1
            except (ValueError, TypeError, OverflowError):
                distance = -1
            if math.isfinite(distance) and distance >= 0:
                jump["distance"] = distance
            else:
                jump.pop("distance")
    return True
