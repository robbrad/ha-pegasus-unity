"""Voltage of a power box's adjustable output."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import VOLTAGES
from .coordinator import UnityConfigEntry, UnityCoordinator
from .entity import SettingsEntity, add_for_each_box

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant, entry: UnityConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the voltage of every box."""
    add_for_each_box(
        entry, async_add_entities, lambda coordinator, serial: [AdjustableVoltage(coordinator, serial)]
    )


class AdjustableVoltage(SettingsEntity, SelectEntity):
    """The voltage. The wrong one can destroy equipment, so it only changes while the output is off."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_options = [f"{voltage} V" for voltage in VOLTAGES]

    def __init__(self, coordinator: UnityCoordinator, serial: str) -> None:
        """Create the select."""
        super().__init__(coordinator, serial, "adjustable_voltage")

    @property
    def current_option(self) -> str | None:
        """The voltage."""
        return f"{self.settings.voltage} V" if self.settings and self.settings.voltage in VOLTAGES else None

    async def async_select_option(self, option: str) -> None:
        """Set the voltage, if the output is off."""
        self.check_guard("change the voltage")
        await self.coordinator.async_refresh()  # decide on a reading from now, not from up to 10 s ago
        if not self.available or self.report.adjustable_on:
            raise ServiceValidationError("Switch the adjustable output off before changing its voltage")
        command = self.coordinator.client.set_voltage(self.box, int(option.split()[0]))
        await self.run(command, f"set the adjustable output to {option}")
