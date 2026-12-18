"""Warnings and other yes/no readings of every device."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import UnityConfigEntry
from .devices.base import PegasusBinarySensorDescription
from .entity import PegasusEntity, add_for_each_device

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: UnityConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the binary sensors of every device."""
    add_for_each_device(entry, async_add_entities, PegasusBinarySensorDescription, PegasusBinarySensor)


class PegasusBinarySensor(PegasusEntity, BinarySensorEntity):
    """On or off, as the device reports."""

    entity_description: PegasusBinarySensorDescription

    @property
    def is_on(self) -> bool | None:
        """Whether it is on."""
        value = self.value
        return value if isinstance(value, bool) else None
