"""Restart button of a power box."""

from __future__ import annotations

from homeassistant.components.button import ButtonDeviceClass, ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import UnityConfigEntry, UnityCoordinator
from .entity import BoxEntity, add_for_each_box

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant, entry: UnityConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the button of every box."""
    add_for_each_box(entry, async_add_entities, lambda coordinator, serial: [RebootButton(coordinator, serial)])


class RebootButton(BoxEntity, ButtonEntity):
    """Restarts the box. Its outputs may drop out, so it is hidden until somebody enables it."""

    _attr_device_class = ButtonDeviceClass.RESTART
    _attr_entity_category = EntityCategory.CONFIG
    _attr_entity_registry_enabled_default = False

    def __init__(self, coordinator: UnityCoordinator, serial: str) -> None:
        """Create the button."""
        super().__init__(coordinator, serial, "reboot")

    async def async_press(self) -> None:
        """Restart the box, if that is safe now."""
        self.check_guard("restart the box")
        await self.run(self.coordinator.client.reboot(self.box), "restart the box")
