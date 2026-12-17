"""Overload warnings of a power box."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import DEW_PORTS
from .coordinator import UnityConfigEntry, UnityCoordinator
from .entity import BoxEntity, add_for_each_box

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: UnityConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the warnings of every box."""
    add_for_each_box(
        entry,
        async_add_entities,
        lambda coordinator, serial: [OverloadSensor(coordinator, serial, port) for port in (None, *DEW_PORTS)],
    )


class OverloadSensor(BoxEntity, BinarySensorEntity):
    """On while the box, or one of its dew heaters, reports too much current."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, coordinator: UnityCoordinator, serial: str, port: int | None) -> None:
        """Create the warning for a dew heater, or for the whole box."""
        super().__init__(coordinator, serial, f"dew_{port}_overload" if port else "overload")
        self._port = port

    @property
    def is_on(self) -> bool | None:
        """Whether there is an overload."""
        if self._port is None:
            return self.report.over_current
        port = self.report.dew.get(self._port)
        return port.over_current if port else None
