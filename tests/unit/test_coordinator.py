"""Fast tests of how the coordinator keeps settings."""

from __future__ import annotations

import asyncio
from unittest.mock import patch

from homeassistant.core import HomeAssistant

from custom_components.pegasus_unity.api import Device, Message
from custom_components.pegasus_unity.coordinator import UnityCoordinator
from custom_components.pegasus_unity.devices import ppb

BOX = Device(key="k", serial="A", driver="PPBAdvance", model="m", name="Scope A", firmware=None, revision=None)


class SlowBox:
    """Answers with the automatic dew control as it was when asked, once let go."""

    def __init__(self) -> None:
        self.auto = "OFF"
        self.asked = asyncio.Event()
        self.let_go = asyncio.Event()

    async def get_devices(self, _: object) -> list[Device]:
        return [BOX]

    async def read(self, _: Device, path: str) -> Message:
        state = self.auto
        if path == ppb.AUTO:
            self.asked.set()
            await self.let_go.wait()
        return {"switch": {"state": state}}


def test_poll_begun_before_a_command_does_not_bring_back_old_settings(tmp_path):
    async def scenario() -> str:
        hass = HomeAssistant(str(tmp_path))
        box = SlowBox()
        with patch("homeassistant.helpers.frame.report_usage"):
            coordinator = UnityCoordinator(hass, None, box)
        poll = asyncio.create_task(coordinator._async_update_data())
        await box.asked.wait()
        box.auto = "ON"
        coordinator.forget_settings("A")
        box.let_go.set()
        await poll
        refreshed = await coordinator._async_update_data()
        await hass.async_stop(force=True)
        return refreshed["A"].readings[ppb.AUTO]["switch"]["state"]

    assert asyncio.run(scenario()) == "ON"
