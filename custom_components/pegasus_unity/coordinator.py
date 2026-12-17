"""Polls the Unity server for every power box."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from time import monotonic

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import Box, Report, Settings, UnityClient, UnityConnectionError, UnityError
from .const import DOMAIN, DRIVER_START_INTERVAL, SCAN_INTERVAL, SETTINGS_INTERVAL

_LOGGER = logging.getLogger(__name__)

type UnityConfigEntry = ConfigEntry[UnityCoordinator]


@dataclass(frozen=True, slots=True)
class BoxState:
    """Everything known about a box. The settings are None while they cannot be read."""

    box: Box
    report: Report
    settings: Settings | None


class UnityCoordinator(DataUpdateCoordinator[dict[str, BoxState]]):
    """Holds the boxes that answer, by serial number."""

    config_entry: UnityConfigEntry

    def __init__(self, hass: HomeAssistant, entry: UnityConfigEntry, client: UnityClient) -> None:
        """Poll client."""
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=SCAN_INTERVAL)
        self.client = client
        self._settings: dict[str, tuple[float, Settings | None]] = {}
        self._driver_started: dict[str, float] = {}
        self._silent: set[str] = set()

    async def _async_update_data(self) -> dict[str, BoxState]:
        try:
            boxes = await self.client.get_boxes()
            states = [await self._read(box) for box in boxes]
        except UnityError as error:
            raise UpdateFailed(str(error)) from error
        return {state.box.serial: state for state in states if state}

    async def _read(self, box: Box) -> BoxState | None:
        """Read one box. Trouble with one box must not take the other one down."""
        try:
            report = await self.client.get_report(box)
        except UnityConnectionError:
            raise
        except UnityError as error:
            if box.serial not in self._silent:
                self._silent.add(box.serial)
                _LOGGER.warning("%s gives no readings, starting its driver in Unity: %s", box.name, error)
            await self._start_driver(box)
            return None
        if box.serial in self._silent:
            self._silent.discard(box.serial)
            _LOGGER.info("%s gives readings again", box.name)
        return BoxState(box, report, await self._read_settings(box))

    async def _start_driver(self, box: Box) -> None:
        """After a restart the server finds the boxes, but their drivers wait for somebody to start them."""
        if monotonic() - self._driver_started.get(box.serial, -DRIVER_START_INTERVAL) < DRIVER_START_INTERVAL:
            return
        self._driver_started[box.serial] = monotonic()
        self.forget_settings(box.serial)
        try:
            await self.client.start_driver(box)
        except UnityConnectionError:
            raise
        except UnityError as error:
            _LOGGER.debug("Could not start the driver of %s: %s", box.name, error)

    async def _read_settings(self, box: Box) -> Settings | None:
        read_at, settings = self._settings.get(box.serial, (-SETTINGS_INTERVAL, None))
        if monotonic() - read_at < SETTINGS_INTERVAL:
            return settings
        try:
            settings = await self.client.get_settings(box)
        except UnityConnectionError:
            raise
        except UnityError as error:
            _LOGGER.debug("Could not read the settings of %s: %s", box.name, error)
            settings = None
        self._settings[box.serial] = (monotonic(), settings)
        return settings

    def forget_settings(self, serial: str) -> None:
        """Read the settings again at the next update."""
        self._settings.pop(serial, None)
