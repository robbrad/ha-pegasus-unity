"""Builders for the entities that many devices share."""

from __future__ import annotations

from collections.abc import Callable, Mapping

from homeassistant.components.binary_sensor import BinarySensorDeviceClass
from homeassistant.components.button import ButtonDeviceClass
from homeassistant.components.number import NumberMode
from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass
from homeassistant.components.switch import SwitchDeviceClass
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfPower,
    UnitOfTemperature,
)

from ..api import Command, Message, is_on, parse_uptime
from .base import (
    Guard,
    PegasusBinarySensorDescription,
    PegasusButtonDescription,
    PegasusNumberDescription,
    PegasusSensorDescription,
    PegasusSwitchDescription,
    Readings,
)

type Pick = Callable[[Message], object]

UNITS = {
    SensorDeviceClass.VOLTAGE: UnitOfElectricPotential.VOLT,
    SensorDeviceClass.CURRENT: UnitOfElectricCurrent.AMPERE,
    SensorDeviceClass.POWER: UnitOfPower.WATT,
    SensorDeviceClass.TEMPERATURE: UnitOfTemperature.CELSIUS,
    SensorDeviceClass.HUMIDITY: PERCENTAGE,
}


def as_state(value: object) -> bool:
    """A switch state: a bool as it is, or Unity's {"state": "ON"}."""
    if isinstance(value, bool):
        return value
    if isinstance(value, Mapping):
        return is_on(value)
    raise TypeError(f"not a switch state: {value!r}")


def as_number(value: object) -> float:
    """A number that Unity sent as a number or as text."""
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        raise TypeError(f"not a number: {value!r}")
    return float(value)


def on_off(on: object) -> str:
    """The last part of Unity's switching paths."""
    return "On" if on else "Off"


def by_number(items: object, number: int, field: str = "portNumber") -> Message:
    """The item of a port list that has this port number."""
    if not isinstance(items, list):
        raise TypeError("not a list")
    for item in items:
        if item[field] == number:
            return item
    raise KeyError(number)


def by_port(items: object, number: int) -> Message:
    """The item of a list like [{"port": {"number": 1, ...}, ...}] for this port number."""
    if not isinstance(items, list):
        raise TypeError("not a list")
    for item in items:
        if item["port"]["number"] == number:
            return item
    raise KeyError(number)


def measurement(
    key: str,
    path: str,
    pick: Pick,
    device_class: SensorDeviceClass,
    digits: int,
    *,
    unit: str | None = None,
    placeholders: Mapping[str, str] | None = None,
    translation_key: str | None = None,
    enabled: bool = True,
) -> PegasusSensorDescription:
    """A number that the device measures."""
    return PegasusSensorDescription(
        key=key,
        translation_key=translation_key or key,
        reads=(path,),
        value=lambda r: as_number(pick(r[path])),
        placeholders=placeholders,
        device_class=device_class,
        native_unit_of_measurement=unit or UNITS[device_class],
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=digits,
        entity_registry_enabled_default=enabled,
    )


def reading(
    key: str,
    path: str,
    pick: Pick,
    *,
    unit: str | None = None,
    digits: int | None = None,
    placeholders: Mapping[str, str] | None = None,
    translation_key: str | None = None,
    diagnostic: bool = False,
    enabled: bool = True,
    measured: bool = True,
) -> PegasusSensorDescription:
    """Any other value, numeric or text."""
    return PegasusSensorDescription(
        key=key,
        translation_key=translation_key or key,
        reads=(path,),
        value=lambda r: pick(r[path]),
        placeholders=placeholders,
        native_unit_of_measurement=unit,
        state_class=SensorStateClass.MEASUREMENT if measured and unit else None,
        suggested_display_precision=digits,
        entity_category=EntityCategory.DIAGNOSTIC if diagnostic else None,
        entity_registry_enabled_default=enabled,
    )


def powered_since(path: str, pick: Pick) -> PegasusSensorDescription:
    """When the device last started; a new time without a reason means that its power dropped out."""
    return PegasusSensorDescription(
        key="powered_since",
        translation_key="powered_since",
        reads=(path,),
        value=lambda r: parse_uptime(pick(r[path])),
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
    )


def problem(
    key: str,
    path: str,
    pick: Pick,
    *,
    placeholders: Mapping[str, str] | None = None,
    translation_key: str | None = None,
) -> PegasusBinarySensorDescription:
    """A warning, such as too much current."""
    return PegasusBinarySensorDescription(
        key=key,
        translation_key=translation_key or key,
        reads=(path,),
        value=lambda r: bool(pick(r[path])),
        placeholders=placeholders,
        device_class=BinarySensorDeviceClass.PROBLEM,
    )


def flag(
    key: str, path: str, pick: Pick, *, device_class: BinarySensorDeviceClass | None = None, diagnostic: bool = False
) -> PegasusBinarySensorDescription:
    """A plain yes/no reading."""
    return PegasusBinarySensorDescription(
        key=key,
        translation_key=key,
        reads=(path,),
        value=lambda r: bool(pick(r[path])),
        device_class=device_class,
        entity_category=EntityCategory.DIAGNOSTIC if diagnostic else None,
    )


def output(
    key: str,
    path: str,
    pick: Pick,
    what: str,
    command: Callable[[object], Command],
    *,
    placeholders: Mapping[str, str] | None = None,
    translation_key: str | None = None,
    outlet: bool = True,
) -> PegasusSwitchDescription:
    """An output that feeds equipment. Switching it off is guarded."""
    return PegasusSwitchDescription(
        key=key,
        translation_key=translation_key or key,
        reads=(path,),
        value=lambda r: as_state(pick(r[path])),
        placeholders=placeholders,
        device_class=SwitchDeviceClass.OUTLET if outlet else None,
        what=what,
        command=command,
        guard=Guard.TURNING_OFF,
    )


def setting(
    key: str,
    path: str,
    pick: Pick,
    what: str,
    command: Callable[[object], Command],
    *,
    config: bool = False,
    hidden: bool = False,
    placeholders: Mapping[str, str] | None = None,
    translation_key: str | None = None,
) -> PegasusSwitchDescription:
    """A setting that is on or off. Changing it cuts nothing off."""
    return PegasusSwitchDescription(
        key=key,
        translation_key=translation_key or key,
        reads=(path,),
        value=lambda r: as_state(pick(r[path])),
        placeholders=placeholders,
        entity_category=EntityCategory.CONFIG if config or hidden else None,
        entity_registry_enabled_default=not hidden,
        what=what,
        command=command,
    )


def boot_setting(
    key: str,
    path: str,
    pick: Pick,
    what: str,
    command: Callable[[object], Command],
    *,
    placeholders: Mapping[str, str] | None = None,
    translation_key: str | None = None,
) -> PegasusSwitchDescription:
    """Whether an output comes on when the device gets power. Hidden until wanted."""
    return setting(
        key,
        path,
        pick,
        f"{what} at power-up",
        command,
        hidden=True,
        placeholders=placeholders,
        translation_key=translation_key,
    )


def assumed_switch(
    key: str, what: str, command: Callable[[object], Command], *, hidden: bool = True
) -> PegasusSwitchDescription:
    """A switch whose state Unity cannot read, such as a light."""
    return PegasusSwitchDescription(
        key=key,
        translation_key=key,
        reads=(),
        value=lambda r: None,
        entity_category=EntityCategory.CONFIG if hidden else None,
        entity_registry_enabled_default=not hidden,
        what=what,
        command=command,
        confirm=False,
    )


def level(
    key: str,
    path: str,
    pick: Pick,
    what: str,
    command: Callable[[object], Command],
    *,
    minimum: int = 0,
    maximum: int = 100,
    unit: str | None = PERCENTAGE,
    guard: Guard = Guard.NEVER,
    refuse: Callable[[Readings, object], str | None] | None = None,
    config: bool = False,
    tolerance: float = 0,
    placeholders: Mapping[str, str] | None = None,
    translation_key: str | None = None,
) -> PegasusNumberDescription:
    """A level, as a slider."""
    return PegasusNumberDescription(
        key=key,
        translation_key=translation_key or key,
        reads=(path,),
        value=lambda r: round(as_number(pick(r[path]))),
        placeholders=placeholders,
        native_min_value=minimum,
        native_max_value=maximum,
        native_step=1,
        native_unit_of_measurement=unit,
        mode=NumberMode.SLIDER,
        entity_category=EntityCategory.CONFIG if config else None,
        what=what,
        command=command,
        guard=guard,
        refuse=refuse,
        tolerance=tolerance,
    )


def action(
    key: str,
    what: str,
    command: Command,
    *,
    guard: Guard = Guard.NEVER,
    hidden: bool = False,
    restart: bool = False,
    placeholders: Mapping[str, str] | None = None,
    translation_key: str | None = None,
) -> PegasusButtonDescription:
    """A button."""
    return PegasusButtonDescription(
        key=key,
        translation_key=translation_key or key,
        placeholders=placeholders,
        device_class=ButtonDeviceClass.RESTART if restart else None,
        entity_category=EntityCategory.CONFIG if hidden or restart else None,
        entity_registry_enabled_default=not hidden,
        what=what,
        command=lambda _: command,
        guard=guard,
        confirm=False,
    )


def reboot(method: str = "PUT") -> PegasusButtonDescription:
    """Restart the device. Its outputs may drop out, so it is guarded and hidden until wanted."""
    return action(
        "reboot", "restart the device", Command(method, "Reboot"), guard=Guard.ALWAYS, hidden=True, restart=True
    )


def halt(path: str, what: str = "stop the motor") -> PegasusButtonDescription:
    """Stop a movement at once. Always allowed: it is the safe direction."""
    return action("halt", what, Command("PUT", path))
