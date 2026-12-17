"""Client for the REST API of Pegasus Astro's Unity server. Knows nothing about Home Assistant."""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import aiohttp

DRIVER = "PPBAdvance"
TIMEOUT = aiohttp.ClientTimeout(total=10)
CONFIRM_TRIES = 10
CONFIRM_PAUSE = 0.5
VOLTAGES = (3, 5, 8, 9, 12)
DEW_PORTS = (1, 2)


class UnityError(Exception):
    """The server or the box refused, or answered something unexpected."""


class UnityConnectionError(UnityError):
    """The Unity server could not be reached."""


class UnityNotConfirmedError(UnityError):
    """A command was accepted, but the box never reported the new state."""


@dataclass(frozen=True, slots=True)
class Box:
    """A power box known to the Unity server."""

    key: str  # the server's own key, needed for every call
    serial: str  # printed on the box, stays the same when the server's database is reset
    name: str
    firmware: str | None
    revision: str | None


@dataclass(frozen=True, slots=True)
class DewPort:
    """One dew heater output."""

    level: int
    current: float
    over_current: bool


@dataclass(frozen=True, slots=True)
class Report:
    """The readings the server collects from the box every second."""

    voltage: float
    current: float
    hub_current: float
    power: float
    temperature: float
    humidity: float
    dew_point: float
    over_current: bool
    average_current: float
    charge: float
    energy: float
    uptime: timedelta | None
    dew: dict[int, DewPort]
    hub_on: bool
    adjustable_on: bool
    usb_on: bool


@dataclass(frozen=True, slots=True)
class Settings:
    """Settings that are not part of the report."""

    auto_dew: bool
    aggressiveness: int
    voltage: int
    hub_boot: bool
    adjustable_boot: bool
    dew_boot: bool


def parse_uptime(text: object) -> timedelta | None:
    """Parse .NET's [days.]hh:mm:ss[.fraction]."""
    match = re.fullmatch(r"(?:(\d+)\.)?(\d+):(\d+):(\d+)(?:\.\d+)?", str(text))
    if not match:
        return None
    days, hours, minutes, seconds = (int(part or 0) for part in match.groups())
    return timedelta(days=days, hours=hours, minutes=minutes, seconds=seconds)


def _is_on(switch: dict[str, Any]) -> bool:
    state = str(switch["state"]).upper()
    if state not in ("ON", "OFF"):
        raise ValueError(f"unknown switch state {state!r}")
    return state == "ON"


def parse_report(message: dict[str, Any]) -> Report:
    """Turn the message of a /Report answer into a Report."""
    return Report(
        voltage=float(message["voltage"]),
        current=float(message["current"]),
        hub_current=float(message["quadCurrent"]),
        power=float(message["power"]),
        temperature=float(message["temperature"]),
        humidity=float(message["humidity"]),
        dew_point=float(message["dewPoint"]),
        over_current=bool(message["isOverCurrent"]),
        average_current=float(message["averageAmps"]),
        # The server calls these "per hour", but they are totals: Ah, and Ah times the present voltage.
        charge=float(message["ampsPerHour"]),
        energy=float(message["wattPerHour"]),
        uptime=parse_uptime(message.get("upTime")),
        dew={
            int(item["port"]["number"]): DewPort(
                level=int(item["port"]["power"]),
                current=float(item["current"]["value"]),
                over_current=bool(item["current"]["isOverCurrent"]),
            )
            for item in message["dewHubStatus"]["hub"]
        },
        hub_on=_is_on(message["powerHubStatus"]),
        adjustable_on=_is_on(message["powerVariablePortStatus"]),
        usb_on=_is_on(message["ppbA_DualUSB2Status"]),
    )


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
        except (aiohttp.ClientError, TimeoutError, UnicodeDecodeError) as error:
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

    async def _driver(self, method: str, box: Box, path: str) -> dict[str, Any]:
        data = await self._call(method, f"/Driver/{DRIVER}/{path}", box.key)
        message = data.get("message") if isinstance(data, dict) else None
        return message if isinstance(message, dict) else {}

    async def get_boxes(self) -> list[Box]:
        """List the connected Pocket Powerbox Advances."""
        devices = await self._call("GET", "/Server/DeviceManager/Connected")
        try:
            found = [device for device in devices or [] if device["name"] == DRIVER]
            return [
                Box(
                    key=device["uniqueKey"],
                    serial=device["deviceID"],
                    name=await self._profile_name(device["uniqueKey"]) or f"Powerbox {device['deviceID']}",
                    firmware=device.get("firmware"),
                    revision=device.get("revision"),
                )
                for device in found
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

    async def start_driver(self, box: Box) -> None:
        """Start the server's driver for box, as the Unity window does. Does not switch any output."""
        await self._driver("OPTIONS", box, "Start")

    async def get_report(self, box: Box) -> Report:
        """Read the latest readings."""
        message = await self._driver("GET", box, "Report")
        try:
            return parse_report(message)
        except (KeyError, TypeError, ValueError) as error:
            raise UnityError(f"could not understand the report of {box.serial}: {error!r}") from error

    async def get_settings(self, box: Box) -> Settings:
        """Read the settings, one after the other."""
        try:
            return Settings(
                auto_dew=await self._get_auto_dew(box),
                aggressiveness=await self._get_aggressiveness(box),
                voltage=await self._get_voltage(box),
                hub_boot=await self._get_boot(box, "Power/Hub"),
                adjustable_boot=await self._get_boot(box, "Power/Variable"),
                dew_boot=await self._get_boot(box, "Dew/Hub"),
            )
        except (KeyError, TypeError, ValueError) as error:
            raise UnityError(f"could not understand the settings of {box.serial}: {error!r}") from error

    async def _get_auto_dew(self, box: Box) -> bool:
        return _is_on((await self._driver("GET", box, "Dew/Auto"))["switch"])

    async def _get_aggressiveness(self, box: Box) -> int:
        return int((await self._driver("GET", box, "Dew/Auto/Aggressiveness"))["level"])

    async def _get_voltage(self, box: Box) -> int:
        # JSON inside JSON: {"root": {"PowerVariablePortState": "{\"Voltage\":12, ...}"}}
        root = (await self._driver("GET", box, "Power/Variable"))["root"]
        return int(json.loads(root["PowerVariablePortState"])["Voltage"])

    async def _get_boot(self, box: Box, output: str) -> bool:
        message = await self._driver("GET", box, f"{output}/Bootstrap")
        # The dew outputs answer with "state", the others with "switch".
        return _is_on(message["switch"] if "switch" in message else message["state"])

    async def _command(
        self, method: str, box: Box, path: str, done: Callable[[], Awaitable[bool]] | None = None
    ) -> None:
        """Send one command, once, and wait until the box itself reports the result."""
        async with self._locks.setdefault(box.serial, asyncio.Lock()):
            await self._driver(method, box, path)
            if done is None:
                return
            for _ in range(CONFIRM_TRIES):
                await asyncio.sleep(CONFIRM_PAUSE)
                try:
                    if await done():
                        return
                except (UnityError, KeyError, TypeError, ValueError):
                    continue
            raise UnityNotConfirmedError(f"{box.name} did not confirm it")

    async def _switch(self, box: Box, path: str, *, on: bool, field: str) -> None:
        async def done() -> bool:
            return getattr(await self.get_report(box), field) is on

        await self._command("PUT", box, f"{path}/{'On' if on else 'Off'}", done)

    async def set_hub(self, box: Box, *, on: bool) -> None:
        """Switch the four 12 V outputs, which work together."""
        await self._switch(box, "Power/Hub", on=on, field="hub_on")

    async def set_adjustable(self, box: Box, *, on: bool) -> None:
        """Switch the adjustable output."""
        await self._switch(box, "Power/Variable", on=on, field="adjustable_on")

    async def set_usb(self, box: Box, *, on: bool) -> None:
        """Switch the two USB 2 ports."""
        await self._switch(box, "DualUSB2", on=on, field="usb_on")

    async def set_voltage(self, box: Box, voltage: int) -> None:
        """Set the voltage of the adjustable output."""
        if voltage not in VOLTAGES:
            raise ValueError(f"{voltage} V is not possible")

        async def done() -> bool:
            return await self._get_voltage(box) == voltage

        await self._command("POST", box, f"Power/Variable/{voltage}", done)

    async def set_dew_level(self, box: Box, port: int, level: int) -> None:
        """Set a dew heater to 0-100 %."""
        if port not in DEW_PORTS or not 0 <= level <= 100:
            raise ValueError(f"dew heater {port} cannot be set to {level} %")

        async def done() -> bool:
            # The box may work in coarser steps than whole percents.
            return abs((await self.get_report(box)).dew[port].level - level) <= 1

        await self._command("PUT", box, f"Dew/{port}/{level}", done)

    async def set_auto_dew(self, box: Box, *, on: bool) -> None:
        """Switch automatic dew control, which works for both heaters together."""

        async def done() -> bool:
            return await self._get_auto_dew(box) is on

        await self._command("POST", box, f"Dew/Auto/{'On' if on else 'Off'}", done)

    async def set_aggressiveness(self, box: Box, level: int) -> None:
        """Set how strongly automatic dew control reacts."""
        if not 1 <= level <= 10:
            raise ValueError(f"aggressiveness {level} is not possible")

        async def done() -> bool:
            return await self._get_aggressiveness(box) == level

        await self._command("POST", box, f"Dew/Auto/Aggressiveness/{level}", done)

    async def set_boot(self, box: Box, output: str, *, on: bool) -> None:
        """Choose whether an output comes on when the box gets power. Changes nothing right now."""

        async def done() -> bool:
            return await self._get_boot(box, output) is on

        await self._command("POST", box, f"{output}/Bootstrap/{'On' if on else 'Off'}", done)

    async def set_led(self, box: Box, *, on: bool) -> None:
        """Switch the box's light. Its state cannot be read."""
        await self._command("POST", box, f"Led/{'On' if on else 'Off'}")

    async def reboot(self, box: Box) -> None:
        """Restart the box."""
        await self._command("PUT", box, "Reboot")
