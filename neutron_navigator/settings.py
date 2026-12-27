from __future__ import annotations

import json
import os
import tempfile
from typing import Any

ALGORITHMS = ("beam", "fuel", "fuel_jumps", "guided", "optimistic", "pessimistic")

DEFAULTS: dict[str, Any] = {
    "auto_origin": True, "manual_origin": "", "journal_path": "",
    "auto_copy": True, "jump_notifications": False, "algorithm": "beam", "fuel_reserve": 0,
}


class StateStore:
    def __init__(self, settings_dir: str, runtime_dir: str):
        self.settings_path = os.path.join(settings_dir, "settings.json")
        self.state_path = os.path.join(runtime_dir, "navigation.json")
        self.settings = dict(DEFAULTS)
        self.state: dict[str, Any] = {"route": None, "job": None, "waypoint_index": 0, "last_location": None}

    def load(self) -> None:
        self.settings = {**DEFAULTS, **self._read(self.settings_path, {})}
        loaded = self._read(self.state_path, {})
        if isinstance(loaded, dict):
            self.state.update(loaded)
        self._validate()

    def _read(self, path: str, fallback: Any) -> Any:
        try:
            with open(path, encoding="utf-8") as f:
                value = json.load(f)
            return value if isinstance(value, type(fallback)) else fallback
        except (OSError, ValueError, TypeError):
            return fallback

    def _validate(self) -> None:
        self.settings["auto_origin"] = bool(self.settings.get("auto_origin", True))
        self.settings["auto_copy"] = bool(self.settings.get("auto_copy", True))
        self.settings["jump_notifications"] = self.settings.get("jump_notifications") is True
        if self.settings.get("algorithm") not in ALGORITHMS:
            self.settings["algorithm"] = "beam"
        if type(self.settings.get("fuel_reserve")) not in (int, float) or self.settings["fuel_reserve"] not in (0, 0.5, 1, 2, 4, 8):
            self.settings["fuel_reserve"] = 0
        # Older versions exposed this option; neutron routing is now always enabled.
        self.settings.pop("neutron_routing", None)
        # Steam libraries are discovered from Steam's own libraryfolders.vdf.
        self.settings.pop("steam_libraries", None)
        for key in ("journal_path", "manual_origin"):
            self.settings[key] = str(self.settings.get(key, ""))[:1024]
        route = self.state.get("route")
        if (not isinstance(route, dict) or not isinstance(route.get("jumps"), list)
                or any(not isinstance(j, dict) or not isinstance(j.get("name"), str) for j in route.get("jumps", []))):
            self.state["route"] = None
            self.state["waypoint_index"] = 0
        else:
            # Old saved routes omitted the source; the first leg's boost is unknown.
            for index, jump in enumerate(route["jumps"]):
                previous = route["jumps"][index - 1] if index else None
                jump.setdefault("boosted", bool(previous["has_neutron"]) if previous and "has_neutron" in previous else None)
            try:
                self.state["waypoint_index"] = int(self.state.get("waypoint_index", 0))
            except (TypeError, ValueError):
                self.state["waypoint_index"] = 0
            if not 0 <= self.state["waypoint_index"] <= len(route["jumps"]):
                self.state["waypoint_index"] = 0

    @staticmethod
    def _atomic_write(path: str, value: Any) -> None:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fd, temp_path = tempfile.mkstemp(prefix=".navigator-", dir=os.path.dirname(path))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(value, f, ensure_ascii=False, separators=(",", ":"))
                f.flush()
                os.fsync(f.fileno())
            os.replace(temp_path, path)
        finally:
            if os.path.exists(temp_path):
                os.unlink(temp_path)

    def save(self) -> None:
        self._atomic_write(self.settings_path, self.settings)
        self._atomic_write(self.state_path, self.state)
