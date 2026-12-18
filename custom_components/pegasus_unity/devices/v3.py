"""Ultimate Powerbox v3 and Pocket Powerbox Advance Gen 3.

Both report every port separately in one report: power ports (some with a level), USB ports, dew heaters with their
own automatic control, adjustable outputs and a focuser motor port.
"""

from __future__ import annotations

from collections.abc import Sequence

from homeassistant.components.binary_sensor import BinarySensorDeviceClass
from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.const import UnitOfElectricPotential

from ..api import Command, Message, is_on
from .base import Description, DeviceSpec, Guard, Readings
from .parts import (
    as_number,
    assumed_switch,
    boot_setting,
    by_number,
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
    setting,
)

REPORT = "Report"
FIRST_LEVEL_PORT = 3  # ports 1 and 2 only switch on and off


def _hub(report: Message, name: str) -> list[Message]:
    return list(report[name]["hub"])


def _numbers(readings: Readings, name: str) -> list[int]:
    return sorted(int(item["portNumber"]) for item in _hub(readings[REPORT], name))


def _pwm(report: Message, port: int) -> Message:
    return by_number(_hub(report, "pwmHubStatus"), port)


def _usb(report: Message, port: int) -> Message:
    return by_number(_hub(report, "usbHubStatus"), port)


def _dew(report: Message, port: int) -> Message:
    return by_number(_hub(report, "dewHubStatus"), port)


def _pwm_command(port: int, value: object) -> Command:
    percent = round(as_number(value))
    if not 0 <= percent <= 100:
        raise ValueError(f"power port {port} cannot be set to {percent} %")
    return Command("PUT", f"PWM/{port}/Off" if percent == 0 else f"PWM/{port}/{percent}")


def _dew_command(port: int, value: object) -> Command:
    percent = round(as_number(value))
    if not 0 <= percent <= 100:
        raise ValueError(f"dew heater {port} cannot be set to {percent} %")
    return Command("PUT", f"Dew/{port}/{percent}")


def _refuse_dew(readings: Readings, port: int) -> str | None:
    if is_on(_dew(readings[REPORT], port)["autoDew"]):
        return f"dew heater {port} cannot be set while its automatic dew control is on"
    return None


def _adjustable(key: str, name: str, what: str, lowest: int, highest: int) -> list[Description]:
    """An adjustable output: its switch, its voltage (changed only while it is off) and its power-up setting."""

    def refuse(readings: Readings, _: object) -> str | None:
        if is_on(readings[REPORT][key]["state"]):
            return f"Switch {what} off before changing its voltage"
        return None

    def set_voltage(value: object) -> Command:
        volts = round(as_number(value))
        if not lowest <= volts <= highest:
            raise ValueError(f"{volts} V is not possible")
        return Command("PUT", f"Adjustable/{name}/Voltage/{volts}")

    return [
        output(
            key, REPORT, lambda m: m[key]["state"], what, lambda on: Command("PUT", f"Adjustable/{name}/{on_off(on)}")
        ),
        level(
            f"{key}_voltage",
            REPORT,
            lambda m: m[key]["voltage"],
            f"the voltage of {what}",
            set_voltage,
            minimum=lowest,
            maximum=highest,
            unit=UnitOfElectricPotential.VOLT,
            guard=Guard.ALWAYS,
            refuse=refuse,
            config=True,
        ),
        boot_setting(
            f"{key}_boot",
            REPORT,
            lambda m: m[key]["bootStrap"],
            what,
            lambda on: Command("PUT", f"Adjustable/{name}/Bootstrap/{on_off(on)}"),
        ),
    ]


def _power_ports(readings: Readings) -> list[Description]:
    out: list[Description] = []
    for port in _numbers(readings, "pwmHubStatus"):
        names = {"port": str(port)}
        out += [
            output(
                f"port_{port}",
                REPORT,
                lambda m, p=port: as_number(_pwm(m, p)["level"]) > 0,
                f"power port {port}",
                lambda on, p=port: Command("PUT", f"PWM/{p}/{on_off(on)}"),
                translation_key="power_port",
                placeholders=names,
            ),
            measurement(
                f"port_{port}_current",
                REPORT,
                lambda m, p=port: _pwm(m, p)["current"],
                SensorDeviceClass.CURRENT,
                2,
                translation_key="power_port_current",
                placeholders=names,
            ),
            problem(
                f"port_{port}_overload",
                REPORT,
                lambda m, p=port: _pwm(m, p)["isOverCurrent"],
                translation_key="power_port_overload",
                placeholders=names,
            ),
            boot_setting(
                f"port_{port}_boot",
                REPORT,
                lambda m, p=port: _pwm(m, p)["bootStrap"],
                f"power port {port}",
                lambda on, p=port: Command("PUT", f"PWM/{p}/Bootstrap/{on_off(on)}"),
                translation_key="power_port_boot",
                placeholders=names,
            ),
        ]
        if port >= FIRST_LEVEL_PORT:
            out.append(
                level(
                    f"port_{port}_level",
                    REPORT,
                    lambda m, p=port: _pwm(m, p)["level"],
                    f"power port {port}",
                    lambda value, p=port: _pwm_command(p, value),
                    guard=Guard.TURNING_OFF,
                    tolerance=1,
                    translation_key="power_port_level",
                    placeholders=names,
                )
            )
    return out


def _usb_ports(readings: Readings) -> list[Description]:
    out: list[Description] = []
    for port in _numbers(readings, "usbHubStatus"):
        names = {"port": str(port)}
        out += [
            output(
                f"usb_{port}",
                REPORT,
                lambda m, p=port: _usb(m, p)["switch"],
                f"USB port {port}",
                lambda on, p=port: Command("PUT", f"USB/{p}/{on_off(on)}"),
                translation_key="usb_port",
                placeholders=names,
                outlet=False,
            ),
            boot_setting(
                f"usb_{port}_boot",
                REPORT,
                lambda m, p=port: _usb(m, p)["bootStrap"],
                f"USB port {port}",
                lambda on, p=port: Command("PUT", f"USB/{p}/Bootstrap/{on_off(on)}"),
                translation_key="usb_port_boot",
                placeholders=names,
            ),
        ]
    return out


def _dew_ports(readings: Readings) -> list[Description]:
    out: list[Description] = []
    for port in _numbers(readings, "dewHubStatus"):
        names = {"port": str(port)}
        out += [
            level(
                f"dew_{port}_level",
                REPORT,
                lambda m, p=port: _dew(m, p)["power"],
                f"dew heater {port}",
                lambda value, p=port: _dew_command(p, value),
                refuse=lambda r, _, p=port: _refuse_dew(r, p),
                tolerance=1,
                translation_key="dew_level",
                placeholders=names,
            ),
            setting(
                f"dew_{port}_auto",
                REPORT,
                lambda m, p=port: _dew(m, p)["autoDew"],
                f"automatic control of dew heater {port}",
                lambda on, p=port: Command("PUT", f"Dew/Auto/{p}/{on_off(on)}"),
                translation_key="dew_auto",
                placeholders=names,
            ),
        ]
    return out


def _entities(readings: Readings, *, boost: bool, relay: bool, buck: tuple[int, int]) -> Sequence[Description]:
    out: list[Description] = [
        measurement("voltage", REPORT, lambda m: m["voltage"], SensorDeviceClass.VOLTAGE, 1),
        measurement("current", REPORT, lambda m: m["current"], SensorDeviceClass.CURRENT, 2),
        measurement("power", REPORT, lambda m: m["power"], SensorDeviceClass.POWER, 0),
        measurement("temperature", REPORT, lambda m: m["temperature"], SensorDeviceClass.TEMPERATURE, 1),
        measurement("humidity", REPORT, lambda m: m["humidity"], SensorDeviceClass.HUMIDITY, 0),
        measurement("dew_point", REPORT, lambda m: m["dewPoint"], SensorDeviceClass.TEMPERATURE, 1),
        powered_since(REPORT, lambda m: m["upTime"]),
        level(
            "aggressiveness",
            REPORT,
            lambda m: m["dewHubStatus"]["aggressiveness"]["level"],
            "the aggressiveness",
            lambda value: Command("POST", f"Dew/Auto/{round(as_number(value))}"),
            minimum=1,
            maximum=10,
            unit=None,
            config=True,
        ),
        reading("motor_position", REPORT, lambda m: m["motorPosition"]["steps"], unit="steps"),
        flag(
            "motor_moving",
            REPORT,
            lambda m: m["motorMoveStatus"]["isMoving"],
            device_class=BinarySensorDeviceClass.MOVING,
        ),
        halt("Motor/Halt"),
        assumed_switch("led", "the light", lambda on: Command("POST", f"Led/{on_off(on)}")),
        reboot(),
        *_power_ports(readings),
        *_usb_ports(readings),
        *_dew_ports(readings),
        *_adjustable("buck", "Buck", "the buck output", *buck),
    ]
    if boost:
        out += _adjustable("boost", "Boost", "the boost output", 12, 24)
    if relay:
        out += [
            output(
                "relay",
                REPORT,
                lambda m: m["relay"]["state"],
                "the relay",
                lambda on: Command("PUT", f"Relay/{on_off(on)}"),
            ),
            boot_setting(
                "relay_boot",
                REPORT,
                lambda m: m["relay"]["bootStrap"],
                "the relay",
                lambda on: Command("PUT", f"Relay/Bootstrap/{on_off(on)}"),
            ),
        ]
    return out


UPB_V3 = DeviceSpec(
    drivers=("UPBv3",),
    model="Ultimate Powerbox v3",
    report=REPORT,
    entities=lambda r: _entities(r, boost=True, relay=True, buck=(3, 12)),
)
PPBA_GEN3 = DeviceSpec(
    drivers=("PPBAdvanceV3",),
    model="Pocket Powerbox Advance Gen 3",
    report=REPORT,
    entities=lambda r: _entities(r, boost=False, relay=False, buck=(5, 19)),
)
