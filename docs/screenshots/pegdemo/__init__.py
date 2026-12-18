"""For screenshots only: runs the test's fake Unity server with named devices, and adds the integration."""

from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED

from .fake_unity import FakeUnity

NAMES = {"UPBv3": "Imaging rig", "Uranus": "Sky", "FocusCube3": "Focuser", "FlatMasterNeo": "Flat panel"}


async def async_setup(hass, config):
    fake = FakeUnity()
    fake.boxes[0].name, fake.boxes[1].name = "GT81", "APO140"
    b = fake.boxes[1]
    b.volts, b.dew, b.auto, b.adjustable = 13.4, {1: 51, 2: 51}, True, False
    for other in fake.others:
        if other.driver in NAMES:
            other.name, other.connected = NAMES[other.driver], True
    await fake.start()
    hass.data["pegdemo"] = fake

    async def add(_):
        if not hass.config_entries.async_entries("pegasus_unity"):
            flow = await hass.config_entries.flow.async_init("pegasus_unity", context={"source": SOURCE_USER})
            await hass.config_entries.flow.async_configure(flow["flow_id"], {"host": "127.0.0.1", "port": 32000})

    hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, add)
    return True
