"""Switches of a power box."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.switch import SwitchDeviceClass, SwitchEntity, SwitchEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import Box, Report, Settings, UnityClient
from .coordinator import UnityConfigEntry, UnityCoordinator
from .entity import BoxEntity, SettingsEntity, add_for_each_box

PARALLEL_UPDATES = 1


@dataclass(frozen=True, kw_only=True)
class OutputDescription(SwitchEntityDescription):
    """An output that feeds equipment."""

    what: str
    is_on: Callable[[Report], bool]
    turn: Callable[[UnityClient, Box, bool], Awaitable[None]]


@dataclass(frozen=True, kw_only=True)
class SettingDescription(SwitchEntityDescription):
    """A setting. Changing it does not cut the power to anything."""

    what: str
    is_on: Callable[[Settings], bool]
    turn: Callable[[UnityClient, Box, bool], Awaitable[None]]


OUTPUTS = (
    OutputDescription(
        key="hub",
        device_class=SwitchDeviceClass.OUTLET,
        what="the 12 V outputs",
        is_on=lambda r: r.hub_on,
        turn=lambda c, b, on: c.set_hub(b, on=on),
    ),
    OutputDescription(
        key="adjustable",
        device_class=SwitchDeviceClass.OUTLET,
        what="the adjustable output",
        is_on=lambda r: r.adjustable_on,
        turn=lambda c, b, on: c.set_adjustable(b, on=on),
    ),
    OutputDescription(
        key="usb", what="the USB ports", is_on=lambda r: r.usb_on, turn=lambda c, b, on: c.set_usb(b, on=on)
    ),
)

SETTINGS = (
    SettingDescription(
        key="auto_dew",
        what="automatic dew control",
        is_on=lambda s: s.auto_dew,
        turn=lambda c, b, on: c.set_auto_dew(b, on=on),
    ),
    *(
        SettingDescription(
            key=key,
            entity_category=EntityCategory.CONFIG,
            entity_registry_enabled_default=False,
            what=what,
            is_on=lambda s, key=key: getattr(s, key),
            turn=lambda c, b, on, output=output: c.set_boot(b, output, on=on),
        )
        for key, output, what in (
            ("hub_boot", "Power/Hub", "the 12 V outputs at power-up"),
            ("adjustable_boot", "Power/Variable", "the adjustable output at power-up"),
            ("dew_boot", "Dew/Hub", "the dew heaters at power-up"),
        )
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: UnityConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the switches of every box."""
    add_for_each_box(
        entry,
        async_add_entities,
        lambda coordinator, serial: [
            *(OutputSwitch(coordinator, serial, description) for description in OUTPUTS),
            *(SettingSwitch(coordinator, serial, description) for description in SETTINGS),
            LedSwitch(coordinator, serial),
        ],
    )


class OutputSwitch(BoxEntity, SwitchEntity):
    """An output. Switching it off is refused while a guard entity is on."""

    entity_description: OutputDescription

    def __init__(self, coordinator: UnityCoordinator, serial: str, description: OutputDescription) -> None:
        """Create the switch."""
        super().__init__(coordinator, serial, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool:
        """Whether the box says that the output is on."""
        return self.entity_description.is_on(self.report)

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Switch the output on."""
        await self._turn(on=True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Switch the output off, if that is safe now."""
        self.check_guard(f"switch off {self.entity_description.what}")
        await self._turn(on=False)

    async def _turn(self, *, on: bool) -> None:
        description = self.entity_description
        command = description.turn(self.coordinator.client, self.box, on)
        await self.run(command, f"switch {'on' if on else 'off'} {description.what}")


class SettingSwitch(SettingsEntity, SwitchEntity):
    """A setting that is on or off."""

    entity_description: SettingDescription

    def __init__(self, coordinator: UnityCoordinator, serial: str, description: SettingDescription) -> None:
        """Create the switch."""
        super().__init__(coordinator, serial, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        """Whether the setting is on."""
        return self.entity_description.is_on(self.settings) if self.settings else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Switch the setting on."""
        await self._turn(on=True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Switch the setting off."""
        await self._turn(on=False)

    async def _turn(self, *, on: bool) -> None:
        description = self.entity_description
        command = description.turn(self.coordinator.client, self.box, on)
        await self.run(command, f"switch {'on' if on else 'off'} {description.what}")


class LedSwitch(BoxEntity, SwitchEntity):
    """The light on the box. Unity cannot tell whether it is on."""

    _attr_assumed_state = True
    _attr_entity_category = EntityCategory.CONFIG
    _attr_entity_registry_enabled_default = False
    _attr_is_on = None

    def __init__(self, coordinator: UnityCoordinator, serial: str) -> None:
        """Create the switch."""
        super().__init__(coordinator, serial, "led")

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Switch the light on."""
        await self._turn(on=True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Switch the light off."""
        await self._turn(on=False)

    async def _turn(self, *, on: bool) -> None:
        await self.run(self.coordinator.client.set_led(self.box, on=on), f"switch the light {'on' if on else 'off'}")
        self._attr_is_on = on
        self.async_write_ha_state()
