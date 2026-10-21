from __future__ import annotations

import asyncio
import glob
import json
import os
import re
from dataclasses import dataclass
from typing import Callable, Iterable

JOURNAL_DIR = "Saved Games/Frontier Developments/Elite Dangerous"


def _steam_roots(home: str) -> list[str]:
    return [os.path.join(home, ".local/share/Steam"), os.path.join(home, ".steam/steam"),
            os.path.join(home, ".var/app/com.valvesoftware.Steam/.local/share/Steam")]


def _library_paths(roots: Iterable[str], extras: Iterable[str]) -> list[str]:
    found = list(extras)
    for root in roots:
        found.append(root)
        config = os.path.join(root, "steamapps/libraryfolders.vdf")
        try:
            content = open(config, encoding="utf-8", errors="ignore").read()
        except OSError:
            continue
        # VDF string path values; accommodates both older and newer libraryfolders formats.
        for path in re.findall(r'"path"\s*"([^"]+)"', content):
            found.append(path.replace("\\\\", "\\"))
        for path in re.findall(r'"\d+"\s*"([^"]*/steamapps)"', content):
            found.append(os.path.dirname(path))
    unique = []
    for path in found:
        norm = os.path.realpath(os.path.expanduser(path))
        if norm not in unique:
            unique.append(norm)
    return unique


def discover_journal_dirs(home: str | None = None, extra_libraries: Iterable[str] = (), override: str = "") -> list[str]:
    """Discover journals through known Steam libraries/Proton prefixes only."""
    if override:
        return [os.path.realpath(os.path.expanduser(override))] if os.path.isdir(os.path.expanduser(override)) else []
    home = home or os.path.expanduser("~")
    result: list[str] = []
    for library in _library_paths(_steam_roots(home), extra_libraries):
        prefixes = os.path.join(library, "steamapps/compatdata/*/pfx/drive_c/users/*")
        for user_dir in glob.glob(prefixes):
            candidate = os.path.join(user_dir, JOURNAL_DIR)
            if os.path.isdir(candidate) and candidate not in result:
                result.append(candidate)
    return result


def journal_files(directory: str) -> list[str]:
    return sorted(glob.glob(os.path.join(directory, "Journal.*.log")), key=lambda p: os.path.getmtime(p))


def read_historical(directory: str) -> list[dict]:
    events = []
    for path in journal_files(directory):
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                for line in f:
                    try:
                        record = json.loads(line)
                        if isinstance(record, dict) and record.get("event") in {"LoadGame", "Location", "FSDJump", "CarrierJump", "Loadout", "Cargo", "FuelScoop", "RefuelAll"}:
                            events.append(record)
                    except ValueError:
                        continue
        except OSError:
            continue
    events.sort(key=lambda e: str(e.get("timestamp", "")))
    return events


@dataclass
class Cursor:
    path: str
    offset: int = 0
    partial: bytes = b""


class JournalMonitor:
    def __init__(self, directory: str, on_event: Callable[[dict], None], poll_seconds: float = 1.5):
        self.directory, self.on_event, self.poll_seconds = directory, on_event, poll_seconds
        self.cursors: dict[str, Cursor] = {}
        self.seen: set[tuple[str, str]] = set()
        self.running = False

    def _poll_once(self) -> None:
        for path in journal_files(self.directory):
            cursor = self.cursors.setdefault(path, Cursor(path))
            try:
                size = os.path.getsize(path)
                if size < cursor.offset:
                    cursor.offset, cursor.partial = 0, b""
                with open(path, "rb") as f:
                    f.seek(cursor.offset)
                    chunk = f.read()
                    cursor.offset = f.tell()
            except OSError:
                continue
            lines = (cursor.partial + chunk).split(b"\n")
            cursor.partial = lines.pop()
            for raw in lines:
                try:
                    event = json.loads(raw.decode("utf-8"))
                except (ValueError, UnicodeDecodeError):
                    continue
                if not isinstance(event, dict):
                    continue
                key = (path, str(event.get("timestamp", "")) + ":" + str(event.get("event", "")) + ":" + str(event.get("SystemAddress", event.get("StarSystem", ""))))
                if key in self.seen:
                    continue
                self.seen.add(key)
                if len(self.seen) > 4096:
                    self.seen = set(list(self.seen)[-2048:])
                self.on_event(event)

    async def run(self) -> None:
        self.running = True
        while self.running:
            await asyncio.to_thread(self._poll_once)
            await asyncio.sleep(self.poll_seconds)

    def stop(self) -> None:
        self.running = False
