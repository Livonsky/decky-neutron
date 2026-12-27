from __future__ import annotations

import asyncio
import os
import logging
import time
from typing import Any

from .clipboard import ClipboardService
from .journal import JournalMonitor, discover_journal_dirs, latest_session
from .settings import DEFAULTS, StateStore
from .ship import ShipDataError, parse_ship
from .spansh import SpanshClient, SpanshError
from .waypoints import valid_name


def _norm(name: str) -> str:
    return " ".join(name.casefold().split())


class Navigator:
    def __init__(self, decky_api: Any):
        self.decky = decky_api
        self._cached_route = None
        self._route_revision = ""
        self.store = StateStore(decky_api.DECKY_PLUGIN_SETTINGS_DIR, decky_api.DECKY_PLUGIN_RUNTIME_DIR)
        self.client = SpanshClient()
        self.clipboard = ClipboardService(user_home=getattr(decky_api, "DECKY_USER_HOME", None))
        self._copy_lock = asyncio.Lock()
        self._auto_generation = 0
        self._waypoint_generation = 0
        self._copy_success_until = 0.0
        self._refuelled = False
        self._fuel_ship_id = None
        self._discovery_lock = asyncio.Lock()
        self._background: set[asyncio.Task] = set()
        self._fuel = None
        self._full_tank = False
        self._calculating = False
        self.monitor: JournalMonitor | None = None
        self.monitor_task: asyncio.Task | None = None
        self.current_system: dict | None = None
        self.loadout: dict | None = None
        self.cargo_tonnes = 0.0
        self.journal_dir = ""
        self.discovery_error = ""
        self.route_status = "idle"
        self.error = ""
        self.clipboard_message = ""
        self.clipboard_request_id = time.time_ns() // 1000
        self.clipboard_request: dict | None = None
        self._fallback_until = 0.0
        self.route_stale = False
        self.deviation = False
        self.processed_jump_ids: set[str] = set()

    async def start(self) -> None:
        self.store.load()
        if self.store.state.get("job"):
            self.error = "A previous route calculation was interrupted by a plugin restart. Retry to recalculate."
            self.route_status = "failed"
            self.store.state["job"] = None
            self.store.save()
        await self._discover()

    async def stop(self) -> None:
        if self.monitor:
            self.monitor.stop()
            self.monitor = None
        if self.monitor_task:
            self.monitor_task.cancel()
            try: await self.monitor_task
            except asyncio.CancelledError: pass
        await self.client.cancel()
        for task in tuple(self._background):
            task.cancel()
        await asyncio.gather(*tuple(self._background), return_exceptions=True)
        await self.clipboard.close()
        self.store.save()

    async def _discover(self) -> None:
        async with self._discovery_lock:
            home = getattr(self.decky, "DECKY_USER_HOME", os.path.expanduser("~"))
            dirs = await asyncio.to_thread(discover_journal_dirs, home=home, override=self.store.settings["journal_path"])
            directory = dirs[0] if len(dirs) == 1 else await asyncio.to_thread(max, dirs, key=latest_session, default="")
            loop = asyncio.get_running_loop()

            def deliver(event: dict) -> None:
                if self.monitor is monitor:
                    self._handle_event(event)

            monitor = JournalMonitor(directory, lambda event: loop.call_soon_threadsafe(deliver, event))
            try:
                history = await asyncio.to_thread(monitor.snapshot) if directory else []
            except OSError:
                directory, history = "", []
            if self.monitor:
                self.monitor.stop()
            if self.monitor_task:
                self.monitor_task.cancel()
            self.monitor = None
            self.monitor_task = None
            self.current_system = self.loadout = self._fuel = None
            self._fuel_ship_id = None
            self._full_tank = False
            self._refuelled = False
            self.route_stale = self.deviation = False
            self.cargo_tonnes = 0.0
            self.processed_jump_ids.clear()
            self.journal_dir = directory
            self.discovery_error = "" if directory else "Journal directory not found. Check Settings."
            if not directory:
                return
            for event in history:
                self._handle_event(event, historical=True)
            self._advance_if_current_waypoint()
            if self._refuelled or not self.current_system or self.store.state.get("refuel_at") != self.current_system["name"]:
                self._clear_refuel()
            self.monitor = monitor
            self.monitor_task = asyncio.create_task(monitor.run())

    def _set_fuel(self, level) -> None:
        self._full_tank = False
        self._fuel = level
        if self.loadout:
            self.loadout["FuelLevel"] = level

    def _clear_refuel(self) -> None:
        if self.store.state.pop("refuel_at", None):
            self.store.save()

    def _reset_copy(self) -> None:
        self._waypoint_generation += 1
        self.clipboard_request = None
        self.clipboard_message = ""
        self._copy_success_until = 0.0

    def _handle_event(self, event: dict, historical: bool = False) -> None:
        kind = event.get("event")
        if kind in ("ShipyardSwap", "ShipyardNew", "ShipyardBuy"):
            self._full_tank = False
            self._fuel = self._fuel_ship_id = self.loadout = None
            if not historical:
                self._clear_refuel()
        elif kind == "Loadout":
            if ((self._fuel_ship_id is not None and self._fuel_ship_id != event.get("ShipID"))
                    or (self.loadout and self.loadout.get("ShipID") != event.get("ShipID"))):
                self._fuel = None
                self._full_tank = False
            self._fuel_ship_id = event.get("ShipID")
            self.loadout = dict(event)
            if event.get("FuelLevel") is not None:
                self._set_fuel(event["FuelLevel"])
            elif self._full_tank:
                capacity = event.get("FuelCapacity", {})
                self._set_fuel(capacity.get("Main") if isinstance(capacity, dict) else capacity)
            elif self._fuel is not None:
                self.loadout["FuelLevel"] = self._fuel
            if self.store.state.get("route"):
                try:
                    live = parse_ship(event, self.cargo_tonnes)
                    self.route_stale = live["signature"] != self.store.state["route"].get("ship_signature")
                except ShipDataError:
                    self.route_stale = True
        elif kind in ("Location", "FSDJump", "CarrierJump") and event.get("StarSystem"):
            if not self.current_system or self.current_system["name"] != event["StarSystem"]:
                self._refuelled = False
            if not historical and self.store.state.get("refuel_at") != event["StarSystem"]:
                self._clear_refuel()
            self.current_system = {"name": str(event["StarSystem"]), "address": event.get("SystemAddress"), "timestamp": event.get("timestamp")}
            self.store.state["last_location"] = self.current_system
            if kind in ("FSDJump", "CarrierJump"):
                if historical:
                    self.processed_jump_ids.add(self._jump_id(event))
                else:
                    self._advance_if_expected(event)
            elif kind == "Location" and not historical:
                self._advance_if_current_waypoint()
            if event.get("FuelLevel") is not None:
                self._set_fuel(event["FuelLevel"])
        elif kind == "Cargo" and event.get("Vessel", "Ship") == "Ship":
            # Commodity counts are tonnes in Elite's cargo manifest.
            self.cargo_tonnes = max(0, float(event.get("Count", 0)))
            if self.store.state.get("route") and self.loadout:
                try: self.route_stale = parse_ship(self.loadout, self.cargo_tonnes)["signature"] != self.store.state["route"].get("ship_signature")
                except ShipDataError: self.route_stale = True
        elif kind == "LoadGame":
            self.current_system = self.loadout = None
            self._refuelled = False
            self.cargo_tonnes = 0.0
            self._set_fuel(event.get("FuelLevel"))
            self._fuel_ship_id = event.get("ShipID")
        elif kind == "FuelScoop" and event.get("Total") is not None:
            self._set_fuel(event["Total"])
        elif kind == "RefuelPartial" and isinstance(self._fuel, (int, float)) and isinstance(event.get("Amount"), (int, float)):
            self._set_fuel(self._fuel + event["Amount"])
        elif kind == "RefuelAll" and not self.loadout:
            self._full_tank = True
        elif kind == "RefuelAll" and self.loadout:
            capacity = self.loadout.get("FuelCapacity", {})
            self._set_fuel(capacity.get("Main", 0) if isinstance(capacity, dict) else capacity)

        if kind in ("FuelScoop", "RefuelAll", "RefuelPartial"):
            self._refuelled = True
            if not historical:
                self._clear_refuel()

    def _advance_if_expected(self, event: dict) -> None:
        event_id = self._jump_id(event)
        if event_id in self.processed_jump_ids:
            return
        if len(self.processed_jump_ids) >= 2048:
            self.processed_jump_ids.clear()
        self.processed_jump_ids.add(event_id)
        route = self.store.state.get("route")
        if not route:
            return
        if int(self.store.state.get("waypoint_index", 0)) >= len(route.get("jumps", [])):
            return
        if not self._advance_if_current_waypoint(event):
            if (event.get("StarSystem")
                    and _norm(event["StarSystem"]) != _norm(str(route.get("source", "")))):
                self.deviation = True

    def _advance_if_current_waypoint(self, location: dict | None = None) -> bool:
        """Reconcile location with the remaining route, including skipped waypoints."""
        route = self.store.state.get("route")
        current = location or self.current_system
        if not route or not current:
            return False
        jumps = route.get("jumps", [])
        index = int(self.store.state.get("waypoint_index", 0))
        if index >= len(jumps):
            return False
        actual_id = current.get("SystemAddress", current.get("address"))
        actual_name = _norm(str(current.get("StarSystem", current.get("name", ""))))
        matched = None
        for candidate in range(index, len(jumps)):
            expected = jumps[candidate]
            expected_id = expected.get("id64", expected.get("SystemAddress"))
            match = (str(expected_id) == str(actual_id) if expected_id is not None and actual_id is not None
                     else _norm(str(expected.get("name", ""))) == actual_name)
            if match:
                matched = candidate
                break
        if matched is None:
            return False
        index = matched + 1
        self._reset_copy()
        self.store.state["waypoint_index"] = index
        self.deviation = False
        if index < len(jumps) and jumps[matched].get("must_refuel") and not self._refuelled:
            self.store.state["refuel_at"] = current.get("StarSystem", current.get("name"))
        else:
            self.store.state.pop("refuel_at", None)
        notify = bool(location and self.store.settings["jump_notifications"])
        copy = index < len(jumps) and self.store.settings["auto_copy"]
        if copy or notify:
            task = asyncio.create_task(self._on_arrival(route, index, copy, notify, self._auto_generation, self._waypoint_generation))
            self._background.add(task)
            task.add_done_callback(self._background.discard)
        self.store.save()
        return True

    async def _on_arrival(self, route: dict, index: int, copy: bool, notify: bool,
                          auto_generation: int, waypoint_generation: int) -> None:
        jumps = route["jumps"]
        try:
            if waypoint_generation != self._waypoint_generation or self.store.state["route"] is not route:
                return
            if copy and self.store.settings["auto_copy"] and auto_generation == self._auto_generation:
                await self._copy(jumps[index]["name"], automatic=True)
            if (notify and self.store.settings["jump_notifications"] and
                    self.store.state["route"] is route and waypoint_generation == self._waypoint_generation):
                await self.decky.emit("jump_arrival", {
                    "next": jumps[index]["name"] if index < len(jumps) else None,
                    "arrived": jumps[index - 1]["name"], "completed": index, "total": len(jumps),
                    "refuel": bool(self.store.state.get("refuel_at")),
                })
        except Exception:
            logging.getLogger(__name__).exception("Waypoint update failed")

    @staticmethod
    def _jump_id(event: dict) -> str:
        return ":".join(str(event.get(k, "")) for k in ("timestamp", "SystemAddress", "StarSystem", "event"))

    def _ship(self) -> dict:
        if not self.loadout:
            raise ShipDataError("Waiting for a Loadout journal event. Launch Elite Dangerous or set a journal directory containing a recent journal.")
        return parse_ship(self.loadout, self.cargo_tonnes)

    def get_state(self, known_revision: str = "") -> dict:
        if self.clipboard_request and time.monotonic() >= self._fallback_until:
            self.clipboard_request = None
        route = self.store.state.get("route")
        if route is not self._cached_route:
            self._cached_route = route
            self._route_revision = str(time.time_ns()) if route else ""
        # Route geometry is immutable until the next calculation. Send it once per panel.
        route_data = {} if route and self._route_revision == known_revision else {"route": route}
        index = int(self.store.state.get("waypoint_index", 0))
        next_jump = route["jumps"][index] if route and index < len(route["jumps"]) else None
        try: ship = self._ship()
        except ShipDataError as e: ship = None; ship_error = str(e)
        else: ship_error = ""
        if not ship and self.loadout:
            fuel_capacity = self.loadout.get("FuelCapacity", {})
            tank = fuel_capacity.get("Main", 0) if isinstance(fuel_capacity, dict) else fuel_capacity
            ship = {"ship": self.loadout.get("ShipName") or self.loadout.get("Ship"), "jump_range": self.loadout.get("MaxJumpRange"),
                    "current_fuel": self.loadout.get("FuelLevel"), "tank_size": tank}
        return {
            "current_system": self.current_system, "ship": ship, "ship_error": ship_error,
            "journal_dir": self.journal_dir, "journal_error": self.discovery_error,
            "settings": self.store.settings, **route_data, "route_revision": self._route_revision,
            "route_status": self.route_status,
            "route_error": self.error, "route_stale": self.route_stale, "deviation": self.deviation,
            "waypoint_index": index, "next_jump": next_jump, "clipboard_message": self.clipboard_message,
            "clipboard_request": self.clipboard_request,
            "clipboard_error": self.clipboard_message if not self._copy_success_until and not self.clipboard_request else "",
            "copied": time.monotonic() < self._copy_success_until,
            "refuel_at": self.store.state.get("refuel_at"),
            "remaining": max(0, len(route["jumps"]) - index) if route else None,
        }

    async def update_settings(self, patch: dict) -> dict:
        if not isinstance(patch, dict): return {"ok": False, "error": "Invalid settings."}
        if "manual_origin" in patch and patch["manual_origin"] != "" and not valid_name(patch["manual_origin"]):
            return {"ok": False, "error": "Invalid origin system."}
        self.store.settings.update({k: v for k, v in patch.items() if k in DEFAULTS})
        self.store._validate()
        if not self.store.settings["auto_copy"] and "auto_copy" in patch:
            self._auto_generation += 1
            if self.clipboard_request and self.clipboard_request["automatic"]:
                self.clipboard_request = None
                self.clipboard_message = ""
        self.store.save()
        if "journal_path" in patch:
            await self._discover()
        return {"ok": True, "state": self.get_state()}

    async def retry_journal_discovery(self) -> dict:
        await self._discover()
        return self.get_state()

    async def calculate_route(self, destination: str) -> dict:
        if self._calculating:
            return {"ok": False, "error": "A route calculation is already in progress."}
        self._calculating = True
        self.route_status, self.error = "validating", ""
        try:
            ship = self._ship()
            origin = ((self.current_system or {}).get("name", "") if self.store.settings.get("auto_origin", True)
                      else self.store.settings.get("manual_origin", "").strip())
            if not origin: raise ValueError("Current system is unknown. Set a manual origin in Settings.")
            self.store.state["job"] = {"id": None, "state": "submitting", "destination": destination, "updated_at": time.time()}
            self.store.save()
            auto_origin = self.store.settings["auto_origin"]
            route = await self.client.calculate(origin, destination, ship, True, self._set_route_state,
                self._set_job_id, self.store.settings["algorithm"], self.store.settings["fuel_reserve"])
            current_origin = ((self.current_system or {}).get("name", "") if self.store.settings["auto_origin"]
                              else self.store.settings["manual_origin"])
            if auto_origin != self.store.settings["auto_origin"] or _norm(current_origin) != _norm(origin):
                raise SpanshError("Origin changed while plotting. Calculate again from your new location.")
            if self._ship()["signature"] != ship["signature"]:
                raise SpanshError("Ship or cargo changed while plotting. Calculate again.")
            jumps = self.client.waypoint_list(route["jumps"], origin)
            route["jumps"] = jumps
            if not jumps: raise SpanshError("Spansh returned no destination waypoints.")
            self.store.state.update({"route": route, "job": None, "waypoint_index": 0})
            self._reset_copy()
            self.store.state.pop("refuel_at", None)
            self.route_status, self.route_stale, self.deviation = "completed", False, False
            if self.store.settings.get("auto_copy"):
                await self._copy(jumps[0].get("name", ""), automatic=True)
            return {"ok": True, "state": self.get_state()}
        except asyncio.CancelledError:
            self.route_status = "cancelled"
            self.store.state["job"] = None
            return {"ok": False, "cancelled": True}
        except (ShipDataError, SpanshError, ValueError) as e:
            self.error, self.route_status = str(e), "failed"
            self.store.state["job"] = None
            return {"ok": False, "error": self.error, "state": self.get_state()}
        except Exception:
            logging.getLogger(__name__).exception("Unexpected route calculation failure")
            self.error, self.route_status = "Could not calculate the route. Please try again.", "failed"
            self.store.state["job"] = None
            return {"ok": False, "error": self.error, "state": self.get_state()}
        finally:
            self._calculating = False
            self.store.save()

    def _set_route_state(self, state: str) -> None:
        if self.route_status == state:
            return
        self.route_status = state
        if self.store.state.get("job"):
            self.store.state["job"]["state"] = state
            self.store.state["job"]["updated_at"] = time.time()
            self.store.save()

    def _set_job_id(self, job_id: str) -> None:
        if self.store.state.get("job"):
            self.store.state["job"]["id"] = job_id
            self.store.save()

    async def cancel_route(self) -> dict:
        await self.client.cancel()
        self.route_status, self.store.state["job"] = "cancelled", None
        self.store.save()
        return self.get_state()

    async def _copy(self, name: str, *, automatic: bool) -> tuple[bool, str]:
        route = self.store.state.get("route")
        index = self.store.state["waypoint_index"]
        generation = self._waypoint_generation
        auto_generation = self._auto_generation

        def current() -> bool:
            return (route is not None and self.store.state.get("route") is route
                    and generation == self._waypoint_generation
                    and self.store.state["waypoint_index"] == index
                    and 0 <= index < len(route["jumps"]) and route["jumps"][index]["name"] == name
                    and (not automatic or (self.store.settings["auto_copy"]
                                           and auto_generation == self._auto_generation)))

        async with self._copy_lock:
            if not current():
                return False, "Copy cancelled."
            self.clipboard_request = None
            self.clipboard_message = ""
            self._copy_success_until = 0.0
            if not valid_name(name):
                self.clipboard_message = "Invalid system name."
                return False, self.clipboard_message
            self.clipboard_request_id += 1
            ok, message = await self.clipboard.copy(name)
            if not current():
                return False, "Copy cancelled."
            self.clipboard_message = message
            if ok:
                self._copy_success_until = time.monotonic() + 3
            else:
                self._fallback_until = time.monotonic() + 8
                self.clipboard_request = {"id": self.clipboard_request_id, "text": name.strip(),
                                          "automatic": automatic}
            return ok, message

    def claim_clipboard(self, request_id: int) -> str | None:
        # The panel may have been closed, the route replaced or auto-copy
        # disabled since the last poll. Never reuse an old clipboard request.
        request = self.clipboard_request
        if (not request or request["id"] != request_id or request.get("claimed")
                or time.monotonic() >= self._fallback_until
                or (request["automatic"] and not self.store.settings["auto_copy"])
                or not valid_name(request["text"])):
            return None
        request["claimed"] = True
        return request["text"]

    def report_clipboard_result(self, request_id: int, ok: bool, message: str = "") -> dict:
        if not self.clipboard_request or request_id != self.clipboard_request["id"]:
            return self.get_state()
        self.clipboard_request = None
        self._copy_success_until = time.monotonic() + 3 if ok else 0.0
        self.clipboard_message = "Copied waypoint." if ok else "Clipboard unavailable. Try again."
        return self.get_state()

    async def copy_waypoint(self) -> dict:
        route = self.store.state.get("route")
        index = int(self.store.state.get("waypoint_index", 0))
        if not route or index >= len(route["jumps"]): return {"ok": False, "error": "The route is complete."}
        ok, message = await self._copy(route["jumps"][index].get("name", ""), automatic=False)
        return {"ok": ok, "message": message, "request": self.clipboard_request}

    async def end_route(self) -> dict:
        await self.cancel_route()
        self._reset_copy()
        self.store.state.update({"route": None, "job": None, "waypoint_index": 0})
        self.store.state.pop("refuel_at", None)
        self.error, self.route_status = "", "idle"
        self.route_stale = self.deviation = False
        self.store.save()
        return self.get_state()

    async def move_waypoint(self, delta: int) -> dict:
        route = self.store.state.get("route")
        if not route: return self.get_state()
        self.store.state["waypoint_index"] = max(0, min(len(route["jumps"]), int(self.store.state.get("waypoint_index", 0)) + int(delta)))
        await self._waypoint_changed()
        return self.get_state()

    async def select_waypoint(self, index: int) -> dict:
        route = self.store.state.get("route")
        if not route: return self.get_state()
        self.store.state["waypoint_index"] = max(0, min(len(route["jumps"]) - 1, int(index)))
        await self._waypoint_changed()
        return self.get_state()

    async def _waypoint_changed(self) -> None:
        self._reset_copy()
        self.deviation = False
        self.store.save()
        route = self.store.state.get("route")
        index = int(self.store.state.get("waypoint_index", 0))
        if route and index < len(route["jumps"]) and self.store.settings.get("auto_copy"):
            await self._copy(route["jumps"][index].get("name", ""), automatic=True)
