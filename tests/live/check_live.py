"""Read every entity value of every device on a real Unity server. Sends no commands: it only lists devices and
reads (GET). Exits 1 if a device cannot be understood or an entity has no value.

Usage: tests/live/run.sh <host> [port]
"""

from __future__ import annotations

import asyncio
import sys

import aiohttp

from custom_components.pegasus_unity.api import UnityClient, UnityError
from custom_components.pegasus_unity.devices import BY_DRIVER
from custom_components.pegasus_unity.devices.base import Reading


async def main(host: str, port: int) -> int:
    problems = 0
    async with aiohttp.ClientSession() as session:
        client = UnityClient(session, host, port)
        devices = await client.get_devices(BY_DRIVER)
        print(f"{len(devices)} supported devices on {host}")
        for device in devices:
            spec = BY_DRIVER[device.driver]
            readings = {}
            for path in (spec.report, *spec.fast, *spec.slow):
                try:
                    readings[path] = await client.read(device, path)
                except UnityError as error:
                    print(f"  {device.driver} cannot read {path}: {error}")
            print(f"{device.driver} {device.name or device.serial} firmware {device.firmware}")
            try:
                descriptions = spec.entities(readings)
            except (KeyError, TypeError, ValueError, IndexError) as error:
                print(f"  FAIL cannot make entities: {error!r}")
                problems += 1
                continue
            for description in descriptions:
                if not isinstance(description, Reading) or not description.reads:
                    continue
                try:
                    value = description.value(readings)
                except (KeyError, TypeError, ValueError, IndexError) as error:
                    value = f"FAIL {error!r}"
                if value is None or str(value).startswith("FAIL"):
                    problems += 1
                print(f"  {description.key:28} {value}")
    print("all values read" if not problems else f"{problems} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 32000)))
