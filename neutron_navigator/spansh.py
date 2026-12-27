from __future__ import annotations

import asyncio
import json
import os
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import random
from typing import Any, Callable

from .settings import ALGORITHMS
from .waypoints import normalize_jumps, valid_name

API = "https://spansh.co.uk/api"


class SpanshError(RuntimeError):
    pass


class SpanshClient:
    def __init__(self, http_timeout: float = 15, poll_interval: float = 2.5, max_wait: float = 900,
                 request: Callable | None = None):
        self.http_timeout, self.poll_interval, self.max_wait = http_timeout, poll_interval, max_wait
        self._request = request or self._http
        self._task: asyncio.Task | None = None

    async def suggest(self, query: str) -> list[str]:
        if not isinstance(query, str):
            return []
        query = query.strip()
        if not 3 <= len(query) <= 128 or not query.isprintable():
            return []
        url = f"{API}/systems/field_values/system_names?" + urllib.parse.urlencode({"q": query})
        try:
            status, body = await asyncio.to_thread(self._request, "GET", url, None, 4)
            if status != 200:
                return []
            result = json.loads(body)
        except (OSError, ValueError):
            return []
        names = result.get("values") if isinstance(result, dict) else None
        if not isinstance(names, list):
            return []
        return list(dict.fromkeys(n.strip() for n in names if valid_name(n)))[:5]

    @staticmethod
    def waypoint_list(jumps: list[dict], origin: str) -> list[dict]:
        """Spansh includes the source as the first system on multi-jump routes."""
        result = []
        previous = None
        for index, jump in enumerate(jumps):
            if index == 0 and str(jump.get("name", "")).casefold().strip() == origin.casefold().strip():
                previous = jump
                continue
            result.append({**jump, "boosted": bool(previous["has_neutron"]) if previous and "has_neutron" in previous else None})
            previous = jump
        return result

    @staticmethod
    def _http(method: str, url: str, data: bytes | None, timeout: float) -> tuple[int, bytes]:
        req = urllib.request.Request(url, data=data, method=method, headers={"User-Agent": "NeutronNavigator/0.1"})
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=SpanshClient._ssl_context()) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    @staticmethod
    def _ssl_context() -> ssl.SSLContext:
        """Use verified TLS, recovering when embedded Python has no default CA bundle."""
        try:
            context = ssl.create_default_context()
            if context.cert_store_stats().get("x509_ca", 0) > 0:
                return context
        except (OSError, ssl.SSLError):
            pass

        paths = ssl.get_default_verify_paths()
        candidates = [
            os.environ.get("SSL_CERT_FILE"),
            paths.cafile,
            "/etc/ssl/certs/ca-certificates.crt",  # SteamOS / Debian
            "/etc/ssl/cert.pem",                  # OpenSSL / macOS style
            "/etc/pki/tls/certs/ca-bundle.crt",   # Fedora / RHEL
            "/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem",
        ]
        tried: set[str] = set()
        for cafile in candidates:
            if not cafile or cafile in tried:
                continue
            tried.add(cafile)
            if not os.path.isfile(cafile):
                continue
            try:
                context = ssl.create_default_context(cafile=cafile)
                if context.cert_store_stats().get("x509_ca", 0) > 0:
                    return context
            except (OSError, ssl.SSLError):
                continue
        raise SpanshError(
            "Decky's Python could not find a trusted CA certificate bundle. "
            "Update/reinstall SteamOS certificate authorities and check the Deck's date and time."
        )

    @staticmethod
    def _network_error(error: BaseException) -> str:
        reason = error.reason if isinstance(error, urllib.error.URLError) else error
        if isinstance(reason, ssl.SSLCertVerificationError):
            return (
                "Spansh TLS certificate verification failed. Check the Steam Deck's date and time "
                "and update SteamOS trusted certificates. Certificate verification remains enabled. "
                f"Details: {reason}"
            )
        return f"Could not reach Spansh: {reason}"

    async def _json(self, method: str, url: str, data: bytes | None = None) -> tuple[int, dict]:
        for attempt in range(3):
            try:
                status, body = await asyncio.wait_for(asyncio.to_thread(self._request, method, url, data, self.http_timeout), self.http_timeout + 1)
            except urllib.error.URLError as e:
                if attempt == 2: raise SpanshError(self._network_error(e)) from e
                await asyncio.sleep((2 ** attempt) + random.random() * 0.25)
                continue
            except (OSError, ssl.SSLError, asyncio.TimeoutError) as e:
                if attempt == 2: raise SpanshError(self._network_error(e)) from e
                await asyncio.sleep((2 ** attempt) + random.random() * 0.25)
                continue
            if status == 429 or status >= 500:
                if attempt == 2: raise SpanshError(f"Spansh is temporarily unavailable (HTTP {status}).")
                await asyncio.sleep((2 ** attempt) + random.random() * 0.25)
                continue
            try:
                payload = json.loads(body)
            except (ValueError, TypeError):
                raise SpanshError(f"Spansh returned invalid JSON (HTTP {status}).")
            if not isinstance(payload, dict): raise SpanshError("Spansh returned an unexpected response.")
            return status, payload
        raise SpanshError("Spansh request failed after retries.")

    @staticmethod
    def form_data(origin: str, destination: str, ship: dict[str, Any], neutron: bool,
                  algorithm: str = "beam", fuel_reserve: float = 0) -> bytes:
        if not valid_name(origin) or not valid_name(destination):
            raise SpanshError("Enter an origin and destination.")
        required = ("base_mass", "tank_size", "internal_tank_size", "fuel_power", "fuel_multiplier", "max_fuel_per_jump", "optimal_mass")
        missing = [key for key in required if ship.get(key) is None]
        if missing:
            raise SpanshError("Ship data is incomplete: " + ", ".join(missing))
        if algorithm not in ALGORITHMS:
            raise SpanshError("Unsupported routing algorithm.")
        if not 0 <= fuel_reserve < ship["tank_size"]:
            raise SpanshError("Fuel reserve must be smaller than your main tank. Check Advanced settings.")
        # Spansh treats the nonempty string "false" as true in form data.
        # Its Galaxy Plotter accepts 0/1 for these switches.
        values = {
            "source": origin.strip(), "destination": destination.strip(), "base_mass": ship["base_mass"],
            "cargo": ship.get("cargo", 0), "tank_size": ship["tank_size"], "internal_tank_size": ship["internal_tank_size"],
            "fuel_power": ship["fuel_power"], "fuel_multiplier": ship["fuel_multiplier"],
            "max_fuel_per_jump": ship["max_fuel_per_jump"], "optimal_mass": ship["optimal_mass"],
            "range_boost": ship.get("range_boost", 0), "supercharge_multiplier": ship.get("neutron_multiplier", 4) if neutron else 1,
            "injection_multiplier": 1.0, "use_supercharge": int(neutron), "is_supercharged": 0,
            "use_injections": 0, "exclude_secondary": 0, "refuel_every_scoopable": 1,
            "reserve_size": fuel_reserve, "algorithm": algorithm, "max_time": 60,
        }
        return urllib.parse.urlencode(values).encode()

    async def calculate(self, origin: str, destination: str, ship: dict, neutron: bool, on_state: Callable[[str], None] | None = None, on_job: Callable[[str], None] | None = None,
                        algorithm: str = "beam", fuel_reserve: float = 0) -> dict:
        if self._task and not self._task.done():
            raise SpanshError("A route calculation is already in progress.")
        async def run():
            if on_state: on_state("submitting")
            status, payload = await self._json("POST", f"{API}/generic/route", self.form_data(origin, destination, ship, neutron, algorithm, fuel_reserve))
            if status != 202 or not isinstance(payload.get("job"), str):
                raise SpanshError(str(payload.get("error") or f"Spansh rejected the route (HTTP {status})."))
            job = payload["job"]
            if on_job: on_job(job)
            if on_state: on_state("queued")
            deadline = time.monotonic() + self.max_wait
            while time.monotonic() < deadline:
                await asyncio.sleep(self.poll_interval)
                status, result = await self._json("GET", f"{API}/results/{urllib.parse.quote(job, safe='')}")
                if status >= 400:
                    raise SpanshError(str(result.get("error") or result.get("message") or f"Spansh job request failed (HTTP {status})."))
                state = str(result.get("state", "")).lower()
                api_status = str(result.get("status", "")).lower()
                if state == "completed" and api_status == "ok":
                    # Only reject an explicit contradiction. Older responses
                    # may omit the parameters entirely.
                    params = result.get("parameters")
                    if isinstance(params, dict) and params.get("is_supercharged") in (True, "1", "true"):
                        raise SpanshError("Spansh assumed a pre-charged FSD. Please recalculate the route.")
                    route = result.get("result")
                    jumps = route.get("jumps") if isinstance(route, dict) else None
                    if not isinstance(jumps, list) or not jumps:
                        raise SpanshError("Spansh completed the job without a route.")
                    if not normalize_jumps(jumps):
                        raise SpanshError("Spansh returned an invalid waypoint.")
                    return {"job": job, "jumps": jumps, "source": origin, "destination": destination, "ship_signature": ship["signature"], "created_at": time.time()}
                if api_status in ("error", "failed") or state in ("failed", "error"):
                    raise SpanshError(str(result.get("message") or result.get("error") or "Spansh route calculation failed."))
                if state not in ("queued", "started", "running", "processing", ""):
                    raise SpanshError(f"Unexpected Spansh job state: {state}")
                if on_state: on_state("calculating")
            raise SpanshError("Spansh calculation timed out. Try again.")
        self._task = asyncio.create_task(run())
        try:
            return await self._task
        finally:
            self._task = None

    async def cancel(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()
            try: await self._task
            except asyncio.CancelledError: pass
            self._task = None
