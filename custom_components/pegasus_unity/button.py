"""Actions, such as restart or stop."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import UnityConfigEntry
from .devices.base import PegasusButtonDescription
from .entity import PegasusEntity, add_for_each_device

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant, entry: UnityConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the buttons of every device."""
    add_for_each_device(entry, async_add_entities, PegasusButtonDescription, PegasusButton)


class PegasusButton(PegasusEntity, ButtonEntity):
    """Does something once."""

    entity_description: PegasusButtonDescription

    async def async_press(self) -> None:
        """Do it, if that is allowed now."""
        await self.control(None, self.entity_description.what)
