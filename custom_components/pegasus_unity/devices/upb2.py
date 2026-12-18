"""Ultimate Powerbox v2.

Its adjustable output is left out: Unity reads back neither its state nor its present voltage, so a voltage change
could not be confirmed, and a wrong one can destroy equipment.
"""

from __future__ import annotations

from collections.abc import Sequence

from homeassistant.components.binary_sensor import BinarySensorDeviceClass
from homeassistant.components.sensor import SensorDeviceClass

from ..api import Command, Message
from .base import Description, DeviceSpec, Readings
from .parts import (
    as_number,
    boot_setting,
    by_number,
    by_port,
    flag,
    halt,
    level,
    measurement,
    on_off,
    output,
    powered_since,
    problem,
    reading,
    reboot,
)

REPORT = "Report"
POWER_BOOT = "Power/Bootstrap"
USB_BOOT = "USB/Bootstrap"
POWER_PORTS = range(1, 5)  # Unity switches ports 1 to 4; others in the list are not switchable this way


def _state(text: object) -> Message:
    return {"state": text}


def _power(report: Message, port: int) -> Message:
    return by_port(report["powerHubStatus"]["hub"], port)


def _usb(report: Message, port: int) -> Message:
    return by_port(report["usbHubStatus"]["ports"], port)["port"]


def _dew(report: Message, port: int) -> Message:
    return by_port(report["dewHubStatus"], port)


def _dew_command(port: int, value: object) -> Command:
    percent = round(as_number(value))
    if not 0 <= percent <= 100:
        raise ValueError(f"dew heater {port} cannot be set to {percent} %")
    return Command("PUT", f"Dew/{port}/{percent}")


def _power_ports(report: Message) -> list[Description]:
    out: list[Description] = []
    numbers = sorted({int(item["port"]["number"]) for item in report["powerHubStatus"]["hub"]} & set(POWER_PORTS))
    for port in numbers:
        names = {"port": str(port)}
        out += [
            output(
                f"port_{port}",
                REPORT,
                lambda m, p=port: _state(_power(m, p)["port"]["state"]),
                f"power port {port}",
                lambda on, p=port: Command("PUT", f"Power/{p}/{on_off(on)}"),
                translation_key="power_port",
                placeholders=names,
            ),
            measurement(
                f"port_{port}_current",
                REPORT,
                lambda m, p=port: _power(m, p)["current"]["value"],
                SensorDeviceClass.CURRENT,
                2,
                translation_key="power_port_current",
                placeholders=names,
            ),
            problem(
                f"port_{port}_overload",
                REPORT,
                lambda m, p=port: _power(m, p)["current"]["isOverCurrent"],
                translation_key="power_port_overload",
                placeholders=names,
            ),
            boot_setting(
                f"port_{port}_boot",
                POWER_BOOT,
                lambda m, p=port: _state(by_number(m["ports"], p, "number")["state"]),
                f"power port {port}",
                lambda on, p=port: Command("POST", f"Power/{p}/Bootstrap/{on_off(on)}"),
                translation_key="power_port_boot",
                placeholders=names,
            ),
        ]
    return out


def _usb_ports(report: Message) -> list[Description]:
    out: list[Description] = []
    for port in sorted(int(item["port"]["number"]) for item in report["usbHubStatus"]["ports"]):
        names = {"port": str(port)}
        out += [
            output(
                f"usb_{port}",
                REPORT,
                lambda m, p=port: _state(_usb(m, p)["state"]),
                f"USB port {port}",
                lambda on, p=port: Command("PUT", f"USB/{p}/{on_off(on)}"),
                translation_key="usb_port",
                placeholders=names,
                outlet=False,
            ),
            boot_setting(
                f"usb_{port}_boot",
                USB_BOOT,
                lambda m, p=port: _state(by_number(m["ports"], p, "number")["state"]),
                f"USB port {port}",
                lambda on, p=port: Command("POST", f"USB/{p}/Bootstrap/{on_off(on)}"),
                translation_key="usb_port_boot",
                placeholders=names,
            ),
        ]
    return out


def _dew_ports(report: Message) -> list[Description]:
    out: list[Description] = []
    for port in sorted(int(item["port"]["number"]) for item in report["dewHubStatus"]):
        names = {"port": str(port)}
        out += [
            level(
                f"dew_{port}_level",
                REPORT,
                lambda m, p=port: _dew(m, p)["port"]["power"],
                f"dew heater {port}",
                lambda value, p=port: _dew_command(p, value),
                tolerance=1,
                translation_key="dew_level",
                placeholders=names,
            ),
            measurement(
                f"dew_{port}_current",
                REPORT,
                lambda m, p=port: _dew(m, p)["current"]["value"],
                SensorDeviceClass.CURRENT,
                2,
                translation_key="dew_current",
                placeholders=names,
            ),
            problem(
                f"dew_{port}_overload",
                REPORT,
                lambda m, p=port: _dew(m, p)["current"]["isOverCurrent"],
                translation_key="dew_overload",
                placeholders=names,
            ),
        ]
    return out


def _entities(readings: Readings) -> Sequence[Description]:
    report = readings[REPORT]
    return [
        measurement("voltage", REPORT, lambda m: m["voltage"], SensorDeviceClass.VOLTAGE, 1),
        measurement("current", REPORT, lambda m: m["current"], SensorDeviceClass.CURRENT, 2),
        measurement("power", REPORT, lambda m: m["power"], SensorDeviceClass.POWER, 0),
        measurement("temperature", REPORT, lambda m: m["temperature"], SensorDeviceClass.TEMPERATURE, 1),
        measurement("humidity", REPORT, lambda m: m["humidity"], SensorDeviceClass.HUMIDITY, 0),
        measurement("dew_point", REPORT, lambda m: m["dewPoint"], SensorDeviceClass.TEMPERATURE, 1),
        powered_since(REPORT, lambda m: m["upTime"]),
        reading("motor_position", REPORT, lambda m: m["motorPosition"]["steps"], unit="steps"),
        flag(
            "motor_moving",
            REPORT,
            lambda m: m["motorMoveStatus"]["isMoving"],
            device_class=BinarySensorDeviceClass.MOVING,
        ),
        halt("Motor/Halt"),
        reboot(),
        *_power_ports(report),
        *_usb_ports(report),
        *_dew_ports(report),
    ]


UPB_V2 = DeviceSpec(
    drivers=("UPBv2",),
    model="Ultimate Powerbox v2",
    report=REPORT,
    slow=(POWER_BOOT, USB_BOOT),
    entities=_entities,
)
