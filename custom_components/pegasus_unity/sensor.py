"""Readings of a power box."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorEntityDescription, SensorStateClass
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfPower,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .api import DEW_PORTS, Report
from .coordinator import UnityConfigEntry, UnityCoordinator
from .entity import BoxEntity, add_for_each_box

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class ReportSensorDescription(SensorEntityDescription):
    """A sensor with a value from the report."""

    value: Callable[[Report], float | None]


def _measurement(
    key: str, device_class: SensorDeviceClass, unit: str, digits: int, value: Callable[[Report], float | None]
) -> ReportSensorDescription:
    return ReportSensorDescription(
        key=key,
        device_class=device_class,
        native_unit_of_measurement=unit,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=digits,
        value=value,
    )


# No energy sensor: Unity multiplies the charge by the voltage of the moment, so its total can go down.
SENSORS = (
    _measurement("voltage", SensorDeviceClass.VOLTAGE, UnitOfElectricPotential.VOLT, 1, lambda r: r.voltage),
    _measurement("current", SensorDeviceClass.CURRENT, UnitOfElectricCurrent.AMPERE, 2, lambda r: r.current),
    _measurement("hub_current", SensorDeviceClass.CURRENT, UnitOfElectricCurrent.AMPERE, 1, lambda r: r.hub_current),
    _measurement("power", SensorDeviceClass.POWER, UnitOfPower.WATT, 0, lambda r: r.power),
    _measurement("temperature", SensorDeviceClass.TEMPERATURE, UnitOfTemperature.CELSIUS, 1, lambda r: r.temperature),
    _measurement("humidity", SensorDeviceClass.HUMIDITY, PERCENTAGE, 0, lambda r: r.humidity),
    _measurement("dew_point", SensorDeviceClass.TEMPERATURE, UnitOfTemperature.CELSIUS, 1, lambda r: r.dew_point),
    *(
        _measurement(
            f"dew_{port}_current",
            SensorDeviceClass.CURRENT,
            UnitOfElectricCurrent.AMPERE,
            1,
            lambda r, port=port: r.dew[port].current if port in r.dew else None,
        )
        for port in DEW_PORTS
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: UnityConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the sensors of every box."""
    add_for_each_box(
        entry,
        async_add_entities,
        lambda coordinator, serial: [
            *(ReportSensor(coordinator, serial, description) for description in SENSORS),
            PoweredSinceSensor(coordinator, serial),
        ],
    )


class ReportSensor(BoxEntity, SensorEntity):
    """A value from the report."""

    entity_description: ReportSensorDescription

    def __init__(self, coordinator: UnityCoordinator, serial: str, description: ReportSensorDescription) -> None:
        """Create the sensor."""
        super().__init__(coordinator, serial, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> float | None:
        """The value."""
        return self.entity_description.value(self.report)


class PoweredSinceSensor(BoxEntity, SensorEntity):
    """When the box last started. A new time without a reason means that its power dropped out."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: UnityCoordinator, serial: str) -> None:
        """Create the sensor."""
        super().__init__(coordinator, serial, "powered_since")
        self._since: datetime | None = None

    @property
    def native_value(self) -> datetime | None:
        """The start time, kept steady because the box's clock drifts a little."""
        if (uptime := self.report.uptime) is None:
            return None
        since = dt_util.utcnow().replace(microsecond=0) - uptime
        if self._since is None or abs(since - self._since) > timedelta(minutes=2):
            self._since = since
        return self._since
