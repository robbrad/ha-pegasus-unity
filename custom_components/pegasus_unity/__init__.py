"""Pegasus Astro Pocket Powerbox Advance, through the Unity server on the imaging computer."""

from __future__ import annotations

from homeassistant.const import CONF_HOST, CONF_PORT, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import DeviceEntry

from .api import UnityClient
from .const import DOMAIN
from .coordinator import UnityConfigEntry, UnityCoordinator

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]


async def async_setup_entry(hass: HomeAssistant, entry: UnityConfigEntry) -> bool:
    """Set up one Unity server."""
    client = UnityClient(async_get_clientsession(hass), entry.data[CONF_HOST], entry.data[CONF_PORT])
    coordinator = UnityCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: UnityConfigEntry) -> bool:
    """Unload a Unity server."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: UnityConfigEntry, device: DeviceEntry
) -> bool:
    """Let the user delete a box that Unity no longer knows."""
    return not any((DOMAIN, serial) in device.identifiers for serial in entry.runtime_data.data or {})
