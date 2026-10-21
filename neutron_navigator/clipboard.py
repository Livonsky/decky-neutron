from __future__ import annotations

import asyncio
import os
import pwd
import unicodedata
import signal
import shutil
from pathlib import Path


class ClipboardService:
    def __init__(self, user_home: str | None = None):
        home = Path(user_home or os.path.expanduser("~"))
        uid = home.stat().st_uid if home.exists() else os.getuid()
        user = pwd.getpwuid(uid)
        self.user_name = user.pw_name
        self.runtime_dir = f"/run/user/{uid}"
        self._gamescope_env = Path(self.runtime_dir) / "gamescope-environment"
        self._deck_xauthority = home / ".Xauthority"
        self.owners: set[asyncio.subprocess.Process] = set()
        self._reapers: set[asyncio.Task] = set()

    async def _reap(self, proc: asyncio.subprocess.Process) -> None:
        try:
            await proc.wait()
        finally:
            self.owners.discard(proc)

    def _desktop_environment(self, env: dict[str, str]) -> dict[str, str]:
        """Recover the Game Mode XWayland connection omitted by Decky's service env."""
        result = dict(env)
        result["XDG_RUNTIME_DIR"] = self.runtime_dir
        if not result.get("DISPLAY"):
            try:
                for line in self._gamescope_env.read_text(encoding="utf-8").splitlines():
                    if line.startswith("DISPLAY="):
                        result["DISPLAY"] = line.partition("=")[2].strip().strip('"')
                    elif line.startswith("XAUTHORITY=") and not result.get("XAUTHORITY"):
                        result["XAUTHORITY"] = line.partition("=")[2].strip().strip('"')
            except OSError:
                pass
        if not result.get("DISPLAY"):
            result["DISPLAY"] = ":0"
        if not result.get("XAUTHORITY") and self._deck_xauthority.is_file():
            result["XAUTHORITY"] = str(self._deck_xauthority)
        return result

    @staticmethod
    def _xclip_path() -> str | None:
        bundled = Path(__file__).resolve().parents[1] / "bin" / "xclip"
        if bundled.is_file():
            try:
                bundled.chmod(bundled.stat().st_mode | 0o111)
            except OSError:
                pass
            if os.access(bundled, os.X_OK):
                return str(bundled)
        return shutil.which("xclip")

    def _as_session_user(self, command: list[str], env: dict[str, str]) -> list[str]:
        if os.geteuid() == 0 and shutil.which("sudo"):
            assignments = [f"{key}={env[key]}" for key in ("DISPLAY", "XAUTHORITY", "XDG_RUNTIME_DIR", "WAYLAND_DISPLAY") if env.get(key)]
            return ["sudo", "-n", "-u", self.user_name, "--", "env", *assignments, *command]
        return command

    async def copy(self, text: str) -> tuple[bool, str]:
        if (not isinstance(text, str) or not 1 <= len(text.strip()) <= 128
                or any(unicodedata.category(char).startswith("C") for char in text)):
            return False, "System name contains unsupported characters."
        value = text.strip()
        env = self._desktop_environment(os.environ.copy())
        candidates = []
        if env.get("WAYLAND_DISPLAY") and shutil.which("wl-copy"):
            candidates.append(self._as_session_user(["wl-copy", "--type", "text/plain"], env))
        desktop_env = self._desktop_environment(env)
        xclip = self._xclip_path()
        if xclip:
            candidates.append(self._as_session_user([xclip, "-selection", "clipboard", "-in"], desktop_env))
        xsel = shutil.which("xsel")
        if desktop_env.get("DISPLAY") and xsel:
            candidates.append(self._as_session_user([xsel, "--clipboard", "--input"], desktop_env))
        if not candidates:
            return False, "No clipboard provider is available to Decky (wl-copy, bundled xclip, or xsel)."
        for args in candidates:
            try:
                proc = await asyncio.create_subprocess_exec(*args, stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE,
                    env=env if args[0] == "wl-copy" else desktop_env, start_new_session=True)
                assert proc.stdin is not None
                proc.stdin.write(value.encode("utf-8"))
                await proc.stdin.drain()
                proc.stdin.close()
                await proc.stdin.wait_closed()
                try:
                    await asyncio.wait_for(proc.wait(), timeout=0.25)
                except asyncio.TimeoutError:
                    # wl-copy/xclip remain alive while they own the selection; this is expected.
                    self.owners.add(proc)
                    reaper = asyncio.create_task(self._reap(proc))
                    self._reapers.add(reaper)
                    reaper.add_done_callback(self._reapers.discard)
                    return True, "Copied waypoint."
                if proc.returncode == 0:
                    return True, "Copied waypoint."
                detail = "clipboard process exited with status " + str(proc.returncode)
            except (OSError, asyncio.TimeoutError) as e:
                detail = str(e)
        return False, "Clipboard write failed: " + (detail or "no clipboard provider accepted the text")

    async def close(self) -> None:
        owners = tuple(self.owners)
        for proc in owners:
            if proc.returncode is None:
                try:
                    os.killpg(proc.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                except OSError:
                    proc.terminate()
        if owners:
            await asyncio.gather(*(p.wait() for p in owners), return_exceptions=True)
        if self._reapers:
            await asyncio.gather(*tuple(self._reapers), return_exceptions=True)
        self.owners.clear()
