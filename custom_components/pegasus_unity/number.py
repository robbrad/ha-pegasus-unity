"""Levels to set, such as dew heater power."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import UnityConfigEntry
from .devices.base import PegasusNumberDescription
from .entity import PegasusEntity, add_for_each_device

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant, entry: UnityConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the numbers of every device."""
    add_for_each_device(entry, async_add_entities, PegasusNumberDescription, PegasusNumber)


class PegasusNumber(PegasusEntity, NumberEntity):
    """A level that the device reports."""

    entity_description: PegasusNumberDescription

    @property
    def native_value(self) -> float | None:
        """The level."""
        value = self.value
        return value if isinstance(value, int | float) and not isinstance(value, bool) else None

    async def async_set_native_value(self, value: float) -> None:
        """Set the level, if that is allowed now."""
        await self.control(round(value), f"set {self.entity_description.what} to {round(value)}")
