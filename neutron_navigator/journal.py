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


def _ordered(paths: Iterable[str]) -> list[str]:
    files = []
    for path in paths:
        try:
            files.append((os.stat(path).st_mtime_ns, path))
        except OSError:
            continue
    return [path for _, path in sorted(files)]


def _paths(directory: str) -> set[str]:
    return set(glob.glob(os.path.join(glob.escape(directory), "Journal.*.log")))


def journal_files(directory: str) -> list[str]:
    return _ordered(_paths(directory))


def latest_mtime(directory: str) -> int:
    files = journal_files(directory)
    try:
        return os.stat(files[-1]).st_mtime_ns if files else -1
    except OSError:
        return -1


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
    events = []
    found = set()
    # A session normally has LoadGame near the start of its first file.
    # Limit fallback for damaged journals and directories full of empty logs.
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
                    if kind == "LoadGame":
                        events.append(event)
                        return events[::-1]
                    keys = set()
                    if kind == "Loadout":
                        keys.add("ship")
                    if kind == "Cargo" and event.get("Vessel", "Ship") == "Ship":
                        keys.add("cargo")
                    if kind in ("Location", "FSDJump", "CarrierJump") and event.get("StarSystem"):
                        keys.add("location")
                    if kind in ("FuelScoop", "RefuelAll") or (kind in ("FSDJump", "CarrierJump", "Location", "Loadout") and "FuelLevel" in event):
                        keys.add("fuel")
                    if keys - found:
                        events.append(event)
                        found.update(keys)
                    if len(found) == 4:
                        return events[::-1]
        except OSError:
            continue
    return events[::-1]


class JournalMonitor:
    def __init__(self, directory: str, on_event: Callable[[dict], None], poll_seconds: float = 1.5):
        self.directory, self.on_event, self.poll_seconds = directory, on_event, poll_seconds
        self.active: Cursor | None = None
        self.known: set[str] = set()
        self.directory_stamp = None
        self.running = False

    def snapshot(self) -> list[dict]:
        self.directory_stamp = os.stat(self.directory).st_mtime_ns
        files = journal_files(self.directory)
        self.known = set(files)
        self.active = Cursor(files[-1]) if files else None
        return read_historical(self.directory, files, self.active)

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
                self.on_event(event)

    def _poll_once(self) -> None:
        try:
            stamp = os.stat(self.directory).st_mtime_ns
        except OSError:
            self.directory_stamp = None
            return
        if self.active:
            self._tail(self.active)
        if stamp == self.directory_stamp:
            return
        files = _paths(self.directory)
        for path in _ordered(files - self.known):
            try:
                if self.active and self.active.path in files and os.stat(path).st_mtime_ns < self.active.modified:
                    continue
            except OSError:
                continue
            self.active = Cursor(path)
            self._tail(self.active)
        self.known = files
        if self.active and self.active.path not in self.known:
            self.active = None
        self.directory_stamp = stamp

    async def run(self) -> None:
        self.running = True
        while self.running:
            await asyncio.to_thread(self._poll_once)
            await asyncio.sleep(self.poll_seconds)

    def stop(self) -> None:
        self.running = False
