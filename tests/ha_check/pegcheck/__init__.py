"""Runs inside a throw-away Home Assistant: sets the integration up against the fake server and tries everything."""

import asyncio
import json
import traceback
from datetime import timedelta
from pathlib import Path

from homeassistant.config_entries import SOURCE_RECONFIGURE, SOURCE_USER, ConfigEntryState
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util import dt as dt_util

from .fake_unity import FakeUnity

D = "pegasus_unity"
RESULTS = []
RESULT_FILE = open("/out/result.txt", "a", buffering=1)


def check(name, ok, info=""):
    RESULTS.append(bool(ok))
    RESULT_FILE.write(f"{'ok  ' if ok else 'FAIL'} {name} {'' if ok else info}\n")


async def async_setup(hass, config):
    async def go(_):
        try:
            await run(hass)
        except Exception:
            check("no crash", False, traceback.format_exc())
        check(f"=== {sum(RESULTS)} of {len(RESULTS)} passed", all(RESULTS))
        await hass.async_stop()

    hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, lambda e: hass.loop.call_soon_threadsafe(lambda: hass.async_create_task(go(e))))
    return True


async def run(hass):
    fake = FakeUnity()
    a, b = fake.boxes
    flow = hass.config_entries.flow
    data = {"host": " 127.0.0.1 ", "port": 32000}

    async def user(d=data):
        r = await flow.async_init(D, context={"source": SOURCE_USER})
        check("form shown", r["type"] == "form", r)
        return await flow.async_configure(r["flow_id"], dict(d))

    r = await user()
    check("server off: cannot_connect", r.get("errors") == {"base": "cannot_connect"}, r)
    await fake.start()
    fake.mode = "html"
    r = await user()
    check("other web server: not_unity", r.get("errors") == {"base": "not_unity"}, r)
    fake.mode = "ok"
    a.connected = b.connected = False
    r = await user()
    check("no devices", r.get("errors") == {"base": "no_devices"}, r)
    a.connected = True  # the second box turns up later
    r = await flow.async_configure(r["flow_id"], dict(data))
    check("entry created", r["type"] == "create_entry" and r["data"] == {"host": "127.0.0.1", "port": 32000}, r)
    await hass.async_block_till_done()
    entry = r["result"]
    check("entry loaded", entry.state is ConfigEntryState.LOADED, entry.state)
    r = await user()
    check("same server twice refused", r.get("reason") == "already_configured", r)
    c = entry.runtime_data
    reg = er.async_get(hass)

    def eid(box, key):
        for e in reg.entities.values():
            if e.unique_id == f"{box.serial}_{key}":
                return e.entity_id

    def val(box, key):
        s = hass.states.get(eid(box, key) or "x.x")
        return s.state if s else None

    async def refresh():
        await c.async_refresh()
        await hass.async_block_till_done()

    async def act(domain, service, box, key, **extra):
        """Return None if it worked, else the error text."""
        try:
            await hass.services.async_call(domain, service, {"entity_id": eid(box, key), **extra}, blocking=True)
        except Exception as e:
            return f"{type(e).__name__}: {e}"

    check("second box not there yet", eid(b, "voltage") is None)
    b.connected = True
    await refresh()
    check("second box appears by itself", val(b, "voltage") == "13.5", val(b, "voltage"))
    names = {d.name: d for d in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)}
    check("devices named as in Unity", set(names) == {"Scope A", "Scope B"}, names.keys())
    check("device facts", (names["Scope A"].serial_number, names["Scope A"].sw_version) == ("AAAA1111", "2.12.3"))
    ents = sorted((e.entity_id, e.disabled_by is not None) for e in reg.entities.values() if e.platform == D)
    with open("/out/entities.txt", "w") as f:
        for e, off in ents:
            s = hass.states.get(e)
            f.write(f"{e}\t{'disabled' if off else s.state}\t{'' if off else s.attributes.get('friendly_name')}\n")
    expected = dict(voltage="13.5", current="0.56", hub_current="0.3", power="7.0", temperature="10.8", humidity="75.0", dew_point="6.5", dew_1_current="0.2", overload="off", dew_1_overload="off", hub="on", adjustable="on", usb="on", auto_dew="on", dew_1_level="41", aggressiveness="8", adjustable_voltage="12 V")
    for k, v in expected.items():
        check(f"reading {k}", val(a, k) == v, val(a, k))
    since = dt_util.parse_datetime(val(a, "powered_since"))
    check("powered since", abs(dt_util.utcnow() - since - timedelta(days=13, hours=20, minutes=23, seconds=55)) < timedelta(seconds=30), since)
    check("hidden until wanted", all(reg.async_get(eid(a, k)).disabled_by for k in ("reboot", "led", "hub_boot", "adjustable_boot", "dew_boot")))
    check("only reads so far", fake.commands == [], fake.commands)

    # every control, and only the right box
    for key, field in (("hub", "hub"), ("adjustable", "adjustable"), ("usb", "usb"), ("auto_dew", "auto")):
        for service, want in (("turn_off", False), ("turn_on", True)):
            e = await act("switch", service, a, key)
            check(f"{key} {service}", e is None and getattr(a, field) is want and val(a, key) == ("on" if want else "off"), (e, val(a, key)))
    check("other box untouched", {x[0] for x in fake.commands} == {"Scope A"}, fake.commands)
    check("each command sent once", len(fake.commands) == 8, fake.commands)
    fake.commands.clear()
    e = await act("number", "set_value", a, "dew_1_level", value=70)
    check("level refused in automatic", "automatic dew control is on" in str(e) and not fake.commands, e)
    await act("switch", "turn_off", a, "auto_dew")
    e = await act("number", "set_value", a, "dew_2_level", value=70)
    check("level set", e is None and a.dew == {1: 41, 2: 70} and val(a, "dew_2_level") == "70", (e, a.dew))
    e = await act("number", "set_value", a, "dew_1_level", value=0)
    check("level 0", e is None and a.dew[1] == 0, (e, a.dew))
    e = await act("number", "set_value", a, "dew_1_level", value=101)
    check("level 101 refused", e is not None and a.dew[1] == 0, e)
    e = await act("number", "set_value", a, "aggressiveness", value=3)
    check("aggressiveness", e is None and a.level == 3 and val(a, "aggressiveness") == "3", e)
    await act("switch", "turn_on", a, "auto_dew")

    a.auto = False
    c.forget_settings(a.serial)
    await refresh()
    a.auto = True  # somebody switches it on in Unity; Home Assistant has not noticed yet
    fake.commands.clear()
    e = await act("number", "set_value", a, "dew_1_level", value=70)
    check("level refused on a stale setting", "automatic dew control is on" in str(e) and not fake.commands, (e, fake.commands))

    # voltage
    fake.commands.clear()
    e = await act("select", "select_option", a, "adjustable_voltage", option="5 V")
    check("voltage refused while on", "off before" in str(e) and a.voltage == 12 and not fake.commands, (e, fake.commands))
    a.adjustable = False
    await refresh()
    a.adjustable = True  # somebody switches it on in Unity; Home Assistant has not noticed yet
    e = await act("select", "select_option", a, "adjustable_voltage", option="5 V")
    check("voltage refused on a stale reading", "off before" in str(e) and not fake.commands, (e, fake.commands))
    a.adjustable = False
    await refresh()
    e = await act("select", "select_option", a, "adjustable_voltage", option="5 V")
    check("voltage set while off", e is None and a.voltage == 5 and val(a, "adjustable_voltage") == "5 V" and not a.adjustable, (e, a.voltage))
    e = await act("select", "select_option", a, "adjustable_voltage", option="13 V")
    check("odd voltage refused", e is not None and a.voltage == 5, e)
    a.adjustable = True

    # hidden controls
    for k in ("reboot", "led", "hub_boot", "adjustable_boot", "dew_boot"):
        reg.async_update_entity(eid(a, k), disabled_by=None)
    # protection
    r = await hass.config_entries.options.async_init(entry.entry_id)
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"guard_entities": ["input_boolean.imaging"]})
    await hass.async_block_till_done()
    await asyncio.sleep(1)
    c = entry.runtime_data
    check("options saved and reloaded", entry.options == {"guard_entities": ["input_boolean.imaging"]} and entry.state is ConfigEntryState.LOADED, entry.options)
    check("hidden controls work after enabling", (val(a, "hub_boot"), val(a, "dew_boot"), val(a, "led")) == ("on", "off", "unknown"), (val(a, "hub_boot"), val(a, "dew_boot"), val(a, "led")))
    for k, out in (("hub_boot", "Power/Hub"), ("adjustable_boot", "Power/Variable"), ("dew_boot", "Dew/Hub")):
        want = not a.boot[out]
        e = await act("switch", "turn_on" if want else "turn_off", a, k)
        check(f"{k}", e is None and a.boot[out] is want and a.hub, (e, a.boot))
    e = await act("switch", "turn_off", a, "led")
    check("light", e is None and val(a, "led") == "off", (e, val(a, "led")))
    for state in ("on", "unavailable", "gone"):
        if state == "gone":
            hass.states.async_remove("input_boolean.imaging")
        else:
            hass.states.async_set("input_boolean.imaging", state)
        fake.commands.clear()
        a.adjustable = state != "on"
        await refresh()
        tries = [await act("switch", "turn_off", a, k) for k in ("hub", "adjustable", "usb")]
        tries.append(await act("select", "select_option", a, "adjustable_voltage", option="9 V"))
        tries.append(await act("button", "press", a, "reboot"))
        check(f"guard {state}: all refused", all("not allowed" in str(t) for t in tries) and not fake.commands, (tries, fake.commands))
        e = await act("switch", "turn_on", a, "adjustable")
        check(f"guard {state}: switching on still works", e is None and a.adjustable, e)
    hass.states.async_set("input_boolean.imaging", "off")
    e = await act("switch", "turn_off", a, "usb")
    check("guard off: allowed again", e is None and not a.usb, e)
    await act("switch", "turn_on", a, "usb")
    before = val(a, "powered_since")
    e = await act("button", "press", a, "reboot")
    await asyncio.sleep(1)
    await refresh()
    check("reboot shows as a new start", e is None and val(a, "powered_since") != before and dt_util.utcnow() - dt_util.parse_datetime(val(a, "powered_since")) < timedelta(minutes=1), (e, val(a, "powered_since")))

    # Home Assistant reloads the entry 30 s after entities were enabled; let that pass before timing anything
    for _ in range(90):
        if entry.runtime_data is not c and entry.state is ConfigEntryState.LOADED:
            break
        await asyncio.sleep(0.5)
    check("reloaded after enabling", entry.runtime_data is not c, entry.state)
    c = entry.runtime_data
    await hass.async_block_till_done()

    # trouble
    a.deaf = True
    fake.commands.clear()
    e = await act("switch", "turn_off", a, "usb")
    check("ignored command is reported, not repeated", "did not confirm" in str(e) and len(fake.commands) == 1 and val(a, "usb") == "on", (e, fake.commands))
    a.deaf = False
    a.settings_broken = True
    c.forget_settings(a.serial)
    await refresh()
    check("settings broken: readings stay", val(a, "voltage") == "13.5" and val(a, "auto_dew") == "unavailable" and val(b, "auto_dew") == "on", (val(a, "voltage"), val(a, "auto_dew")))
    e = await act("number", "set_value", a, "dew_1_level", value=5)
    check("level refused without settings", "cannot be read" in str(e), e)
    a.settings_broken = False
    c.forget_settings(a.serial)
    await refresh()
    check("settings back", val(a, "auto_dew") == "on", val(a, "auto_dew"))
    a.volts, a.over = 11.2, True
    await refresh()
    check("sag and overload shown", (val(a, "voltage"), val(a, "overload"), val(b, "overload")) == ("11.2", "on", "off"))
    a.over = False
    fake.reads.clear()
    for _ in range(5):
        await refresh()
    check("settings read rarely", fake.reads.get("Dew/Auto", 0) == 0 and fake.reads["Report"] == 10, fake.reads)
    b.connected = False
    await refresh()
    check("one box unplugged", val(b, "voltage") == "unavailable" and val(a, "voltage") == "11.2", (val(b, "voltage"), val(a, "voltage")))
    b.connected = True
    await refresh()
    check("plugged in again, once", val(b, "voltage") == "13.5" and len([e for e in reg.entities.values() if e.unique_id.startswith("BBBB2222_voltage")]) == 1)
    b.hanging = "all"
    fake.commands.clear()
    a.volts = 11.3
    await refresh()
    check("one box hangs: the other stays", (val(a, "voltage"), val(b, "voltage")) == ("11.3", "unavailable") and not fake.commands, (val(a, "voltage"), val(b, "voltage"), fake.commands))
    b.hanging = "Dew/Auto"
    c.forget_settings(b.serial)
    await refresh()
    check("one setting hangs: readings stay", (val(a, "voltage"), val(b, "voltage"), val(b, "auto_dew")) == ("11.3", "13.5", "unavailable"), (val(a, "voltage"), val(b, "voltage"), val(b, "auto_dew")))
    b.hanging = None
    c.forget_settings(b.serial)
    a.volts = 11.2
    await refresh()
    check("hanging box back", (val(b, "voltage"), val(b, "auto_dew")) == ("13.5", "on"), (val(b, "voltage"), val(b, "auto_dew")))
    # the server restarts: boxes known, drivers not started
    await fake.stop()
    await refresh()
    check("server gone", val(a, "voltage") == "unavailable" and val(a, "hub") == "unavailable")
    a.started = b.started = False
    fake.commands.clear()
    await fake.start()
    await refresh()
    await refresh()
    check("server back: drivers started once each", val(a, "voltage") == "11.2" and sorted(fake.commands) == [("Scope A", "OPTIONS", "Start"), ("Scope B", "OPTIONS", "Start")], fake.commands)
    b.started = False
    fake.commands.clear()
    for _ in range(4):
        await refresh()
    check("driver start not hammered", len(fake.commands) == 0 and val(a, "voltage") == "11.2", fake.commands)
    c._driver_started.clear()
    await refresh()
    await refresh()
    check("driver started again later", val(b, "voltage") == "13.5", val(b, "voltage"))
    fake.mode = "hang"
    t = hass.loop.time()
    await refresh()
    check("hanging server: 10 s, then unavailable", hass.loop.time() - t < 13 and val(a, "voltage") == "unavailable", hass.loop.time() - t)
    fake.mode = "html"
    await refresh()
    check("nonsense answer", val(a, "voltage") == "unavailable")
    fake.mode = "ok"
    await refresh()
    # new server database: other keys, same serial numbers
    a.key, b.key = b.key, a.key
    await refresh()
    check("keys swapped: boxes keep their identity", hass.states.get(eid(a, "voltage")).state == "11.2" and val(b, "voltage") == "13.5")
    e = await act("switch", "turn_off", b, "usb")
    check("keys swapped: right box switched", e is None and not b.usb and a.usb, e)

    r = await flow.async_init(D, context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id})
    r = await flow.async_configure(r["flow_id"], {"host": "localhost", "port": 32000})
    await hass.async_block_till_done()
    check("address changed", r.get("reason") == "reconfigure_successful" and entry.data["host"] == "localhost" and entry.options, r)
    from custom_components.pegasus_unity.diagnostics import async_get_config_entry_diagnostics

    d = json.dumps(await async_get_config_entry_diagnostics(hass, entry))
    check("diagnostics without serials", "AAAA1111" not in d and "localhost" not in d and "13.5" in d, d[:300])
    # every other device in Unity's document, answering with the samples built from it
    c = entry.runtime_data  # the address change above reloaded the entry
    hass.states.async_set("input_boolean.imaging", "off")
    for o in fake.others:
        o.connected = True
    fake.commands.clear()
    await refresh()
    await refresh()
    for o in fake.others:
        mine = [e for e in reg.entities.values() if e.unique_id.startswith(f"{o.serial}_") and not e.disabled_by]
        bad = [e.entity_id for e in mine if (hass.states.get(e.entity_id) is None or hass.states.get(e.entity_id).state == "unavailable")]
        check(f"{o.driver}: {len(mine)} entities, all available", mine and not bad, bad)
    check("other devices: nothing sent by reading", fake.commands == [], fake.commands)
    nyx = next(o for o in fake.others if o.driver == "NYX88")
    controls = [e.entity_id for e in reg.entities.values() if e.unique_id.startswith(f"{nyx.serial}_") and e.domain in ("switch", "number", "select", "button")]
    check("mount: nothing to control", controls == [], controls)

    upb = next(o for o in fake.others if o.driver == "UPBv3")

    def pwm_follows(o, method, path):
        port, state = path.split("/")[1:3]
        level = {"Off": 0, "On": 100}.get(state) if state in ("Off", "On") else int(state)
        next(h for h in o.answers["Report"]["pwmHubStatus"]["hub"] if h["portNumber"] == int(port))["level"] = level

    upb.on_command = pwm_follows
    hass.states.async_set("input_boolean.imaging", "on")
    fake.commands.clear()
    e = await act("switch", "turn_off", upb, "port_2")
    check("UPBv3: port off refused while guarded", "not allowed" in str(e) and not fake.commands, (e, fake.commands))
    hass.states.async_set("input_boolean.imaging", "off")
    e = await act("switch", "turn_off", upb, "port_2")
    check("UPBv3: port off, confirmed", e is None and val(upb, "port_2") == "off" and fake.commands == [("Fake UPBv3", "PUT", "PWM/2/Off")], (e, val(upb, "port_2"), fake.commands))
    fake.commands.clear()
    e = await act("number", "set_value", upb, "port_3_level", value=30)
    check("UPBv3: port level set, confirmed", e is None and val(upb, "port_3_level") == "30" and fake.commands == [("Fake UPBv3", "PUT", "PWM/3/30")], (e, val(upb, "port_3_level"), fake.commands))
    hass.states.async_set("input_boolean.imaging", "on")
    fake.commands.clear()
    e = await act("number", "set_value", upb, "port_3_level", value=0)
    check("UPBv3: port level 0 refused while guarded", "not allowed" in str(e) and not fake.commands, (e, fake.commands))
    hass.states.async_set("input_boolean.imaging", "off")
    fake.commands.clear()
    e = await act("number", "set_value", upb, "buck_voltage", value=5)
    check("UPBv3: buck voltage refused while the output is on", "off before" in str(e) and not fake.commands, (e, fake.commands))
    e = await act("switch", "turn_off", upb, "usb_1")  # the fake's USB ports ignore commands
    check("UPBv3: unconfirmed command reported", "did not confirm" in str(e) and fake.commands == [("Fake UPBv3", "PUT", "USB/1/Off")], (e, fake.commands))

    dew = next(o for o in fake.others if o.driver == "DewMaster2")

    def dew_follows(o, method, path):
        port, power = path.split("/")[1:3]
        by_port = {h["portNumber"]: h for h in o.answers["Dew/Hub/Status"]["hub"]}
        by_port[int(port)]["power"] = int(power)

    dew.on_command = dew_follows
    fake.commands.clear()
    e = await act("number", "set_value", dew, "dew_1_level", value=30)
    check("DewMaster2: level set in Manual mode", e is None and val(dew, "dew_1_level") == "30" and fake.commands == [("Fake DewMaster2", "PUT", "Dew/1/30")], (e, fake.commands))
    dew.answers["Dew/Hub/Status"]["hub"][0]["autoDew"]["control"] = "AUTODEW"
    await refresh()
    e = await act("number", "set_value", dew, "dew_1_level", value=50)
    check("DewMaster2: level refused in automatic mode", "Manual mode" in str(e) and val(dew, "dew_1_mode") == "AutoDew", (e, val(dew, "dew_1_mode")))

    neo = next(o for o in fake.others if o.driver == "FlatMasterNeo")
    neo.on_command = lambda o, method, path: o.answers["Report"].update(dewPower=int(path.split("/")[1]))
    fake.commands.clear()
    e = await act("number", "set_value", neo, "dew_power", value=30)
    check("FlatMaster Neo: heater refused in automatic", "automatic dew heating is on" in str(e) and not fake.commands, (e, fake.commands))
    neo.answers["Report"]["autoDewHeater"] = {"state": "OFF"}
    e = await act("number", "set_value", neo, "dew_power", value=30)
    check("FlatMaster Neo: heater set by hand", e is None and val(neo, "dew_power") == "30", (e, val(neo, "dew_power")))

    cube = next(o for o in fake.others if o.driver == "FocusCube3")
    fake.commands.clear()
    hass.states.async_set("input_boolean.imaging", "on")
    e = await act("button", "press", cube, "halt")
    check("focuser: stop works even while guarded", e is None and fake.commands == [("Fake FocusCube3", "PUT", "Motor/Halt")], (e, fake.commands))
    hass.states.async_set("input_boolean.imaging", "off")
    flat = next(o for o in fake.others if o.driver == "FlatMaster")
    fake.commands.clear()
    e = await act("switch", "turn_on", flat, "panel")
    check("flat panel: light on, state assumed", e is None and val(flat, "panel") == "on" and fake.commands == [("Fake FlatMaster", "PUT", "Panel/On")], (e, val(flat, "panel"), fake.commands))
    for o in fake.others:
        o.connected = False
    await refresh()

    check("unload", await hass.config_entries.async_unload(entry.entry_id) and val(a, "voltage") == "unavailable")
    await fake.stop()
    await hass.config_entries.async_reload(entry.entry_id)
    check("computer off at start: retries", entry.state is ConfigEntryState.SETUP_RETRY, entry.state)
    await fake.start()
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    check("works again", val(a, "voltage") == "11.2", val(a, "voltage"))
    Path("/out/done").touch()
