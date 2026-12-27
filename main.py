"""Decky Loader entry point for Decky Neutron."""
from __future__ import annotations

import asyncio
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import decky
from neutron_navigator.app import Navigator


class Plugin:
    async def _main(self):
        self.navigator = Navigator(decky)
        await self.navigator.start()

    async def _unload(self):
        if hasattr(self, "navigator"):
            await self.navigator.stop()

    async def get_state(self, known_revision: str = ""):
        return self.navigator.get_state(known_revision)

    async def update_settings(self, patch: dict):
        return await self.navigator.update_settings(patch)

    async def suggest_systems(self, query: str):
        return await self.navigator.client.suggest(query)

    async def calculate_route(self, destination: str):
        return await self.navigator.calculate_route(destination)

    async def cancel_route(self):
        return await self.navigator.cancel_route()

    async def end_route(self):
        return await self.navigator.end_route()

    async def copy_waypoint(self):
        return await self.navigator.copy_waypoint()

    async def claim_clipboard(self, request_id: int):
        return self.navigator.claim_clipboard(request_id)

    async def report_clipboard_result(self, request_id: int, ok: bool, message: str = ""):
        return self.navigator.report_clipboard_result(request_id, ok, message)

    async def move_waypoint(self, delta: int):
        return await self.navigator.move_waypoint(delta)

    async def select_waypoint(self, index: int):
        return await self.navigator.select_waypoint(index)

    async def retry_journal_discovery(self):
        return await self.navigator.retry_journal_discovery()
