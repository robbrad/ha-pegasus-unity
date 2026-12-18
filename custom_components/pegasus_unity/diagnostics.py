"""Diagnostics download, without the address, keys or serial numbers."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.core import HomeAssistant

from .coordinator import UnityConfigEntry

REDACTED = "**REDACTED**"


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: UnityConfigEntry) -> dict[str, Any]:
    """Return the options and the latest readings of every device."""
    coordinator = entry.runtime_data
    devices = []
    for state in (coordinator.data or {}).values():
        device = asdict(state.device) | {"key": REDACTED, "serial": REDACTED}
        devices.append({"device": device, "experimental": state.spec.experimental, "readings": state.readings})
    return {"options": dict(entry.options), "last_update_success": coordinator.last_update_success, "devices": devices}
