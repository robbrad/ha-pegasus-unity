"""Devices on the optical train: flat panels, focusers, rotators, the filter wheel and the Scops OAG.

Nothing here moves anything: focusers and rotators get their readings and a Stop button. Moves belong to the
imaging software, which knows what the camera is doing.
"""

from __future__ import annotations

from collections.abc import Sequence

from homeassistant.components.binary_sensor import BinarySensorDeviceClass
from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.const import DEGREE

from ..api import Command, is_on
from .base import Description, DeviceSpec, Readings
from .parts import (
    Pick,
    as_number,
    assumed_switch,
    flag,
    halt,
    level,
    measurement,
    on_off,
    powered_since,
    reading,
    reboot,
    setting,
)

BRIGHTNESS = "Panel/Brightness"


def _brightness(path: str, pick: Pick) -> Description:
    return level(
        "brightness",
        path,
        pick,
        "the brightness",
        lambda value: Command("PUT", f"Panel/Brightness/{round(as_number(value))}"),
        minimum=1,
        maximum=100,
    )


def _flat(_: Readings) -> Sequence[Description]:
    # Unity cannot read whether the light is on, only its brightness.
    return [
        assumed_switch("panel", "the light", lambda on: Command("PUT", f"Panel/{on_off(on)}"), hidden=False),
        _brightness(BRIGHTNESS, lambda m: m["level"]),
        reboot(),
    ]


FLATMASTER = DeviceSpec(
    drivers=("FlatMaster", "FlatMaster250L", "FlatMasterWiFi"), model="FlatMaster", report=BRIGHTNESS, entities=_flat
)

NEO = "Report"


def _refuse_neo_dew(readings: Readings, _: object) -> str | None:
    if is_on(readings[NEO]["autoDewHeater"]):
        return "The dew heater cannot be set while automatic dew heating is on"
    return None


def _neo(_: Readings) -> Sequence[Description]:
    return [
        setting("panel", NEO, lambda m: m["panelState"], "the light", lambda on: Command("PUT", f"Panel/{on_off(on)}")),
        _brightness(NEO, lambda m: m["brightness"]["level"]),
        reading("cover", NEO, lambda m: str(m["coverState"]["state"]).lower(), measured=False),
        reading("cover_angle", NEO, lambda m: m["coverDegrees"], unit=DEGREE, digits=0),
        measurement("temperature", NEO, lambda m: m["temperature"], SensorDeviceClass.TEMPERATURE, 1),
        measurement("humidity", NEO, lambda m: m["humidity"], SensorDeviceClass.HUMIDITY, 0),
        measurement("dew_point", NEO, lambda m: m["dewPoint"], SensorDeviceClass.TEMPERATURE, 1),
        setting(
            "auto_heat",
            NEO,
            lambda m: m["autoDewHeater"],
            "automatic dew heating",
            lambda on: Command("PUT", f"AutoHeat/{on_off(on)}"),
        ),
        level(
            "dew_power",
            NEO,
            lambda m: m["dewPower"],
            "the dew heater",
            lambda value: Command("PUT", f"DewPower/{round(as_number(value))}"),
            refuse=_refuse_neo_dew,
            tolerance=1,
        ),
        powered_since(NEO, lambda m: m["upTime"]),
        reboot(),
    ]


FLATMASTER_NEO = DeviceSpec(drivers=("FlatMasterNeo",), model="FlatMaster Neo", report=NEO, entities=_neo)

POSITION, MOVING, TEMPERATURE = "Motor/Position", "Motor/Move/Status", "Environment/Temperature"


def _motor(drivers: tuple[str, ...], model: str, *, temperature: bool = True) -> DeviceSpec:
    def entities(_: Readings) -> Sequence[Description]:
        out: list[Description] = [
            reading("position", POSITION, lambda m: m["steps"], unit="steps", measured=False),
            flag("moving", MOVING, lambda m: m["isMoving"], device_class=BinarySensorDeviceClass.MOVING),
            halt("Motor/Halt"),
        ]
        if temperature:
            out.append(
                measurement("temperature", TEMPERATURE, lambda m: m["temperature"], SensorDeviceClass.TEMPERATURE, 1)
            )
        return out

    return DeviceSpec(
        drivers=drivers,
        model=model,
        report=POSITION,
        fast=(MOVING, TEMPERATURE) if temperature else (MOVING,),
        entities=entities,
    )


FOCUSERS = [
    _motor(("DMFC",), "Dual Motor Focus Controller"),
    _motor(("FocusCube",), "FocusCube 2"),
    _motor(("FocusCube3",), "FocusCube 3"),
    _motor(("FocusCubeZero",), "FocusCube Zero"),
    _motor(("XMC",), "External Motor Controller"),
    _motor(("ProdigyMF",), "Prodigy Microfocuser"),
    _motor(("ScopsOAG",), "Scops OAG", temperature=False),
]

ANGLE, ROTATING = "Position/Degrees", "Move/Status"


def _rotator(_: Readings) -> Sequence[Description]:
    return [
        reading("angle", ANGLE, lambda m: m["degrees"], unit=DEGREE, digits=2, measured=False),
        flag("moving", ROTATING, lambda m: m["isMoving"], device_class=BinarySensorDeviceClass.MOVING),
        flag("derotation", "Derotation", lambda m: m["on"]),
        halt("Halt", "stop the rotator"),
    ]


FALCON = DeviceSpec(
    drivers=("Falcon", "FalconV2"),
    model="Falcon rotator",
    report=ANGLE,
    fast=(ROTATING, "Derotation"),
    entities=_rotator,
)


def _wheel(_: Readings) -> Sequence[Description]:
    # The wheel has no stop: a move is short, and only the imaging software should start one.
    return [
        reading("filter", "Position", lambda m: m["position"], measured=False),
        flag("moving", "Status", lambda m: m["isMoving"], device_class=BinarySensorDeviceClass.MOVING),
    ]


INDIGO = DeviceSpec(
    drivers=("Indigo",), model="Indigo filter wheel", report="Position", fast=("Status",), entities=_wheel
)
