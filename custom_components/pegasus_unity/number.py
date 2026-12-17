"""Dew heater levels of a power box."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import PERCENTAGE, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import DEW_PORTS
from .coordinator import UnityConfigEntry, UnityCoordinator
from .entity import BoxEntity, SettingsEntity, add_for_each_box

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant, entry: UnityConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the numbers of every box."""
    add_for_each_box(
        entry,
        async_add_entities,
        lambda coordinator, serial: [
            *(DewLevel(coordinator, serial, port) for port in DEW_PORTS),
            Aggressiveness(coordinator, serial),
        ],
    )


class DewLevel(BoxEntity, NumberEntity):
    """The power of a dew heater. Automatic dew control sets it by itself."""

    _attr_native_min_value = 0
    _attr_native_max_value = 100
    _attr_native_step = 1
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_mode = NumberMode.SLIDER

    def __init__(self, coordinator: UnityCoordinator, serial: str, port: int) -> None:
        """Create the number."""
        super().__init__(coordinator, serial, f"dew_{port}_level")
        self._port = port

    @property
    def native_value(self) -> float | None:
        """The level that the box reports."""
        port = self.report.dew.get(self._port)
        return port.level if port else None

    async def async_set_native_value(self, value: float) -> None:
        """Set the level, unless automatic dew control would overrule it."""
        if self.settings is None or self.settings.auto_dew:
            reason = "its settings cannot be read" if self.settings is None else "automatic dew control is on"
            raise ServiceValidationError(f"{self.box.name}: dew heater {self._port} cannot be set while {reason}")
        command = self.coordinator.client.set_dew_level(self.box, self._port, round(value))
        await self.run(command, f"set dew heater {self._port} to {round(value)} %")


class Aggressiveness(SettingsEntity, NumberEntity):
    """How strongly automatic dew control reacts."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_native_min_value = 1
    _attr_native_max_value = 10
    _attr_native_step = 1
    _attr_mode = NumberMode.SLIDER

    def __init__(self, coordinator: UnityCoordinator, serial: str) -> None:
        """Create the number."""
        super().__init__(coordinator, serial, "aggressiveness")

    @property
    def native_value(self) -> float | None:
        """The level."""
        return self.settings.aggressiveness if self.settings else None

    async def async_set_native_value(self, value: float) -> None:
        """Set the level."""
        command = self.coordinator.client.set_aggressiveness(self.box, round(value))
        await self.run(command, f"set the aggressiveness to {round(value)}")
