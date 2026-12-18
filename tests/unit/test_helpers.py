"""Fast tests of the small pieces that every device spec relies on."""

from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest

from custom_components.pegasus_unity.api import Command, Device, is_on, parse_uptime
from custom_components.pegasus_unity.devices import accessories, ppb, v3
from custom_components.pegasus_unity.devices.parts import as_number, as_state, by_port, level
from custom_components.pegasus_unity.entity import _confirmation


def test_parse_uptime_with_days_returns_whole_timedelta():
    text = "13.20:23:55.0220000"

    uptime = parse_uptime(text)

    assert uptime == timedelta(days=13, hours=20, minutes=23, seconds=55)


def test_parse_uptime_without_days_returns_hours_minutes_seconds():
    text = "00:00:01.0000000"

    uptime = parse_uptime(text)

    assert uptime == timedelta(seconds=1)


def test_parse_uptime_with_nonsense_returns_none():
    text = "yesterday"

    uptime = parse_uptime(text)

    assert uptime is None


def test_is_on_with_lower_case_state_reads_it():
    switch = {"state": "on"}

    result = is_on(switch)

    assert result is True


def test_is_on_with_unknown_state_raises_value_error():
    switch = {"state": "MAYBE"}

    with pytest.raises(ValueError, match="MAYBE"):
        is_on(switch)


def test_as_number_with_numeric_text_returns_float():
    value = "12.5"

    number = as_number(value)

    assert number == 12.5


def test_as_number_with_bool_raises_type_error():
    value = True

    with pytest.raises(TypeError):
        as_number(value)


def test_as_state_with_unity_switch_returns_bool():
    value = {"state": "OFF"}

    state = as_state(value)

    assert state is False


def test_as_state_with_text_raises_type_error():
    value = "ON"

    with pytest.raises(TypeError):
        as_state(value)


def test_by_port_with_missing_port_raises_key_error():
    items = [{"port": {"number": 1}}, {"port": {"number": 2}}]

    with pytest.raises(KeyError):
        by_port(items, 3)


def test_ppba_voltage_reads_json_inside_json():
    message = {"root": {"PowerVariablePortState": '{"Voltage":9,"MessageType":"PowerVariablePortState"}'}}

    volts = ppb._voltage(message)

    assert volts == 9


def test_ppba_select_voltage_with_supported_option_posts_it():
    option = "5 V"

    command = ppb._select_voltage(option)

    assert command == Command("POST", "Power/Variable/5")


def test_ppba_select_voltage_with_unsupported_option_raises_value_error():
    option = "13 V"

    with pytest.raises(ValueError, match="13 V"):
        ppb._select_voltage(option)


def test_ppba_dew_level_with_automatic_control_on_is_refused():
    readings = {ppb.AUTO: {"switch": {"state": "ON"}}}

    reason = ppb._refuse_dew_level(readings, 1)

    assert reason is not None
    assert "automatic dew control is on" in reason


def test_ppba_dew_level_without_settings_is_refused():
    readings = {}

    reason = ppb._refuse_dew_level(readings, 2)

    assert reason is not None
    assert "cannot be read" in reason


def test_ppba_dew_level_with_automatic_control_off_is_allowed():
    readings = {ppb.AUTO: {"switch": {"state": "OFF"}}}

    reason = ppb._refuse_dew_level(readings, 1)

    assert reason is None


def test_v3_power_port_level_zero_switches_the_port_off():
    value = 0

    command = v3._pwm_command(3, value)

    assert command == Command("PUT", "PWM/3/Off")


def test_v3_power_port_level_sets_the_level():
    value = 42.4

    command = v3._pwm_command(4, value)

    assert command == Command("PUT", "PWM/4/42")


def test_v3_power_port_level_above_100_raises_value_error():
    value = 101

    with pytest.raises(ValueError):
        v3._pwm_command(3, value)


def test_dewmaster_mode_is_matched_regardless_of_case():
    message = {"hub": [{"portNumber": 1, "autoDew": {"control": "SENSOR2"}}]}

    mode = accessories._mode(message, 1)

    assert mode == "Sensor2"


def test_dewmaster_unknown_mode_raises_value_error():
    message = {"hub": [{"portNumber": 1, "autoDew": {"control": "Turbo"}}]}

    with pytest.raises(ValueError, match="turbo"):
        accessories._mode(message, 1)


class FakeClient:
    """Answers reads with a fixed message."""

    def __init__(self, message: dict) -> None:
        self.message = message

    async def read(self, device: Device, path: str) -> dict:
        return self.message


DEVICE = Device(key="k", serial="S1", driver="UPBv3", model="m", name="", firmware=None, revision=None)
DEW = level("dew", "Report", lambda m: m["power"], "dew", lambda v: Command("PUT", f"Dew/1/{v}"), tolerance=1)


def test_confirmation_within_tolerance_counts_as_done():
    done = _confirmation(FakeClient({"power": 41}), DEVICE, DEW, 40)  # type: ignore[arg-type]

    confirmed = asyncio.run(done())

    assert confirmed is True


def test_confirmation_outside_tolerance_is_not_done():
    done = _confirmation(FakeClient({"power": 45}), DEVICE, DEW, 40)  # type: ignore[arg-type]

    confirmed = asyncio.run(done())

    assert confirmed is False
