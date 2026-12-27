import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from neutron_navigator.app import Navigator
from neutron_navigator.clipboard import ClipboardService
from neutron_navigator.journal import JournalMonitor, read_historical
from neutron_navigator.spansh import SpanshClient, SpanshError
from tests.test_core import loadout


class JournalRegressionTests(unittest.TestCase):
    def test_old_copy_rotation_and_active_file_removal(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first = root / "Journal.2026-10-21T115000.09.log"
            second = root / "Journal.2026-10-21T115000.10.log"

            def append(path, name, stamp):
                with path.open("a") as stream:
                    stream.write(json.dumps({"event": "FSDJump", "StarSystem": name, "timestamp": stamp}) + "\n")

            received = []
            monitor = JournalMonitor(directory, lambda e: received.append(e["StarSystem"]))
            append(first, "A", "1")
            monitor.snapshot()
            append(root / "Journal.251221120000.01.log", "Old", "0")
            monitor.directory_stamp = None
            monitor._poll_once()
            append(first, "B", "2")
            monitor._poll_once()
            append(second, "C", "3")
            monitor._rescan_at = 0
            monitor._poll_once()
            second.unlink()
            monitor.directory_stamp = None
            monitor._poll_once()
            append(first, "D", "4")
            monitor._poll_once()
            self.assertEqual(received, ["B", "C", "D"])


class RouteRegressionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = self.temp.name
        self.nav = Navigator(SimpleNamespace(DECKY_PLUGIN_SETTINGS_DIR=root + '/settings',
                                            DECKY_PLUGIN_RUNTIME_DIR=root + '/runtime', DECKY_USER_HOME=root))
        self.nav.store.load()
        self.nav.store.settings['auto_copy'] = False
        self.nav.loadout = loadout()
        self.nav.current_system = {'name': 'A'}
        self.nav.store.state['route'] = {'source': 'A', 'destination': 'D', 'jumps': [
            {'name': 'B', 'id64': 2}, {'name': 'C', 'id64': 3}, {'name': 'D', 'id64': 4}]}

    def test_fuel_recovery_requires_same_ship(self):
        directory = self.temp.name
        for old_ship, expected in [(3, None), (4, 7.5)]:
            with self.subTest(old_ship=old_ship):
                events = [
                    {"event": "LoadGame", "ShipID": old_ship, "FuelLevel": 3},
                    {"event": "Location", "StarSystem": "A"},
                    {"event": "FuelScoop", "Total": 7.5},
                    loadout(),
                ]
                Path(directory, "Journal.01.log").write_text("".join(json.dumps(e) + "\n" for e in events))
                for event in read_historical(directory):
                    self.nav._handle_event(event, historical=True)
                self.assertEqual(self.nav.current_system["name"], "A")
                self.assertEqual(self.nav.get_state()["ship"]["current_fuel"], expected)

    async def test_disable_auto_copy_while_provider_is_busy(self):
        self.nav.store.settings["auto_copy"] = True
        started, release = asyncio.Event(), asyncio.Event()

        async def slow_copy(name):
            started.set()
            await release.wait()
            return False, "unavailable"

        self.nav.clipboard.copy = slow_copy
        task = asyncio.create_task(self.nav.select_waypoint(1))
        await asyncio.wait_for(started.wait(), 1)
        await self.nav.update_settings({"auto_copy": False})
        await self.nav.update_settings({"auto_copy": True})
        release.set()
        await task
        self.assertIsNone(self.nav.get_state()["clipboard_request"])

    async def test_browser_copy_one_claim_only_and_invalid_text_rejected(self):
        self.nav.clipboard.copy = AsyncMock(return_value=(False, "unavailable"))
        request = (await self.nav.copy_waypoint())["request"]
        self.assertEqual(self.nav.claim_clipboard(request["id"]), "B")
        self.assertIsNone(self.nav.claim_clipboard(request["id"]))
        self.nav.report_clipboard_result(request["id"], True)
        self.assertTrue(self.nav.get_state()["copied"])
        self.nav.store.state["route"]["jumps"][0]["name"] = "Sol\nInjected"
        self.assertFalse((await self.nav.copy_waypoint())["ok"])
        self.nav.clipboard.copy.assert_awaited_once()
        self.assertIsNone(self.nav.get_state()["clipboard_request"])
        self.nav.store._validate()
        self.assertIsNone(self.nav.get_state()["route"])

    async def test_refuel_reminder_tracks_arrival_even_without_notifications(self):
        self.nav.store.state["route"]["jumps"][0]["must_refuel"] = True
        self.nav._handle_event({"event": "FSDJump", "StarSystem": "B"})
        self.assertEqual(self.nav.get_state()["refuel_at"], "B")
        self.assertEqual(self.nav.get_state()["next_jump"]["name"], "C")
        self.nav.store.load()
        self.assertEqual(self.nav.get_state()["refuel_at"], "B")
        self.nav._handle_event({"event": "FuelScoop", "Total": 15})
        self.assertIsNone(self.nav.get_state()["refuel_at"])
        self.nav.store.state["route"]["jumps"][1]["must_refuel"] = True
        self.nav._handle_event({"event": "FSDJump", "StarSystem": "C"})
        self.assertEqual(self.nav.get_state()["refuel_at"], "C")
        self.nav._handle_event({"event": "FSDJump", "StarSystem": "X"})
        self.assertIsNone(self.nav.get_state()["refuel_at"])

    def test_saved_distances_are_safe_to_format(self):
        jumps = self.nav.store.state["route"]["jumps"]
        for jump, value in zip(jumps, ["20.25", "NaN", {}]):
            jump["distance"] = value
        self.nav.store._validate()
        self.assertEqual(jumps[0]["distance"], 20.25)
        self.assertNotIn("distance", jumps[1])
        self.assertNotIn("distance", jumps[2])

    def test_skipping_waypoints_and_conflicting_addresses(self):
        self.assertFalse(self.nav._advance_if_current_waypoint({'name': 'D', 'address': 99}))
        self.assertTrue(self.nav._advance_if_current_waypoint({'name': 'C', 'address': 3}))
        self.assertEqual(self.nav.get_state()['next_jump']['name'], 'D')
        self.assertTrue(self.nav._advance_if_current_waypoint({'name': 'D', 'address': 4}))
        self.assertEqual(self.nav.get_state()['remaining'], 0)

    def test_ship_cargo_uses_count_ignores_srv_and_refuel_updates_fuel(self):
        self.nav._handle_event({'event': 'Cargo', 'Vessel': 'Ship', 'Count': 21})
        self.nav._handle_event({'event': 'Cargo', 'Vessel': 'SRV', 'Count': 2})
        self.assertEqual(self.nav.cargo_tonnes, 21)
        self.nav._handle_event({'event': 'RefuelAll', 'Amount': 8})
        self.assertEqual(self.nav.loadout['FuelLevel'], 16)

    async def test_manual_fallback_ack_and_backend_success_clear_pending(self):
        self.nav.clipboard.copy = AsyncMock(return_value=(False, 'no provider'))
        reply = await self.nav.copy_waypoint()
        request = reply['request']
        self.assertEqual(request['text'], 'B')
        self.nav.report_clipboard_result(request['id'] - 1, True)
        self.assertIsNotNone(self.nav.clipboard_request)
        self.nav.report_clipboard_result(request['id'], True)
        self.assertIsNone(self.nav.get_state()['clipboard_request'])
        await self.nav.copy_waypoint()
        self.nav.clipboard.copy.return_value = (True, 'Copied')
        await self.nav.copy_waypoint()
        self.assertIsNone(self.nav.clipboard_request)

    async def test_pending_request_cleared_on_arrival_and_end_route(self):
        self.nav.clipboard.copy = AsyncMock(return_value=(False, 'no provider'))
        await self.nav.copy_waypoint()
        self.nav._advance_if_current_waypoint({'name': 'D', 'address': 4})
        self.assertIsNone(self.nav.clipboard_request)
        await self.nav.end_route()
        self.assertIsNone(self.nav.store.state['route'])
        self.assertEqual(self.nav.route_status, 'idle')

    async def test_duplicate_calculation_does_not_corrupt_running_state(self):
        started, release = asyncio.Event(), asyncio.Event()
        async def calculate(*args):
            started.set()
            await release.wait()
            return {'source': 'A', 'destination': 'D', 'jumps': [{'name': 'A'}, {'name': 'D'}]}
        self.nav.client.calculate = calculate
        first = asyncio.create_task(self.nav.calculate_route('D'))
        await started.wait()
        duplicate = await self.nav.calculate_route('X')
        self.assertFalse(duplicate['ok'])
        self.assertNotEqual(self.nav.route_status, 'failed')
        release.set()
        self.assertTrue((await first)['ok'])

    async def test_unexpected_failure_and_cancel_leave_no_persisted_job(self):
        self.nav.client.calculate = AsyncMock(side_effect=RuntimeError('broken transport'))
        with self.assertLogs('neutron_navigator.app', level='ERROR'):
            self.assertFalse((await self.nav.calculate_route('D'))['ok'])
        self.assertEqual(self.nav.route_status, 'failed')
        self.nav.client.calculate = AsyncMock(side_effect=asyncio.CancelledError())
        self.assertTrue((await self.nav.calculate_route('D'))['cancelled'])
        self.nav.store.load()
        self.assertIsNone(self.nav.store.state['job'])
        self.assertFalse(self.nav._calculating)

    def test_old_route_boost_migration_keeps_first_leg_unknown(self):
        self.nav.store.state['route']['jumps'][0]['has_neutron'] = True
        self.nav.store._validate()
        jumps = self.nav.store.state['route']['jumps']
        self.assertIsNone(jumps[0]['boosted'])
        self.assertTrue(jumps[1]['boosted'])


class TransportRegressionTests(unittest.IsolatedAsyncioTestCase):
    def test_boost_belongs_to_departure_including_first_leg(self):
        raw = [{'name': 'A', 'has_neutron': True}, {'name': 'B', 'has_neutron': False}, {'name': 'C', 'has_neutron': True}]
        jumps = SpanshClient.waypoint_list(raw, 'A')
        self.assertEqual([j['boosted'] for j in jumps], [True, False])
        self.assertNotIn('boosted', raw[1])

    async def test_unexpected_precharged_route_is_rejected(self):
        client = SpanshClient(poll_interval=0)
        client._json = AsyncMock(side_effect=[
            (202, {"job": "test"}),
            (200, {"state": "completed", "status": "ok",
                   "parameters": {"is_supercharged": True},
                   "result": {"jumps": [{"name": "Sol"}, {"name": "Maia"}]}}),
        ])
        with patch.object(client, "form_data", return_value=b"is_supercharged=0"):
            with self.assertRaisesRegex(SpanshError, "pre-charged"):
                await client.calculate("Sol", "Maia", {"signature": "test"}, True)

    async def test_polling_http_error_stops_immediately(self):
        client = SpanshClient(poll_interval=0)
        client._json = AsyncMock(side_effect=[(202, {'job': 'job'}), (404, {'error': 'Job expired'})])
        with patch.object(client, 'form_data', return_value=b''):
            with self.assertRaisesRegex(SpanshError, 'Job expired'):
                await client.calculate('A', 'B', {'signature': 'x'}, True)
        self.assertEqual(client._json.await_count, 2)
        self.assertIsNone(client._task)

    async def test_sagittarius_name_uses_stdin_and_controls_rejected(self):
        service = ClipboardService()
        proc = MagicMock()
        proc.stdin.drain = AsyncMock()
        proc.stdin.wait_closed = AsyncMock()
        proc.wait = AsyncMock(return_value=0)
        proc.returncode = 0
        with patch.object(service, '_xclip_path', return_value='/fake/xclip'), \
             patch('neutron_navigator.clipboard.shutil.which', return_value=None), \
             patch('asyncio.create_subprocess_exec', new=AsyncMock(return_value=proc)) as spawn:
            self.assertTrue((await service.copy('Sagittarius A*'))[0])
            proc.stdin.write.assert_called_once_with(b'Sagittarius A*')
            self.assertNotIn('Sagittarius A*', spawn.call_args.args)
            self.assertFalse((await service.copy('Sol\nInjected'))[0])
            self.assertFalse((await service.copy('Sol\x00'))[0])
            self.assertEqual(spawn.await_count, 1)
