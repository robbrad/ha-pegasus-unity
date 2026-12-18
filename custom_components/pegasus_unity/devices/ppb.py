"""Pocket Powerbox Advance (Gen 1 and 2), and the boxes whose Unity report looks the same:
Pocket Powerbox, Pocket Powerbox Micro and Saddle Powerbox.

All of them report one switch for the four 12 V outputs together, two dew heaters, and some of them an
adjustable output and USB ports.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass

from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.const import EntityCategory

from ..api import Command, Message, is_on
from .base import Description, DeviceSpec, Guard, PegasusSelectDescription, Readings
from .parts import (
    as_number,
    assumed_switch,
    boot_setting,
    level,
    measurement,
    on_off,
    output,
    powered_since,
    problem,
    reboot,
    setting,
)

REPORT = "Report"
AUTO = "Dew/Auto"
AGGRESSIVENESS = "Dew/Auto/Aggressiveness"
VARIABLE = "Power/Variable"
DSLR = "Power/DSLR"
VOLTAGES = (3, 5, 8, 9, 12)
LABELS = {1: "A", 2: "B"}  # as printed on the box


def dew_ports(readings: Readings) -> list[int]:
    """The dew heaters that the report lists."""
    return sorted(int(item["port"]["number"]) for item in readings[REPORT]["dewHubStatus"]["hub"])


def _dew(report: Message, port: int) -> Message:
    for item in report["dewHubStatus"]["hub"]:
        if int(item["port"]["number"]) == port:
            return item
    raise KeyError(port)


def _boot_state(message: Message) -> Message:
    # The dew outputs answer with "state", the others with "switch".
    return message["switch"] if "switch" in message else message["state"]


def _voltage(message: Message) -> int:
    # JSON inside JSON: {"root": {"PowerVariablePortState": "{\"Voltage\":12, ...}"}}
    return int(json.loads(message["root"]["PowerVariablePortState"])["Voltage"])


def _refuse_dew_level(readings: Readings, port: int) -> str | None:
    if AUTO not in readings:
        return f"dew heater {port} cannot be set while its settings cannot be read"
    if is_on(readings[AUTO]["switch"]):
        return f"dew heater {port} cannot be set while automatic dew control is on"
    return None


def _refuse_voltage(readings: Readings, _: object) -> str | None:
    if REPORT not in readings or is_on(readings[REPORT]["powerVariablePortStatus"]):
        return "Switch the adjustable output off before changing its voltage"
    return None


def _select_voltage(option: object) -> Command:
    volts = int(str(option).split()[0])
    if volts not in VOLTAGES:
        raise ValueError(f"{volts} V is not possible")
    return Command("POST", f"Power/Variable/{volts}")


def _set_dew(port: int, value: object) -> Command:
    percent = round(as_number(value))
    if not 0 <= percent <= 100:
        raise ValueError(f"dew heater {port} cannot be set to {percent} %")
    return Command("PUT", f"Dew/{port}/{percent}")


ADJUSTABLE_VOLTAGE = PegasusSelectDescription(
    key="adjustable_voltage",
    translation_key="adjustable_voltage",
    entity_category=EntityCategory.CONFIG,
    reads=(VARIABLE,),
    value=lambda r: f"{_voltage(r[VARIABLE])} V",
    options=[f"{volts} V" for volts in VOLTAGES],
    what="the voltage",
    command=_select_voltage,
    guard=Guard.ALWAYS,
    refuse=_refuse_voltage,
)


@dataclass(frozen=True, slots=True)
class Features:
    """What a box of this family has besides the 12 V outputs and the dew heaters."""

    adjustable: bool = False  # an adjustable output, with a power-up setting
    voltage: bool = False  # the adjustable output's voltage can be read, and so set safely
    usb: bool = False  # USB ports that switch together
    dslr: bool = False  # a camera power output
    hub_boot: bool = False  # a power-up setting for the 12 V outputs
    dew_boot: bool = False  # a power-up setting for the dew heaters


def _spec(drivers: tuple[str, ...], model: str, features: Features, *, experimental: bool = True) -> DeviceSpec:
    slow = [AUTO, AGGRESSIVENESS]
    slow += [VARIABLE] if features.voltage else []
    slow += ["Power/Hub/Bootstrap"] if features.hub_boot else []
    slow += ["Power/Variable/Bootstrap"] if features.adjustable else []
    slow += ["Dew/Hub/Bootstrap"] if features.dew_boot else []
    return DeviceSpec(
        drivers=drivers,
        model=model,
        report=REPORT,
        fast=(DSLR,) if features.dslr else (),
        slow=tuple(slow),
        entities=lambda r: _entities(r, features),
        experimental=experimental,
    )


def _entities(readings: Readings, features: Features) -> Sequence[Description]:
    ports = dew_ports(readings)
    report = REPORT
    out: list[Description] = [
        measurement("voltage", report, lambda m: m["voltage"], SensorDeviceClass.VOLTAGE, 1),
        measurement("current", report, lambda m: m["current"], SensorDeviceClass.CURRENT, 2),
        measurement("hub_current", report, lambda m: m["quadCurrent"], SensorDeviceClass.CURRENT, 1),
        measurement("power", report, lambda m: m["power"], SensorDeviceClass.POWER, 0),
        measurement("temperature", report, lambda m: m["temperature"], SensorDeviceClass.TEMPERATURE, 1),
        measurement("humidity", report, lambda m: m["humidity"], SensorDeviceClass.HUMIDITY, 0),
        measurement("dew_point", report, lambda m: m["dewPoint"], SensorDeviceClass.TEMPERATURE, 1),
        # No energy sensor: Unity multiplies the charge by the voltage of the moment, so its total can go down.
        powered_since(report, lambda m: m["upTime"]),
        problem("overload", report, lambda m: m["isOverCurrent"]),
        output(
            "hub",
            report,
            lambda m: m["powerHubStatus"],
            "the 12 V outputs",
            lambda on: Command("PUT", f"Power/Hub/{on_off(on)}"),
        ),
        setting(
            "auto_dew",
            AUTO,
            lambda m: m["switch"],
            "automatic dew control",
            lambda on: Command("POST", f"Dew/Auto/{on_off(on)}"),
        ),
        level(
            "aggressiveness",
            AGGRESSIVENESS,
            lambda m: m["level"],
            "the aggressiveness",
            lambda value: Command("POST", f"Dew/Auto/Aggressiveness/{value}"),
            minimum=1,
            maximum=10,
            unit=None,
            config=True,
        ),
        assumed_switch("led", "the light", lambda on: Command("POST", f"Led/{on_off(on)}")),
        reboot(),
    ]
    for port in ports:
        out += [
            measurement(
                f"dew_{port}_current",
                report,
                lambda m, p=port: _dew(m, p)["current"]["value"],
                SensorDeviceClass.CURRENT,
                1,
                translation_key="dew_current",
                placeholders={"port": LABELS.get(port, str(port))},
            ),
            problem(
                f"dew_{port}_overload",
                report,
                lambda m, p=port: _dew(m, p)["current"]["isOverCurrent"],
                translation_key="dew_overload",
                placeholders={"port": LABELS.get(port, str(port))},
            ),
            level(
                f"dew_{port}_level",
                report,
                lambda m, p=port: _dew(m, p)["port"]["power"],
                f"dew heater {port}",
                lambda value, p=port: _set_dew(p, value),
                refuse=lambda r, _, p=port: _refuse_dew_level(r, p),
                tolerance=1,  # the box works in coarser steps
                translation_key="dew_level",
                placeholders={"port": LABELS.get(port, str(port))},
            ),
        ]
    if features.hub_boot:
        out.append(
            boot_setting(
                "hub_boot",
                "Power/Hub/Bootstrap",
                _boot_state,
                "the 12 V outputs",
                lambda on: Command("POST", f"Power/Hub/Bootstrap/{on_off(on)}"),
            )
        )
    if features.dew_boot:
        out.append(
            boot_setting(
                "dew_boot",
                "Dew/Hub/Bootstrap",
                _boot_state,
                "the dew heaters",
                lambda on: Command("POST", f"Dew/Hub/Bootstrap/{on_off(on)}"),
            )
        )
    if features.adjustable:
        out += [
            output(
                "adjustable",
                report,
                lambda m: m["powerVariablePortStatus"],
                "the adjustable output",
                lambda on: Command("PUT", f"Power/Variable/{on_off(on)}"),
            ),
            boot_setting(
                "adjustable_boot",
                "Power/Variable/Bootstrap",
                _boot_state,
                "the adjustable output",
                lambda on: Command("POST", f"Power/Variable/Bootstrap/{on_off(on)}"),
            ),
        ]
    if features.voltage:
        out.append(ADJUSTABLE_VOLTAGE)
    if features.dslr:
        out.append(
            output(
                "dslr",
                DSLR,
                lambda m: m["switch"],
                "the camera output",
                lambda on: Command("PUT", f"Power/DSLR/{on_off(on)}"),
            )
        )
    if features.usb:
        out.append(
            output(
                "usb",
                report,
                lambda m: m["ppbA_DualUSB2Status"],
                "the USB ports",
                lambda on: Command("PUT", f"DualUSB2/{on_off(on)}"),
                outlet=False,
            )
        )
    return out


PPBA = _spec(
    ("PPBAdvance",),
    "Pocket Powerbox Advance",
    Features(adjustable=True, voltage=True, usb=True, hub_boot=True, dew_boot=True),
    experimental=False,
)
PPB = _spec(("PPB",), "Pocket Powerbox", Features(dslr=True))
# The Micro's voltage cannot be read back, so it is not offered: a wrong one can destroy equipment.
PPB_MICRO = _spec(("PPBMicro",), "Pocket Powerbox Micro", Features(adjustable=True, hub_boot=True))
# Its separately switchable ports are not numbered in Unity's documentation, so only the shared controls are offered.
SADDLE = _spec(("SaddlePowerBox",), "Saddle Powerbox", Features(hub_boot=True))
