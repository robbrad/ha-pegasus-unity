"""The building blocks that a device's spec is made of.

A spec says which paths of the device's driver to read, and which entities to make from the answers. Every entity
reads its value from the answers of the paths it names in `reads`, so a control can confirm a command by reading
just those paths again, and an entity is unavailable while one of them cannot be read.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from enum import Enum, auto

from homeassistant.components.binary_sensor import BinarySensorEntityDescription
from homeassistant.components.button import ButtonEntityDescription
from homeassistant.components.number import NumberEntityDescription
from homeassistant.components.select import SelectEntityDescription
from homeassistant.components.sensor import SensorEntityDescription
from homeassistant.components.switch import SwitchEntityDescription

from ..api import Command, Message

type Readings = Mapping[str, Message]
"""The latest answer of every path that could be read, by path."""


class Guard(Enum):
    """When the guard entities chosen under Configure block a control."""

    NEVER = auto()
    TURNING_OFF = auto()  # switching off or down to 0 cuts equipment off; switching on is always allowed
    ALWAYS = auto()


@dataclass(frozen=True, kw_only=True)
class Reading:
    """Where an entity's value comes from."""

    reads: tuple[str, ...]
    value: Callable[[Readings], object]
    placeholders: Mapping[str, str] | None = None  # fills {port} etc. in the translated name


@dataclass(frozen=True, kw_only=True)
class Control:
    """How an entity changes the device.

    command turns the wanted value into a request. Unless confirm is off, the command only counts once reading
    `reads` again gives the wanted value (within tolerance). refuse may give a reason why the wanted value must not
    be set now; it is asked with readings taken just before.
    """

    what: str  # "the 12 V outputs": for messages
    command: Callable[[object], Command]
    guard: Guard = Guard.NEVER
    refuse: Callable[[Readings, object], str | None] | None = None
    confirm: bool = True
    tolerance: float = 0


@dataclass(frozen=True, kw_only=True)
class PegasusSensorDescription(SensorEntityDescription, Reading):
    """A reading. A timedelta value is shown as the time at which the device last started."""


@dataclass(frozen=True, kw_only=True)
class PegasusBinarySensorDescription(BinarySensorEntityDescription, Reading):
    """A reading that is on or off."""


@dataclass(frozen=True, kw_only=True)
class PegasusSwitchDescription(SwitchEntityDescription, Reading, Control):
    """Something to switch on or off. With no reads, the state is assumed from the last command."""


@dataclass(frozen=True, kw_only=True)
class PegasusNumberDescription(NumberEntityDescription, Reading, Control):
    """A level to set."""


@dataclass(frozen=True, kw_only=True)
class PegasusSelectDescription(SelectEntityDescription, Reading, Control):
    """A choice. value gives one of options, command takes one."""


@dataclass(frozen=True, kw_only=True)
class PegasusButtonDescription(ButtonEntityDescription, Control):
    """An action. command is called with None."""

    placeholders: Mapping[str, str] | None = None


type Description = (
    PegasusSensorDescription
    | PegasusBinarySensorDescription
    | PegasusSwitchDescription
    | PegasusNumberDescription
    | PegasusSelectDescription
    | PegasusButtonDescription
)


@dataclass(frozen=True, kw_only=True)
class DeviceSpec:
    """What the integration knows about one kind of device.

    report is read at every update and must answer for the device to count as present. fast paths are read at
    every update too, slow paths about once a minute, because some devices answer them over a slow serial line.
    entities gets the first readings, so that a spec can make one entity per port that the device reports.
    """

    drivers: tuple[str, ...]  # Unity's driver names that this spec serves
    model: str
    report: str
    entities: Callable[[Readings], Sequence[Description]]
    fast: tuple[str, ...] = ()
    slow: tuple[str, ...] = ()
    experimental: bool = True  # built from Unity's API documentation, not yet tried on the real device
