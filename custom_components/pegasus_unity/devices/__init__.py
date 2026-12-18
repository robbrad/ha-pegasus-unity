"""Every kind of device the integration knows, by Unity's driver name."""

from __future__ import annotations

from .accessories import DEWMASTER2, USB_CONTROL_HUB
from .base import DeviceSpec
from .optics import FALCON, FLATMASTER, FLATMASTER_NEO, FOCUSERS, INDIGO
from .ppb import PPB, PPB_MICRO, PPBA, SADDLE
from .sky import NYX, URANUS
from .upb2 import UPB_V2
from .v3 import PPBA_GEN3, UPB_V3

SPECS: tuple[DeviceSpec, ...] = (
    PPBA,
    PPB,
    PPB_MICRO,
    SADDLE,
    PPBA_GEN3,
    UPB_V2,
    UPB_V3,
    DEWMASTER2,
    USB_CONTROL_HUB,
    URANUS,
    FLATMASTER,
    FLATMASTER_NEO,
    *FOCUSERS,
    FALCON,
    INDIGO,
    NYX,
)

BY_DRIVER: dict[str, DeviceSpec] = {driver: spec for spec in SPECS for driver in spec.drivers}
