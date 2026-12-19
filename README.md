# Pegasus Astro Unity for Home Assistant
Reads and controls Pegasus Astro devices through the REST API of Pegasus Unity 3 on the imaging computer: power boxes, dew controllers, the USB hub, the Uranus sensor, flat panels, focusers, rotators, the filter wheel and NYX mounts.

An independent community project: not made, endorsed or supported by Pegasus Astro.

<p>
  <img src="docs/screenshots/card.png" alt="Sample dashboard card for a Pocket Powerbox Advance" width="320">
  <img src="docs/screenshots/integration.png" alt="The integration with six devices" width="480">
</p>

## Devices
**Tested** means tried on a real device. **Experimental** means built from Unity's own API documentation and checked against it, but not yet tried on a real one; Home Assistant logs a note once for each such device. If you have one, please [open an issue](https://github.com/robbrad/ha-pegasus-unity/issues) with what works and what does not, and attach the diagnostics download from its device page.

| Device | Status | Readings | Controls |
|---|---|---|---|
| Pocket Powerbox Advance (Gen 1, 2) | Tested | Voltage, current, power, temperature, humidity, dew point, current of the 12 V outputs and each dew heater, overloads, last power-up | 12 V outputs (together), adjustable output and its voltage, USB ports, dew heaters, automatic dew control and its strength, power-up states, light, restart |
| Pocket Powerbox Advance Gen 3 | Experimental | As above, per port, plus the focus motor's position | Each power port (on/off; ports 3 and up also a level), each USB port, each dew heater and its own automatic control, buck output and its voltage, power-up states, light, restart, focus motor Stop |
| Ultimate Powerbox v3 | Experimental | As Gen 3 | As Gen 3, plus the boost output and its voltage, and the relay |
| Ultimate Powerbox v2 | Experimental | Voltage, current, power, environment, per-port current and overloads, focus motor position | Power ports 1–4, USB ports, dew heaters, power-up states, restart, focus motor Stop |
| Pocket Powerbox | Experimental | As the Advance | 12 V outputs, camera output, dew heaters, automatic dew control, light, restart |
| Pocket Powerbox Micro | Experimental | As the Advance | 12 V outputs, adjustable output (not its voltage), dew heaters, automatic dew control, power-up states, light, restart |
| Saddle Powerbox | Experimental | As the Advance | 12 V outputs, dew heaters, automatic dew control, power-up state, light, restart |
| DewMaster2 | Experimental | Temperature, each heater's level | Each heater's level, mode (Manual, AutoDew, Sensor1, Sensor2) and strength, restart |
| USB Control Hub | Experimental | USB voltage | Each USB port and its power-up state, light, restart |
| Uranus meteo sensor | Experimental | Temperature, humidity, dew point, pressure, sky quality, limiting magnitude, sky brightness, cloud cover, sky temperature, GPS fix | – |
| FlatMaster, FlatMaster 250L, FlatMaster WiFi | Experimental | Brightness | Light on/off (its state is the last one asked for: Unity cannot read it), brightness, restart |
| FlatMaster Neo | Experimental | Brightness, light, cover state and angle, temperature, humidity, dew point | Light, brightness, dew heater and automatic dew heating, restart |
| FocusCube 2, 3 and Zero, Dual Motor Focus Controller, External Motor Controller, Prodigy Microfocuser, Scops OAG | Experimental | Position, moving, temperature (not the OAG) | Stop |
| Falcon rotator (v1, v2) | Experimental | Angle, moving, derotation | Stop |
| Indigo filter wheel | Experimental | Filter position, moving | – |
| NYX-88, NYX-101, NYX-101 Pro, NYX-120 mounts | Experimental | Right ascension, declination, altitude, azimuth, sidereal time, mode, voltage, levelling, and a built-in Uranus if fitted | – |

What is left out on purpose:
- Nothing that moves a telescope, focuser, rotator, filter wheel or flat panel cover. Those moves belong to the imaging software, which knows what the camera is doing. Focusers and rotators only get a Stop button.
- Mounts are read only. Unity also cannot tell whether a mount is tracking or parked, only where it points.
- A voltage that cannot be read back is not offered (Ultimate Powerbox v2, Pocket Powerbox Micro): a wrong voltage can destroy equipment, and the change could not be confirmed.
- The Saddle Powerbox's separate ports, because Unity's documentation does not number them.
- Temperature and humidity offsets, port names, Wi-Fi and hotspot settings.

## Safety
- A command is sent once and only counts when the device itself reports the new state. Otherwise you get an error.
- Under *Configure* you choose entities that protect the equipment, for example "imaging is active". While one is on, or cannot be read, outputs and USB ports cannot be switched off (or a power port set to 0), and voltage changes and restarts are blocked. Stop buttons always work.
- A voltage only changes while its output is off.
- A dew heater can only be set by hand while its automatic control is off. The exception is the Ultimate Powerbox v2: Unity reports its automatic control only as a profile number, without saying which one means off, so there the level can always be set.
- The API has no login. Limit the port (32000) in the computer's firewall to Home Assistant.

## Set-up
**With HACS:** open HACS, choose *Custom repositories* in the menu, add `https://github.com/robbrad/ha-pegasus-unity` as type *Integration*, then download "Pegasus Astro Unity" and restart Home Assistant.

**By hand:** copy `custom_components/pegasus_unity` to your Home Assistant and restart it.

Then add the integration "Pegasus Astro Unity" and enter the address of the imaging computer. Switch on "keep server alive" in Unity. If Unity restarts and a device gives no readings, the integration starts its driver, as the Unity window does. Devices plugged in later turn up by themselves.

## Sample card
The card in the picture uses built-in cards only. Copy [docs/screenshots/card.yaml](docs/screenshots/card.yaml) into a dashboard (*Edit → Add card → Manual*) and replace `gt81` with the name of your box. Tap a tile to switch it; the protection above still applies.

<img src="docs/screenshots/device-ppba.png" alt="Device page of a Pocket Powerbox Advance" width="640">

## How it works
```mermaid
flowchart LR
  HA[Home Assistant] -- "HTTP, every 10 s" --> U[Unity server :32000]
  U -- USB serial --> D1[Power box]
  U --> D2[Focuser]
  U --> D3[...]
```
`api.py` talks to Unity and knows nothing about devices. Each kind of device has a spec in `devices/` that says which paths to read, how often, and which entities to make from the answers. Every control names the paths its state comes from, so it can confirm a command by reading just those again.

Unity documents its API itself: `http://<imaging computer>:32000/docs/index.html` (*Configuration → Api Docs* in Unity).

## Tests
All run in Docker, in the Home Assistant image, and never send a command to a real Unity server. GitHub runs the first three, plus ruff and hassfest, on every pull request, against Home Assistant 2026.12.0 and the current release.
- `tests/unit/run.sh`: the small pieces every spec relies on, in seconds.
- `tests/contract/run.sh`: every spec against Unity's API document: every path it reads, every field it uses, and every command its controls can send, with the documented method. `tests/contract/unity_api.json` is built from the document with `tests/contract/extract.py`; `real_answers.json` holds answers where a real device differs from its documentation.
- `tests/ha_check/run.sh`: a throw-away Home Assistant against a fake Unity server with every device: set-up, readings, every Pocket Powerbox Advance control, protection, confirmation, server restarts.
- `tests/live/run.sh <host>`: before a release, reads every value from a real Unity server. It only lists devices and reads; it sends no commands.

`docs/screenshots/make.sh` makes the pictures in this README from the same fake server.
