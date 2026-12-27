from __future__ import annotations

import asyncio
import glob
import json
import os
import re
import time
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
            with open(config, encoding="utf-8", errors="ignore") as config_file:
                content = config_file.read()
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


def _session_key(path: str) -> tuple[str, int]:
    # Elite uses both Journal.YYMMDDhhmmss.NN and Journal.YYYY-MM-DDThhmmss.NN.
    # Copying an archive changes mtime but not its session date or part number.
    match = re.fullmatch(r"Journal\.(\d{4}-\d{2}-\d{2}T\d{6}|\d{12})\.(\d+)\.log",
                         os.path.basename(path))
    if match:
        stamp, part = match.groups()
        return ("20" + stamp if len(stamp) == 12 else re.sub(r"\D", "", stamp), int(part))
    return ("", 0)


def _ordered(paths: Iterable[str]) -> list[str]:
    return sorted(paths, key=lambda path: (_session_key(path), path))


def _timestamp(event: dict) -> str:
    stamp = event.get("timestamp")
    return stamp if isinstance(stamp, str) else ""


def _paths(directory: str) -> set[str]:
    return set(glob.glob(os.path.join(glob.escape(directory), "Journal.*.log")))


def journal_files(directory: str) -> list[str]:
    return _ordered(_paths(directory))


def latest_session(directory: str) -> tuple[str, int]:
    return max(map(_session_key, _paths(directory)), default=("", -1))


@dataclass
class Cursor:
    path: str
    offset: int = 0
    partial: bytes = b""
    inode: int = 0
    modified: int = 0
    tail: bytes = b""


def _reverse_lines(stream, end: int):
    """Read a fixed snapshot backwards without loading an entire travel history."""
    suffix = b""
    while end:
        start = max(0, end - 65536)
        stream.seek(start)
        lines = (stream.read(end - start) + suffix).split(b"\n")
        suffix = lines[0]
        yield from reversed(lines[1:])
        end = start
    yield suffix


def _record(raw: bytes) -> dict | None:
    try:
        event = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        return None
    return event if isinstance(event, dict) else None


def read_historical(directory: str, files: list[str] | None = None, cursor: Cursor | None = None) -> list[dict]:
    # The list is newest first. Preserve event order, including refuelling
    # relative to arrival. A ship boundary makes earlier fuel readings unsafe.
    events: list[dict] = []
    found: set[str] = set()
    ship_id = None
    boundary = False
    pending: dict | None = None

    def finish() -> list[dict]:
        if pending is not None:
            pending.pop("FuelLevel", None)
            if pending.get("event") in ("FuelScoop", "RefuelAll"):
                events.remove(pending)
        return events[::-1]

    recent = files if files is not None else journal_files(directory)
    for path in reversed(recent[-8:]):
        try:
            with open(path, "rb") as stream:
                info = os.fstat(stream.fileno())
                lines = _reverse_lines(stream, info.st_size)
                partial = next(lines)
                if cursor and path == cursor.path:
                    cursor.offset, cursor.partial = info.st_size, partial
                    cursor.inode, cursor.modified = info.st_ino, info.st_mtime_ns
                    stream.seek(max(0, info.st_size - 128))
                    cursor.tail = stream.read(min(128, info.st_size))
                for raw in lines:
                    event = _record(raw)
                    if not event:
                        continue
                    kind = event.get("event")
                    if kind in ("ShipyardSwap", "ShipyardNew", "ShipyardBuy"):
                        boundary = True
                    if kind in ("LoadGame", "Loadout") and "ship" in found:
                        if ship_id is None or event.get("ShipID") != ship_id:
                            boundary = True
                        if pending and not boundary:
                            found.add("fuel")
                            pending = None
                    if kind == "LoadGame":
                        if boundary:
                            event.pop("FuelLevel", None)
                        events.append(event)
                        return finish()
                    keys = set()
                    if kind == "Loadout" and "ship" not in found and not boundary:
                        ship_id = event.get("ShipID")
                        keys.add("ship")
                    if kind == "Cargo" and event.get("Vessel", "Ship") == "Ship" and not boundary:
                        keys.add("cargo")
                    if kind in ("Location", "FSDJump", "CarrierJump") and event.get("StarSystem"):
                        keys.add("location")
                    if kind == "RefuelPartial" and "location" not in found and not boundary:
                        keys.add("refuel")
                    reading = kind in ("FuelScoop", "RefuelAll") or (
                        kind in ("FSDJump", "CarrierJump", "Location", "Loadout") and "FuelLevel" in event)
                    if reading:
                        if boundary or "fuel" in found or pending is not None:
                            event.pop("FuelLevel", None)
                        elif "ship" in found and kind != "Loadout":
                            pending = event
                            keys.add("pending")
                        else:
                            keys.add("fuel")
                    if keys - found:
                        events.append(event)
                        found.update(keys)
                    if "location" in found and (boundary or {"ship", "cargo", "fuel"} <= found):
                        return finish()
        except OSError:
            continue
    return finish()


class JournalMonitor:
    def __init__(self, directory: str, on_event: Callable[[dict], None], poll_seconds: float = 1.5):
        self.directory, self.on_event, self.poll_seconds = directory, on_event, poll_seconds
        self.active: Cursor | None = None
        self._last_stamp = ""
        self._rescan_at = 0.0
        self._previous: Cursor | None = None
        self._highest: tuple[tuple[str, int], str] | None = None
        self.directory_stamp = None
        self.running = False

    def snapshot(self) -> list[dict]:
        self.directory_stamp = os.stat(self.directory).st_mtime_ns
        files = journal_files(self.directory)
        self.active = Cursor(files[-1]) if files else None
        if self.active:
            self._highest = (_session_key(self.active.path), self.active.path)
        history = read_historical(self.directory, files, self.active)
        self._last_stamp = max(map(_timestamp, history), default="")
        self._rescan_at = time.monotonic() + 30
        return history

    def _tail(self, cursor: Cursor) -> None:
        try:
            info = os.stat(cursor.path)
            if (info.st_ino, info.st_size, info.st_mtime_ns) == (cursor.inode, cursor.offset, cursor.modified):
                return
            with open(cursor.path, "rb") as stream:
                info = os.fstat(stream.fileno())
                stream.seek(max(0, cursor.offset - len(cursor.tail)))
                if (info.st_ino != cursor.inode or info.st_size < cursor.offset
                        or stream.read(len(cursor.tail)) != cursor.tail):
                    cursor.offset, cursor.partial, cursor.tail = 0, b"", b""
                stream.seek(cursor.offset)
                chunk = stream.read(max(0, info.st_size - cursor.offset))
                cursor.tail = (cursor.tail + chunk)[-128:]
                cursor.offset = stream.tell()
                cursor.inode, cursor.modified = info.st_ino, info.st_mtime_ns
        except OSError:
            return
        lines = (cursor.partial + chunk).split(b"\n")
        cursor.partial = lines.pop()
        for raw in lines:
            event = _record(raw)
            if event:
                stamp = _timestamp(event)
                if stamp and stamp < self._last_stamp:
                    continue
                self._last_stamp = stamp or self._last_stamp
                self.on_event(event)

    def _poll_once(self) -> None:
        try:
            stamp = os.stat(self.directory).st_mtime_ns
        except OSError:
            self.directory_stamp = None
            return
        if self.active:
            self._tail(self.active)
        now = time.monotonic()
        if stamp == self.directory_stamp and now < self._rescan_at:
            return
        self._rescan_at = now + 30
        self.directory_stamp = stamp
        files = journal_files(self.directory)
        if not files:
            if self.active:
                self._previous = self.active
            self.active = None
            return
        # Only follow later sessions or parts. Never replay a restored log
        # just because the previous active file was deleted.
        current = self.active
        if current and current.path not in files:
            self.active = None
        for path in files:
            key = (_session_key(path), path)
            if self._highest and key <= self._highest:
                continue
            if not _session_key(path)[0] and _session_key(files[-1])[0]:
                continue
            self._highest = key
            self._previous = self.active
            self.active = Cursor(path)
            self._tail(self.active)
        if self.active is None or self.active.path != files[-1]:
            path = files[-1]
            if self._previous and self._previous.path == path:
                self.active, self._previous = self._previous, self.active
                self._tail(self.active)
            else:
                self.active = Cursor(path)
                read_historical(self.directory, [path], self.active)

    async def run(self) -> None:
        self.running = True
        while self.running:
            await asyncio.to_thread(self._poll_once)
            await asyncio.sleep(self.poll_seconds)

    def stop(self) -> None:
        self.running = False
