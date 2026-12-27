import asyncio
import json
import os
import tempfile
import unittest
from urllib.parse import parse_qs

from neutron_navigator.journal import JournalMonitor, discover_journal_dirs, read_historical
from neutron_navigator.settings import StateStore
from neutron_navigator.ship import FSD_SPECS, ShipDataError, neutron_multiplier, parse_ship
from neutron_navigator.spansh import SpanshClient
from neutron_navigator.clipboard import ClipboardService
from neutron_navigator.app import Navigator


def loadout(symbol="int_hyperdrive_size5_class5"):
    return {"event": "Loadout", "Ship": "test_ship", "ShipID": 4, "ShipName": "Test Vessel",
            "UnladenMass": 500, "MaxJumpRange": 30.0, "FuelCapacity": {"Main": 16, "Reserve": 1},
            "Modules": [{"Slot": "FrameShiftDrive", "Item": symbol, "On": True,
                         "Engineering": {"Modifiers": [{"Label": "FSDOptimalMass", "Value": 1900.0}]}},
                        {"Slot": "Slot01_Size5", "Item": "int_guardianfsdbooster_size5", "On": True}]}


class JournalTests(unittest.TestCase):
    def test_discovery_respects_override(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(discover_journal_dirs(override=root), [os.path.realpath(root)])
            self.assertEqual(discover_journal_dirs(override=os.path.join(root, "missing")), [])

    def test_historical_loadout_and_bad_records(self):
        with tempfile.TemporaryDirectory() as root:
            with open(os.path.join(root, "Journal.01.log"), "w") as f:
                f.write("{broken}\n")
                f.write(json.dumps(loadout()) + "\n")
            events = read_historical(root)
            self.assertEqual([e["event"] for e in events], ["Loadout"])

    def test_incremental_partial_line_rotation_and_duplicate(self):
        with tempfile.TemporaryDirectory() as root:
            path = os.path.join(root, "Journal.01.log")
            received = []
            monitor = JournalMonitor(root, received.append)
            event = {"timestamp": "1", "event": "FSDJump", "StarSystem": "A"}
            with open(path, "wb") as f: f.write(json.dumps(event).encode() + b"\n{" )
            monitor._poll_once()
            self.assertEqual(len(received), 1)
            with open(path, "ab") as f: f.write(b'"timestamp":"2","event":"FSDJump","StarSystem":"B"}\n')
            monitor._poll_once()
            monitor._poll_once()
            self.assertEqual([e["StarSystem"] for e in received], ["A", "B"])
            with open(path, "wb") as f: f.write(json.dumps({"timestamp":"3","event":"FSDJump","StarSystem":"C"}).encode()+b"\n")
            monitor._poll_once()
            self.assertEqual(received[-1]["StarSystem"], "C")


class ShipTests(unittest.TestCase):
    def setUp(self): self.original = dict(FSD_SPECS)
    def tearDown(self): FSD_SPECS.clear(); FSD_SPECS.update(self.original)

    def test_uses_engineered_optimal_mass_and_detects_booster(self):
        FSD_SPECS["int_hyperdrive_size5_class5"] = {"fuel_power": 2.45, "fuel_multiplier": .012, "max_fuel": 5}
        parsed = parse_ship(loadout(), 2)
        self.assertEqual(parsed["optimal_mass"], 1900)
        self.assertTrue(parsed["guardian_booster"])
        self.assertEqual(parsed["cargo"], 2)

    def test_unknown_module_fails_closed(self):
        with self.assertRaises(ShipDataError): parse_ship(loadout("made_up_fsd"))

    def test_confirmed_enhanced_drive_uses_six_times_neutron_multiplier(self):
        symbol = "int_hyperdrive_overcharge_size8_class5_overchargebooster_mkii"
        self.assertEqual(neutron_multiplier(symbol), 6.0)


class SpanshTests(unittest.IsolatedAsyncioTestCase):
    def test_spansh_uses_numeric_switches_and_starts_uncharged(self):
        ship = parse_ship(loadout())
        for neutron in (True, False):
            with self.subTest(neutron=neutron):
                data = SpanshClient.form_data("Sol", "Colonia", ship, neutron)
                params = parse_qs(data.decode())
                self.assertEqual(params["is_supercharged"], ["0"])
                self.assertEqual(params["use_supercharge"], ["1" if neutron else "0"])
                self.assertEqual(params["use_injections"], ["0"])
                self.assertEqual(params["exclude_secondary"], ["0"])
                self.assertEqual(params["refuel_every_scoopable"], ["1"])

    def test_confirmed_sol_colonia_shape_and_neutron_range(self):
        systems = [{"name":"Sol"}] + [{"name":f"Waypoint {i}", "distance":557.51 if i == 1 else 70} for i in range(1, 48)] + [{"name":"Colonia", "distance":48}]
        stops = SpanshClient.waypoint_list(systems, "Sol")
        self.assertEqual(len(stops), 48)
        self.assertEqual(stops[-1]["name"], "Colonia")
        self.assertGreater(max(j["distance"] for j in stops), 500)

    async def test_form_serialization_and_job_started_then_completed(self):
        ship = {"base_mass": 500, "cargo": 0, "tank_size": 16, "internal_tank_size": 1,
                "fuel_power": 2.45, "fuel_multiplier": .012, "max_fuel_per_jump": 5,
                "optimal_mass": 1900, "range_boost": 10.5, "neutron_multiplier": 6,
                "signature": "test"}
        calls = []
        async def wait_poll(): await asyncio.sleep(.001)
        def request(method, url, data, timeout):
            calls.append((method, url, data))
            if method == "POST": return 202, b'{"job":"JOB-1","status":"queued"}'
            if len([c for c in calls if c[0] == "GET"]) == 1: return 200, b'{"state":"started","status":"queued"}'
            return 200, b'{"state":"completed","status":"ok","result":{"jumps":[{"name":"Sol"},{"name":"Colonia","distance":500}]}}'
        client = SpanshClient(poll_interval=.001, request=request)
        result = await client.calculate("Sol", "Colonia", ship, True)
        self.assertEqual(result["job"], "JOB-1")
        self.assertEqual(len(result["jumps"]), 2)
        self.assertIn(b"supercharge_multiplier=6", calls[0][2])
        self.assertEqual(len([c for c in calls if c[0] == "GET"]), 2)

    def test_serialization_requires_critical_ship_fields(self):
        with self.assertRaises(Exception): SpanshClient.form_data("A", "B", {}, True)


class PersistenceClipboardTests(unittest.IsolatedAsyncioTestCase):
    async def test_settings_and_route_progress_persist_atomically(self):
        with tempfile.TemporaryDirectory() as root:
            store = StateStore(os.path.join(root, "settings"), os.path.join(root, "data"))
            store.load(); store.settings["auto_copy"] = False
            store.state.update({"route": {"jumps": [{"name":"B"}]}, "waypoint_index": 1})
            store.save()
            loaded = StateStore(os.path.join(root, "settings"), os.path.join(root, "data")); loaded.load()
            self.assertFalse(loaded.settings["auto_copy"])
            self.assertEqual(loaded.state["waypoint_index"], 1)

    async def test_clipboard_rejects_unsafe_names(self):
        ok, message = await ClipboardService().copy("System\nInjected")
        self.assertFalse(ok)
        self.assertIn("unsupported", message)


class NavigationTests(unittest.TestCase):
    def setUp(self):
        class DeckyMock:
            DECKY_PLUGIN_SETTINGS_DIR = tempfile.mkdtemp()
            DECKY_PLUGIN_RUNTIME_DIR = tempfile.mkdtemp()
            DECKY_USER_HOME = tempfile.gettempdir()
        self.navigator = Navigator(DeckyMock())
        self.navigator.store.load()
        self.navigator.store.settings["auto_copy"] = False
        self.navigator.store.state["route"] = {"source":"A", "destination":"D", "ship_signature":"test", "jumps":[
            {"name":"B", "id64":2}, {"name":"C", "id64":3}, {"name":"D", "id64":4}]}
        self.navigator.store.state["waypoint_index"] = 0

    def test_only_expected_jump_advances_and_deviation_preserves_waypoint(self):
        self.navigator._advance_if_expected({"event":"FSDJump", "timestamp":"1", "StarSystem":"X", "SystemAddress":9})
        self.assertEqual(self.navigator.store.state["waypoint_index"], 0)
        self.assertTrue(self.navigator.deviation)
        self.navigator._advance_if_expected({"event":"FSDJump", "timestamp":"2", "StarSystem":"B", "SystemAddress":2})
        self.assertEqual(self.navigator.store.state["waypoint_index"], 1)
        self.assertFalse(self.navigator.deviation)

    def test_duplicate_jump_does_not_mark_deviation_after_advance(self):
        event = {"event":"FSDJump", "timestamp":"2", "StarSystem":"B", "SystemAddress":2}
        self.navigator._advance_if_expected(event)
        self.navigator._advance_if_expected(event)
        self.assertEqual(self.navigator.store.state["waypoint_index"], 1)
        self.assertFalse(self.navigator.deviation)

    def test_manual_waypoint_selection_clamps(self):
        self.navigator.store.state["waypoint_index"] = 99
        self.navigator.store._validate()
        self.assertEqual(self.navigator.store.state["waypoint_index"], 0)


if __name__ == "__main__": unittest.main()
