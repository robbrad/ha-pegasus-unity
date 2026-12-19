"""Shared base for the entities of every device."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable

from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import Device, UnityClient, UnityError
from .const import CONF_GUARD_ENTITIES, DOMAIN, MANUFACTURER
from .coordinator import UnityConfigEntry, UnityCoordinator
from .devices.base import Control, Description, Guard, Reading, Readings
from .devices.parts import as_number

_LOGGER = logging.getLogger(__name__)
VALUE_ERRORS = (KeyError, TypeError, ValueError, IndexError)


@callback
def add_for_each_device[D: Description](
    entry: UnityConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
    kind: type[D],
    create: Callable[[UnityCoordinator, str, D], Entity],
) -> None:
    """Add an entity for every description of this kind, for the devices that are there and for later ones."""
    coordinator = entry.runtime_data
    known: set[str] = set()

    @callback
    def add_new() -> None:
        new = sorted(set(coordinator.data) - known)
        known.update(new)
        entities: list[Entity] = []
        for serial in new:
            state = coordinator.data[serial]
            try:
                descriptions = state.spec.entities(state.readings)
            except VALUE_ERRORS as error:
                _LOGGER.warning("Could not understand %s %s: %r", state.spec.model, serial, error)
                known.discard(serial)  # try again at the next update
                continue
            entities += [create(coordinator, serial, d) for d in descriptions if isinstance(d, kind)]
        async_add_entities(entities)

    add_new()
    entry.async_on_unload(coordinator.async_add_listener(add_new))


class PegasusEntity(CoordinatorEntity[UnityCoordinator]):
    """An entity of one device, described by a description from the device's spec."""

    _attr_has_entity_name = True
    entity_description: Description

    def __init__(self, coordinator: UnityCoordinator, serial: str, description: Description) -> None:
        """Create the entity of the device with this serial number."""
        super().__init__(coordinator)
        self.entity_description = description
        self._serial = serial
        self._attr_unique_id = f"{serial}_{description.key}"
        self._attr_translation_placeholders = dict(description.placeholders or {})
        state = coordinator.data[serial]
        device = state.device
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, serial)},
            name=device.name or f"{state.spec.model} {serial}",
            manufacturer=MANUFACTURER,
            model=state.spec.model,
            model_id=device.driver,
            serial_number=serial,
            sw_version=device.firmware,
            hw_version=device.revision,
        )

    @property
    def device(self) -> Device:
        """The device."""
        return self.coordinator.data[self._serial].device

    @property
    def readings(self) -> Readings:
        """The device's latest readings."""
        return self.coordinator.data[self._serial].readings

    @property
    def value(self) -> object:
        """The entity's value, None if it cannot be worked out."""
        description = self.entity_description
        if not isinstance(description, Reading) or not description.reads:
            return None
        try:
            return description.value(self.readings)
        except VALUE_ERRORS:
            return None

    @property
    def available(self) -> bool:
        """Whether the server answers and every path that the entity needs could be read."""
        if not super().available or self._serial not in self.coordinator.data:
            return False
        description = self.entity_description
        if not isinstance(description, Reading):
            return True
        return all(path in self.readings for path in description.reads) and (
            not description.reads or self.value is not None
        )

    @property
    def name_for_messages(self) -> str:
        """How messages to the user call the device."""
        return self.device.name or f"{self.coordinator.data[self._serial].spec.model} {self._serial}"

    def check_guard(self, action: str) -> None:
        """Refuse while a guard entity is on. Anything but a clear "off" counts as on."""
        for entity_id in self.coordinator.config_entry.options.get(CONF_GUARD_ENTITIES, []):
            state = self.hass.states.get(entity_id)
            if state is None or state.state != "off":
                now = state.state if state else "missing"
                raise ServiceValidationError(
                    f"{self.name_for_messages}: not allowed to {action} while {entity_id} is {now}"
                )

    async def control(self, wanted: object, action: str) -> None:
        """Set the device to wanted, if that is allowed now, and wait until the device reports it.

        action says what happens, e.g. "switch off the USB ports", for messages.
        """
        description = self.entity_description
        if not isinstance(description, Control):
            raise TypeError(f"{description.key} has no control")
        if description.guard is Guard.ALWAYS or (description.guard is Guard.TURNING_OFF and not wanted):
            self.check_guard(action)
        try:
            command = description.command(wanted)
        except ValueError as error:
            raise ServiceValidationError(f"{self.name_for_messages}: cannot {action}: {error}") from error
        if description.refuse:
            # Decide on readings from now: those at hand are up to 10 s old, settings up to a minute.
            self.coordinator.forget_settings(self._serial)
            await self.coordinator.async_refresh()
            if not self.available:
                raise ServiceValidationError(f"{self.name_for_messages}: cannot {action} while it cannot be read")
            if reason := description.refuse(self.readings, wanted):
                raise ServiceValidationError(f"{self.name_for_messages}: {reason}")
        done = None
        if description.confirm and isinstance(description, Reading) and description.reads:
            done = _confirmation(self.coordinator.client, self.device, description, wanted)
        try:
            await self.coordinator.client.command(self.device, command, done)
        except UnityError as error:
            raise HomeAssistantError(f"{self.name_for_messages}: could not {action}: {error}") from error
        finally:
            self.coordinator.forget_settings(self._serial)
            await self.coordinator.async_refresh()


def _confirmation(
    client: UnityClient, device: Device, description: Reading, wanted: object
) -> Callable[[], Awaitable[bool]]:
    """Whether reading the description's paths again gives the wanted value."""
    tolerance = description.tolerance if isinstance(description, Control) else 0

    async def done() -> bool:
        fresh = {path: await client.read(device, path) for path in description.reads}
        now = description.value(fresh)
        if isinstance(wanted, bool) or not isinstance(wanted, int | float):
            return now == wanted
        return abs(as_number(now) - wanted) <= tolerance

    return done
