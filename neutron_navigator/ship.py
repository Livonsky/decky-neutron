from __future__ import annotations

import re
import json
import os
from typing import Any

# Intrinsic FSD statistics are sourced from the EDCD Coriolis module catalogue.
# Unsupported symbols intentionally fail closed; never infer stats from the name.
try:
    with open(os.path.join(os.path.dirname(__file__), "fsd_specs.json"), encoding="utf-8") as catalog_file:
        FSD_SPECS: dict[str, dict[str, float]] = json.load(catalog_file)["fsd"]
except (OSError, ValueError, KeyError, TypeError):
    FSD_SPECS = {}
try:
    with open(os.path.join(os.path.dirname(__file__), "fsd_specs.json"), encoding="utf-8") as catalog_file:
        GUARDIAN_BOOSTERS: dict[str, float] = json.load(catalog_file)["guardian_boosters"]
except (OSError, ValueError, KeyError, TypeError):
    GUARDIAN_BOOSTERS = {}
SPECIAL_DRIVES: dict[str, dict[str, float]] = {
    # Confirmed by the user's working Spansh integration for this exact module.
    "int_hyperdrive_overcharge_size8_class5_overchargebooster_mkii": {"neutron_multiplier": 6.0},
}


class ShipDataError(ValueError):
    pass


def _modifier(module: dict, label: str) -> float | None:
    for item in module.get("Engineering", {}).get("Modifiers", []):
        if item.get("Label") == label:
            try:
                return float(item["Value"])
            except (KeyError, TypeError, ValueError):
                return None
    return None


def parse_ship(loadout: dict, cargo_tonnes: float = 0.0) -> dict[str, Any]:
    if loadout.get("event") != "Loadout":
        raise ShipDataError("A fresh Loadout journal event is required.")
    modules = loadout.get("Modules")
    if not isinstance(modules, list):
        raise ShipDataError("Loadout has no module list.")
    drive = next((m for m in modules if m.get("Slot") == "FrameShiftDrive"), None)
    if not drive:
        raise ShipDataError("No Frame Shift Drive was found in the latest Loadout.")
    symbol = str(drive.get("Item", "")).lower()
    spec = FSD_SPECS.get(symbol)
    if not spec:
        raise ShipDataError(f"Unsupported FSD module '{symbol}'. Its verified fuel constants are not available yet.")
    optimal_mass = _modifier(drive, "FSDOptimalMass") or spec.get("optimal_mass")
    max_fuel = _modifier(drive, "MaxFuelPerJump") or spec.get("max_fuel")
    if not optimal_mass or not max_fuel:
        raise ShipDataError("The FSD optimal mass or maximum fuel per jump is missing.")
    fuel_capacity = loadout.get("FuelCapacity", {})
    main_fuel = float(fuel_capacity.get("Main", 0)) if isinstance(fuel_capacity, dict) else float(fuel_capacity or 0)
    reserve = float(fuel_capacity.get("Reserve", 0)) if isinstance(fuel_capacity, dict) else 0.0
    if not loadout.get("UnladenMass") or not main_fuel:
        raise ShipDataError("The Loadout is missing ship mass or fuel tank capacity.")
    booster = next((m for m in modules if "guardianfsdbooster" in str(m.get("Item", "")).lower() and m.get("On", True)), None)
    booster_symbol = str(booster.get("Item", "")).lower() if booster else ""
    special = SPECIAL_DRIVES.get(symbol, {})
    current_fuel = loadout.get("FuelLevel")
    params = {
        "ship": loadout.get("ShipName") or loadout.get("Ship"), "ship_id": loadout.get("ShipID"),
        "drive_symbol": symbol, "drive_size": _module_size(symbol), "optimal_mass": float(optimal_mass),
        "fuel_power": float(spec["fuel_power"]), "fuel_multiplier": float(spec["fuel_multiplier"]),
        "max_fuel_per_jump": float(max_fuel), "base_mass": float(loadout["UnladenMass"]),
        "cargo": max(0.0, float(cargo_tonnes)), "tank_size": main_fuel, "internal_tank_size": reserve,
        "current_fuel": float(current_fuel) if current_fuel is not None else None,
        "guardian_booster": bool(booster), "range_boost": float(GUARDIAN_BOOSTERS.get(booster_symbol, 0.0)) if booster else 0.0,
        "neutron_multiplier": float(special.get("neutron_multiplier", spec.get("neutron_multiplier", 4.0))),
        "jump_range": float(loadout.get("MaxJumpRange", 0)),
    }
    params["signature"] = json.dumps([params[key] for key in (
        "ship_id", "drive_symbol", "optimal_mass", "base_mass", "cargo", "tank_size",
        "internal_tank_size", "range_boost", "max_fuel_per_jump", "neutron_multiplier",
        "fuel_power", "fuel_multiplier")], separators=(",", ":"))
    if params["jump_range"] <= 0:
        raise ShipDataError("The Loadout is missing the in-game maximum jump range.")
    return params


def _module_size(symbol: str) -> int | None:
    match = re.search(r"(?:size|_)(\d+)_class", symbol)
    return int(match.group(1)) if match else None


def neutron_multiplier(drive_symbol: str, default: float = 4.0) -> float:
    symbol = drive_symbol.lower()
    return float(SPECIAL_DRIVES.get(symbol, {}).get("neutron_multiplier", FSD_SPECS.get(symbol, {}).get("neutron_multiplier", default)))
