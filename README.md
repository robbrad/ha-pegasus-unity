# Pegasus Astro Unity for Home Assistant
Reads and controls the Pocket Powerbox Advance through the REST API of Pegasus Unity 3 on the imaging computer.

An independent community project: not made, endorsed or supported by Pegasus Astro.

**Readings:** input voltage, current, power, temperature, humidity, dew point, current of the 12 V outputs and of each dew heater, overload warnings, time of the last power-up.

**Controls:** 12 V outputs (all four together, the box cannot do them one by one), adjustable output and its voltage, USB ports, both dew heaters, automatic dew control and its strength. Off until enabled: power-up states, the light, restart.

## Safety
- A command is sent once and only counts when the box itself reports the new state. Otherwise you get an error.
- Under *Configure* you choose entities that protect the equipment, for example "imaging is active". While one is on, or cannot be read, outputs and USB cannot be switched off, and the voltage change and restart are blocked.
- The voltage only changes while the adjustable output is off.
- A dew heater can only be set by hand while automatic dew control is off.
- The API has no login. Limit the port (32000) in the computer's firewall to Home Assistant.

## Set-up
**With HACS:** open HACS, choose *Custom repositories* in the menu, add `https://github.com/robbrad/ha-pegasus-unity` as type *Integration*, then download "Pegasus Astro Unity" and restart Home Assistant.

**By hand:** copy `custom_components/pegasus_unity` to your Home Assistant and restart it.

Then add the integration "Pegasus Astro Unity" and enter the address of the imaging computer. Switch on "keep server alive" in Unity. If Unity restarts and a box gives no readings, the integration starts its driver, as the Unity window does.

Not included: temperature and humidity offsets, other Pegasus devices.

## Tests
`tests/ha_check` runs inside a throw-away Home Assistant against a fake Unity server. Never point it at a real one.
