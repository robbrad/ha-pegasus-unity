"""Stand-alone accessories: DewMaster2 and the USB Control Hub."""

from __future__ import annotations

from collections.abc import Sequence

from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.const import UnitOfElectricPotential

from ..api import Command, Message
from .base import Description, DeviceSpec, PegasusSelectDescription, Readings
from .parts import as_number, boot_setting, by_number, level, measurement, on_off, output, reboot, setting

DEW_HUB = "Dew/Hub/Status"
TEMPERATURE = "Environment/Temperature"
# The modes are the last part of Unity's command paths; the device reports them in the same words.
DEW_MODES = ("Manual", "AutoDew", "Sensor1", "Sensor2")


def _dew(message: Message, port: int) -> Message:
    return by_number(message["hub"], port)


def _mode(message: Message, port: int) -> str:
    reported = str(_dew(message, port)["autoDew"]["control"]).casefold()
    for mode in DEW_MODES:
        if mode.casefold() == reported:
            return mode
    raise ValueError(f"unknown dew mode {reported!r}")


def _set_mode(port: int, option: object) -> Command:
    if option not in DEW_MODES:
        raise ValueError(f"{option} is not a dew mode")
    return Command("PUT", f"Dew/AutoControl/{port}/{option}")


def _set_dew(port: int, value: object) -> Command:
    percent = round(as_number(value))
    if not 0 <= percent <= 100:
        raise ValueError(f"dew heater {port} cannot be set to {percent} %")
    return Command("PUT", f"Dew/{port}/{percent}")


def _refuse_dew(readings: Readings, port: int) -> str | None:
    if _mode(readings[DEW_HUB], port) != "Manual":
        return f"dew heater {port} can only be set by hand in Manual mode"
    return None


def _dewmaster(readings: Readings) -> Sequence[Description]:
    out: list[Description] = [
        measurement("temperature", TEMPERATURE, lambda m: m["temperature"], SensorDeviceClass.TEMPERATURE, 1),
        reboot(),
    ]
    for port in sorted(int(item["portNumber"]) for item in readings[DEW_HUB]["hub"]):
        names = {"port": str(port)}
        out += [
            level(
                f"dew_{port}_level",
                DEW_HUB,
                lambda m, p=port: _dew(m, p)["power"],
                f"dew heater {port}",
                lambda value, p=port: _set_dew(p, value),
                refuse=lambda r, _, p=port: _refuse_dew(r, p),
                tolerance=1,
                translation_key="dew_level",
                placeholders=names,
            ),
            PegasusSelectDescription(
                key=f"dew_{port}_mode",
                translation_key="dew_mode",
                placeholders=names,
                reads=(DEW_HUB,),
                value=lambda r, p=port: _mode(r[DEW_HUB], p),
                options=list(DEW_MODES),
                what=f"the mode of dew heater {port}",
                command=lambda option, p=port: _set_mode(p, option),
            ),
            level(
                f"dew_{port}_aggressiveness",
                DEW_HUB,
                lambda m, p=port: _dew(m, p)["autoDewAggressiveness"],
                f"the aggressiveness of dew heater {port}",
                lambda value, p=port: Command("POST", f"Dew/Auto/AggressivenessPerPort/{p}/{round(as_number(value))}"),
                minimum=1,
                maximum=10,
                unit=None,
                config=True,
                translation_key="dew_aggressiveness",
                placeholders=names,
            ),
        ]
    return out


DEWMASTER2 = DeviceSpec(
    drivers=("DewMaster2",),
    model="DewMaster2",
    report=DEW_HUB,
    fast=(TEMPERATURE,),
    entities=_dewmaster,
)


USB_HUB = "USB/Hub/Status"
USB_BOOT = "USB/Bootstrap"
LED = "Led"


def _usb_state(message: Message, port: int) -> Message:
    """A port's state from {"ports": [{"port": {"number", "state"}}]} or {"ports": [{"number", "state"}]}."""
    items = message["ports"]
    if not isinstance(items, list):
        raise TypeError("not a list")
    for item in items:
        entry = item.get("port", item)
        if entry["number"] == port:
            return {"state": entry["state"]}
    raise KeyError(port)


def _usb_hub(readings: Readings) -> Sequence[Description]:
    out: list[Description] = [
        measurement(
            "usb_voltage",
            "USB/Voltage",
            lambda m: m["volt"],
            SensorDeviceClass.VOLTAGE,
            2,
            unit=UnitOfElectricPotential.VOLT,
        ),
        setting("led", LED, lambda m: m, "the light", lambda on: Command("POST", f"Led/{on_off(on)}"), config=True),
        reboot(),
    ]
    for port in sorted(int(item["port"]["number"]) for item in readings[USB_HUB]["ports"]):
        names = {"port": str(port)}
        out += [
            output(
                f"usb_{port}",
                USB_HUB,
                lambda m, p=port: _usb_state(m, p),
                f"USB port {port}",
                lambda on, p=port: Command("PUT", f"USB/{p}/{on_off(on)}"),
                translation_key="usb_port",
                placeholders=names,
                outlet=False,
            ),
            boot_setting(
                f"usb_{port}_boot",
                USB_BOOT,
                lambda m, p=port: _usb_state(m, p),
                f"USB port {port}",
                lambda on, p=port: Command("POST", f"USB/{p}/Bootstrap/{on_off(on)}"),
                translation_key="usb_port_boot",
                placeholders=names,
            ),
        ]
    return out


USB_CONTROL_HUB = DeviceSpec(
    drivers=("USBControlHub",),
    model="USB Control Hub",
    report=USB_HUB,
    fast=("USB/Voltage",),
    slow=(USB_BOOT, LED),
    entities=_usb_hub,
)
