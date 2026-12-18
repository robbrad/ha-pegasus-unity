"""Readings of every device."""

from __future__ import annotations

from datetime import datetime, timedelta

from homeassistant.components.sensor import SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import UnityConfigEntry, UnityCoordinator
from .devices.base import PegasusSensorDescription
from .entity import PegasusEntity, add_for_each_device

PARALLEL_UPDATES = 0
STEADY = timedelta(minutes=2)


async def async_setup_entry(
    hass: HomeAssistant, entry: UnityConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the sensors of every device."""
    add_for_each_device(entry, async_add_entities, PegasusSensorDescription, PegasusSensor)


class PegasusSensor(PegasusEntity, SensorEntity):
    """A reading. A time span is shown as the moment the device started, kept steady against clock drift."""

    entity_description: PegasusSensorDescription

    def __init__(self, coordinator: UnityCoordinator, serial: str, description: PegasusSensorDescription) -> None:
        """Create the sensor."""
        super().__init__(coordinator, serial, description)
        self._since: datetime | None = None

    @property
    def native_value(self) -> float | int | str | datetime | None:
        """The value."""
        value = self.value
        if isinstance(value, timedelta):
            since = dt_util.utcnow().replace(microsecond=0) - value
            if self._since is None or abs(since - self._since) > STEADY:
                self._since = since
            return self._since
        if value is None or isinstance(value, float | int | str):
            return value
        return str(value)
