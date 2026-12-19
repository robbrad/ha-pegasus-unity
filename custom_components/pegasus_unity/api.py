"""Client for the REST API of Pegasus Astro's Unity server. Knows nothing about Home Assistant or about devices.

Unity documents the API itself: open http://<computer>:32000/docs/index.html, or Unity → Configuration → Api Docs.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import aiohttp

TIMEOUT = aiohttp.ClientTimeout(total=10)
CONFIRM_TRIES = 10
CONFIRM_PAUSE = 0.5

type Message = Mapping[str, Any]
"""The "message" part of a driver's answer."""


class UnityError(Exception):
    """The server or the device refused, or answered something unexpected."""


class UnityConnectionError(UnityError):
    """The Unity server could not be reached."""


class UnityTimeoutError(UnityConnectionError):
    """No answer in time. The server may be fine, and only the device that it asks hang."""


class UnityNotConfirmedError(UnityError):
    """A command was accepted, but the device never reported the new state."""


@dataclass(frozen=True, slots=True)
class Device:
    """A device known to the Unity server."""

    key: str  # the server's own key, needed for every call
    serial: str  # reported by the device, stays the same when the server's database is reset
    driver: str  # the server's name for the kind of device, part of every path, e.g. "PPBAdvance"
    model: str  # the server's long name, e.g. "Pocket PowerBox Advance"
    name: str  # the name given in Unity, if any
    firmware: str | None
    revision: str | None


@dataclass(frozen=True, slots=True)
class Command:
    """A request that changes something. Unity wants a particular method for each path."""

    method: str
    path: str


def parse_uptime(text: object) -> timedelta | None:
    """Parse .NET's [days.]hh:mm:ss[.fraction]."""
    match = re.fullmatch(r"(?:(\d+)\.)?(\d+):(\d+):(\d+)(?:\.\d+)?", str(text))
    if not match:
        return None
    days, hours, minutes, seconds = (int(part or 0) for part in match.groups())
    return timedelta(days=days, hours=hours, minutes=minutes, seconds=seconds)


def is_on(switch: Message) -> bool:
    """Read Unity's {"state": "ON"|"OFF"}."""
    state = str(switch["state"]).upper()
    if state not in ("ON", "OFF"):
        raise ValueError(f"unknown switch state {state!r}")
    return state == "ON"


class UnityClient:
    """Talks to one Unity server."""

    def __init__(self, session: aiohttp.ClientSession, host: str, port: int) -> None:
        """Use session for a server at host and port."""
        self._session = session
        self.url = f"http://{f'[{host}]' if ':' in host else host}:{port}"
        self._locks: dict[str, asyncio.Lock] = {}

    async def _call(self, method: str, path: str, key: str | None = None) -> Any:
        params = {"DriverUniqueKey": key} if key else None
        try:
            async with self._session.request(method, self.url + path, params=params, timeout=TIMEOUT) as response:
                text = await response.text()
                status = response.status
        except TimeoutError as error:
            raise UnityTimeoutError(f"no answer from {self.url}{path} in time") from error
        except (aiohttp.ClientError, UnicodeDecodeError) as error:
            raise UnityConnectionError(f"no answer from {self.url}: {type(error).__name__} {error}".strip()) from error
        try:
            answer = json.loads(text) if text else {}
        except ValueError as error:
            raise UnityError(f"{path}: the answer is not JSON (HTTP {status})") from error
        if not isinstance(answer, dict):
            raise UnityError(f"{path}: unexpected answer (HTTP {status})")
        if status >= 400 or str(answer.get("status", "success")).lower() != "success":
            reason = answer.get("message") or answer.get("Message") or "no reason given"
            raise UnityError(f"{path}: {reason} (HTTP {status})")
        return answer.get("data")

    async def _driver(self, method: str, device: Device, path: str) -> Message:
        data = await self._call(method, f"/Driver/{device.driver}/{path}", device.key)
        message = data.get("message") if isinstance(data, dict) else None
        return message if isinstance(message, dict) else {}

    async def get_devices(self, drivers: Iterable[str]) -> list[Device]:
        """List the connected devices whose driver is one of drivers."""
        wanted = set(drivers)
        listed = await self._call("GET", "/Server/DeviceManager/Connected")
        try:
            found = [item for item in listed or [] if item["name"] in wanted]
            return [
                Device(
                    key=item["uniqueKey"],
                    serial=item["deviceID"],
                    driver=item["name"],
                    model=item.get("fullName") or item["name"],
                    name=await self._profile_name(item["uniqueKey"]) or "",
                    firmware=item.get("firmware"),
                    revision=item.get("revision"),
                )
                for item in found
            ]
        except (KeyError, TypeError) as error:
            raise UnityError(f"could not understand the list of devices: {error!r}") from error

    async def _profile_name(self, key: str) -> str | None:
        try:
            name = await self._call("GET", f"/Server/DeviceManager/Device/{key}/ProfileName")
        except UnityConnectionError:
            raise
        except UnityError:
            return None
        return name.strip() or None if isinstance(name, str) else None

    async def start_driver(self, device: Device) -> None:
        """Start the server's driver for device, as the Unity window does. Does not change the device."""
        await self._driver("OPTIONS", device, "Start")

    async def read(self, device: Device, path: str) -> Message:
        """Read one path of the device's driver, e.g. "Report"."""
        return await self._driver("GET", device, path)

    async def command(
        self, device: Device, command: Command, done: Callable[[], Awaitable[bool]] | None = None
    ) -> None:
        """Send command once, then wait until done() says that the device itself reports the result.

        Without done, the command counts as soon as Unity accepts it. Commands to one device never overlap.
        """
        async with self._locks.setdefault(device.serial, asyncio.Lock()):
            await self._driver(command.method, device, command.path)
            if done is None:
                return
            for _ in range(CONFIRM_TRIES):
                await asyncio.sleep(CONFIRM_PAUSE)
                try:
                    if await done():
                        return
                except (UnityError, KeyError, TypeError, ValueError, IndexError):
                    continue
            raise UnityNotConfirmedError(f"{device.name or device.serial} did not confirm it")
