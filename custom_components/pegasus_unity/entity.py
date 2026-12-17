"""Shared base for the entities of a power box."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import Box, Report, Settings, UnityError
from .const import CONF_GUARD_ENTITIES, DOMAIN, MANUFACTURER, MODEL
from .coordinator import UnityConfigEntry, UnityCoordinator


@callback
def add_for_each_box(
    entry: UnityConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
    create: Callable[[UnityCoordinator, str], list[Entity]],
) -> None:
    """Add entities for the boxes that are there, and for others as soon as they turn up."""
    coordinator = entry.runtime_data
    known: set[str] = set()

    @callback
    def add_new() -> None:
        new = set(coordinator.data) - known
        known.update(new)
        async_add_entities(entity for serial in sorted(new) for entity in create(coordinator, serial))

    add_new()
    entry.async_on_unload(coordinator.async_add_listener(add_new))


class BoxEntity(CoordinatorEntity[UnityCoordinator]):
    """An entity of one power box."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: UnityCoordinator, serial: str, key: str) -> None:
        """Create the entity called key of the box with this serial number."""
        super().__init__(coordinator)
        self._serial = serial
        self._attr_translation_key = key
        self._attr_unique_id = f"{serial}_{key}"
        box = self.box
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, serial)},
            name=box.name,
            manufacturer=MANUFACTURER,
            model=MODEL,
            serial_number=serial,
            sw_version=box.firmware,
            hw_version=box.revision,
        )

    @property
    def available(self) -> bool:
        """Whether the server answers and has readings of this box."""
        return super().available and self._serial in self.coordinator.data

    @property
    def box(self) -> Box:
        """The box."""
        return self.coordinator.data[self._serial].box

    @property
    def report(self) -> Report:
        """The box's readings."""
        return self.coordinator.data[self._serial].report

    @property
    def settings(self) -> Settings | None:
        """The box's settings, None while they cannot be read."""
        return self.coordinator.data[self._serial].settings

    def check_guard(self, action: str) -> None:
        """Refuse while a guard entity is on. Anything but a clear "off" counts as on."""
        for entity_id in self.coordinator.config_entry.options.get(CONF_GUARD_ENTITIES, []):
            state = self.hass.states.get(entity_id)
            if state is None or state.state != "off":
                now = state.state if state else "missing"
                raise ServiceValidationError(f"{self.box.name}: not allowed to {action} while {entity_id} is {now}")

    async def run(self, command: Awaitable[None], action: str) -> None:
        """Run a command, show a failure to the user, and read the box again either way."""
        name = self.box.name
        try:
            await command
        except UnityError as error:
            raise HomeAssistantError(f"{name}: could not {action}: {error}") from error
        finally:
            self.coordinator.forget_settings(self._serial)
            await self.coordinator.async_refresh()


class SettingsEntity(BoxEntity):
    """An entity that shows a setting."""

    @property
    def available(self) -> bool:
        """Whether the settings could be read."""
        return super().available and self.settings is not None
