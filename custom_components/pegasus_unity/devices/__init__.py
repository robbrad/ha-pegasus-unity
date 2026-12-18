"""Every kind of device the integration knows, by Unity's driver name."""

from __future__ import annotations

from .base import DeviceSpec
from .ppb import PPBA

SPECS: tuple[DeviceSpec, ...] = (PPBA,)

BY_DRIVER: dict[str, DeviceSpec] = {driver: spec for spec in SPECS for driver in spec.drivers}
