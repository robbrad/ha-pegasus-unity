"""Outputs and settings to switch on and off."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import UnityConfigEntry, UnityCoordinator
from .devices.base import PegasusSwitchDescription
from .entity import PegasusEntity, add_for_each_device

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant, entry: UnityConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the switches of every device."""
    add_for_each_device(entry, async_add_entities, PegasusSwitchDescription, PegasusSwitch)


class PegasusSwitch(PegasusEntity, SwitchEntity):
    """A switch. Where Unity cannot read the state, it shows what was last asked for."""

    entity_description: PegasusSwitchDescription

    def __init__(self, coordinator: UnityCoordinator, serial: str, description: PegasusSwitchDescription) -> None:
        """Create the switch."""
        super().__init__(coordinator, serial, description)
        self._attr_assumed_state = not description.reads
        self._asked: bool | None = None

    @property
    def is_on(self) -> bool | None:
        """Whether the device says it is on."""
        if self._attr_assumed_state:
            return self._asked
        value = self.value
        return value if isinstance(value, bool) else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Switch on."""
        await self._turn(on=True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Switch off, if that is allowed now."""
        await self._turn(on=False)

    async def _turn(self, *, on: bool) -> None:
        await self.control(on, f"switch {'on' if on else 'off'} {self.entity_description.what}")
        if self._attr_assumed_state:
            self._asked = on
            self.async_write_ha_state()
