"""Diagnostics download, without the address."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.core import HomeAssistant

from .coordinator import UnityConfigEntry


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: UnityConfigEntry) -> dict[str, Any]:
    """Return the options and the latest readings."""
    coordinator = entry.runtime_data
    boxes = []
    for state in (coordinator.data or {}).values():
        data = asdict(state)
        for field in ("key", "serial"):
            data["box"][field] = "**REDACTED**"
        data["report"]["uptime"] = str(state.report.uptime)
        boxes.append(data)
    return {"options": dict(entry.options), "last_update_success": coordinator.last_update_success, "boxes": boxes}
