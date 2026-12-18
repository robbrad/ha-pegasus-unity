"""Readings-only devices that look at the sky: the Uranus meteo sensor and the NYX mounts.

The mounts are read only on purpose: Home Assistant must not move a telescope. Unity also gives no way to read
whether a mount is tracking or parked, only where it points.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from homeassistant.components.binary_sensor import BinarySensorDeviceClass
from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.const import (
    DEGREE,
    LIGHT_LUX,
    PERCENTAGE,
    UnitOfElectricPotential,
    UnitOfLength,
    UnitOfPressure,
    UnitOfTime,
)

from ..api import Message
from .base import Description, DeviceSpec, Readings
from .parts import flag, measurement, reading

URANUS_REPORT = "Report"


def _uranus(path: str) -> Callable[[Readings], Sequence[Description]]:
    def entities(_: Readings) -> Sequence[Description]:
        return [
            measurement(
                "temperature", path, lambda m: m["temperature"]["temperature"], SensorDeviceClass.TEMPERATURE, 1
            ),
            measurement("humidity", path, lambda m: m["relativeHumidity"]["percentage"], SensorDeviceClass.HUMIDITY, 0),
            measurement("dew_point", path, lambda m: m["dewPoint"]["temperature"], SensorDeviceClass.TEMPERATURE, 1),
            measurement(
                "pressure",
                path,
                lambda m: m["relativePressure"]["hPa"],
                SensorDeviceClass.ATMOSPHERIC_PRESSURE,
                1,
                unit=UnitOfPressure.HPA,
            ),
            reading("sky_quality", path, lambda m: m["skyQuality"]["mpsas"], unit="mag/arcsec²", digits=2),
            reading("limiting_magnitude", path, lambda m: m["nelm"]["vMag"], unit="mag", digits=1),
            measurement(
                "illuminance", path, lambda m: m["illuminance"]["lux"], SensorDeviceClass.ILLUMINANCE, 2, unit=LIGHT_LUX
            ),
            reading("cloud_cover", path, lambda m: m["cloudCoverage"]["percentage"], unit=PERCENTAGE, digits=0),
            measurement(
                "sky_temperature", path, lambda m: m["skyTemperature"]["temperature"], SensorDeviceClass.TEMPERATURE, 1
            ),
            measurement(
                "sky_temperature_difference",
                path,
                lambda m: m["temperatureDifference"]["temperature"],
                SensorDeviceClass.TEMPERATURE,
                1,
            ),
            flag(
                "gps_fix",
                path,
                lambda m: m["isGpsFixed"],
                device_class=BinarySensorDeviceClass.CONNECTIVITY,
                diagnostic=True,
            ),
            reading("satellites", path, lambda m: m["totalSatellites"], diagnostic=True, measured=False),
        ]

    return entities


URANUS = DeviceSpec(
    drivers=("Uranus",), model="Uranus meteo sensor", report=URANUS_REPORT, entities=_uranus(URANUS_REPORT)
)

RA, DEC, ALT, AZ = "RightAscension", "Declination", "Altitude", "Azimuth"
MODE, VOLTAGE, LEVELLER, SIDEREAL = "Mode", "Voltage", "Leveller", "SiderealTime"
MOUNT_URANUS = "UranusAggregateReport"


def _decimal_degrees(message: Message) -> object:
    return message["dd"]["decimalDegree"]


def _mount(readings: Readings) -> Sequence[Description]:
    out: list[Description] = [
        reading(
            "right_ascension", RA, lambda m: m["dh"]["decimalHours"], unit=UnitOfTime.HOURS, digits=4, measured=False
        ),
        reading("declination", DEC, _decimal_degrees, unit=DEGREE, digits=3, measured=False),
        reading("altitude", ALT, _decimal_degrees, unit=DEGREE, digits=2),
        reading("azimuth", AZ, _decimal_degrees, unit=DEGREE, digits=2, measured=False),
        reading("sidereal_time", SIDEREAL, lambda m: m["hms"]["standardFormat"], diagnostic=True, measured=False),
        reading("mount_mode", MODE, lambda m: m["mode"], measured=False),
        measurement(
            "voltage", VOLTAGE, lambda m: m["volt"], SensorDeviceClass.VOLTAGE, 1, unit=UnitOfElectricPotential.VOLT
        ),
        reading("pitch", LEVELLER, lambda m: m["pitch"], unit=DEGREE, digits=2, diagnostic=True),
        reading("roll", LEVELLER, lambda m: m["roll"], unit=DEGREE, digits=2, diagnostic=True),
    ]
    if MOUNT_URANUS in readings:  # only with a Uranus plugged into the mount
        out += [*_uranus(MOUNT_URANUS)(readings)]
        out.append(
            reading(
                "site_altitude",
                MOUNT_URANUS,
                lambda m: m["altitude"]["meters"],
                unit=UnitOfLength.METERS,
                diagnostic=True,
                enabled=False,
            )
        )
    return out


NYX = DeviceSpec(
    drivers=("NYX88", "NYX101", "NYX101Pro", "NYX120"),
    model="NYX mount",
    report=RA,
    fast=(DEC, ALT, AZ, SIDEREAL, MOUNT_URANUS),
    slow=(MODE, VOLTAGE, LEVELLER),
    entities=_mount,
)
