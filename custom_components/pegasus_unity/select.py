"""Choices, such as the voltage of an adjustable output."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import UnityConfigEntry
from .devices.base import PegasusSelectDescription
from .entity import PegasusEntity, add_for_each_device

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant, entry: UnityConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the selects of every device."""
    add_for_each_device(entry, async_add_entities, PegasusSelectDescription, PegasusSelect)


class PegasusSelect(PegasusEntity, SelectEntity):
    """A choice that the device reports."""

    entity_description: PegasusSelectDescription

    @property
    def current_option(self) -> str | None:
        """The current choice."""
        value = self.value
        return value if isinstance(value, str) and value in self.options else None

    async def async_select_option(self, option: str) -> None:
        """Choose, if that is allowed now."""
        await self.control(option, f"set {self.entity_description.what} to {option}")
