"""Polls the Unity server for every supported device."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from time import monotonic

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import Device, Message, UnityClient, UnityConnectionError, UnityError, UnityTimeoutError
from .const import DOMAIN, DRIVER_START_INTERVAL, SCAN_INTERVAL, SETTINGS_INTERVAL
from .devices import BY_DRIVER
from .devices.base import DeviceSpec

_LOGGER = logging.getLogger(__name__)

type UnityConfigEntry = ConfigEntry[UnityCoordinator]


@dataclass(frozen=True, slots=True)
class DeviceState:
    """Everything known about a device: the answer of every path that could be read."""

    device: Device
    readings: dict[str, Message]

    @property
    def spec(self) -> DeviceSpec:
        """What the integration knows about this kind of device."""
        return BY_DRIVER[self.device.driver]


class UnityCoordinator(DataUpdateCoordinator[dict[str, DeviceState]]):
    """Holds the devices that answer, by serial number."""

    config_entry: UnityConfigEntry

    def __init__(self, hass: HomeAssistant, entry: UnityConfigEntry, client: UnityClient) -> None:
        """Poll client."""
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=SCAN_INTERVAL)
        self.client = client
        self._slow: dict[str, tuple[float, dict[str, Message]]] = {}
        self._forgets: dict[str, int] = {}  # how often forget_settings was called, by serial number
        self._driver_started: dict[str, float] = {}
        self._silent: set[str] = set()
        self._told_experimental: set[str] = set()

    async def _async_update_data(self) -> dict[str, DeviceState]:
        try:
            devices = await self.client.get_devices(BY_DRIVER)
            states = [await self._read(device) for device in devices]
        except UnityError as error:
            raise UpdateFailed(str(error)) from error
        return {state.device.serial: state for state in states if state}

    async def _read(self, device: Device) -> DeviceState | None:
        """Read one device. Trouble with one device must not take the others down."""
        spec = BY_DRIVER[device.driver]
        try:
            report = await self.client.read(device, spec.report)
        except UnityTimeoutError as error:
            # Its driver is not started: that would hang as well, and keep the other devices waiting.
            if device.serial not in self._silent:
                self._silent.add(device.serial)
                _LOGGER.warning("%s gives no readings: %s", _name(device), error)
            return None
        except UnityConnectionError:
            raise
        except UnityError as error:
            if device.serial not in self._silent:
                self._silent.add(device.serial)
                _LOGGER.warning("%s gives no readings, starting its driver in Unity: %s", _name(device), error)
            await self._start_driver(device)
            return None
        if device.serial in self._silent:
            self._silent.discard(device.serial)
            _LOGGER.info("%s gives readings again", _name(device))
        if spec.experimental and device.serial not in self._told_experimental:
            self._told_experimental.add(device.serial)
            _LOGGER.warning(
                "Support for the %s is experimental: it was built from Unity's documentation and has not been tried "
                "on a real one. Please report what works and what does not.",
                spec.model,
            )
        readings = {spec.report: report, **await self._read_paths(device, spec.fast)}
        readings.update(await self._read_slow(device, spec))
        return DeviceState(device, readings)

    async def _read_paths(self, device: Device, paths: tuple[str, ...]) -> dict[str, Message]:
        """Read paths one after the other, leaving out those that fail, and the rest once one gets no answer."""
        readings: dict[str, Message] = {}
        for path in paths:
            try:
                readings[path] = await self.client.read(device, path)
            except UnityTimeoutError as error:
                _LOGGER.debug("Stopped reading %s at %s: %s", _name(device), path, error)
                break
            except UnityConnectionError:
                raise
            except UnityError as error:
                _LOGGER.debug("Could not read %s of %s: %s", path, _name(device), error)
        return readings

    async def _read_slow(self, device: Device, spec: DeviceSpec) -> dict[str, Message]:
        read_at, readings = self._slow.get(device.serial, (-SETTINGS_INTERVAL, {}))
        if monotonic() - read_at >= SETTINGS_INTERVAL:
            forgets = self._forgets.get(device.serial, 0)
            readings = await self._read_paths(device, spec.slow)
            if forgets == self._forgets.get(device.serial, 0):  # else these may be from before a command
                self._slow[device.serial] = (monotonic(), readings)
        return readings

    async def _start_driver(self, device: Device) -> None:
        """After a restart the server finds the devices, but their drivers wait for somebody to start them."""
        if monotonic() - self._driver_started.get(device.serial, -DRIVER_START_INTERVAL) < DRIVER_START_INTERVAL:
            return
        self._driver_started[device.serial] = monotonic()
        self.forget_settings(device.serial)
        try:
            await self.client.start_driver(device)
        except UnityError as error:
            if isinstance(error, UnityConnectionError) and not isinstance(error, UnityTimeoutError):
                raise
            _LOGGER.debug("Could not start the driver of %s: %s", _name(device), error)

    def forget_settings(self, serial: str) -> None:
        """Read the slow paths again at the next update."""
        self._slow.pop(serial, None)
        self._forgets[serial] = self._forgets.get(serial, 0) + 1


def _name(device: Device) -> str:
    return device.name or f"{device.model} {device.serial}"
