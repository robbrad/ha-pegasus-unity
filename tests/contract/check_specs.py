"""Check every device spec against Unity's own API document (as extracted into unity_api.json).

For every driver the integration supports, with sample answers built from Unity's response schemas:
- every path it reads is a documented GET, and the spec can make its entities from the sample answers;
- every entity finds its value in the sample answers, so the field names match the documentation;
- every command each control can send, for the lowest and highest value and both switch states, is a documented
  route with the documented method.

Where a real device answered differently from its documentation, real_answers.json wins.
Runs where Home Assistant is installed: see run.sh next to this file.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from custom_components.pegasus_unity.devices import SPECS
from custom_components.pegasus_unity.devices.base import (
    Control,
    PegasusBinarySensorDescription,
    PegasusButtonDescription,
    PegasusNumberDescription,
    PegasusSelectDescription,
    PegasusSensorDescription,
    PegasusSwitchDescription,
    Reading,
)

HERE = Path(__file__).parent
TRANSLATIONS = HERE.parent.parent / "custom_components/pegasus_unity/translations/en.json"
PLATFORMS = {
    PegasusSensorDescription: "sensor",
    PegasusBinarySensorDescription: "binary_sensor",
    PegasusSwitchDescription: "switch",
    PegasusNumberDescription: "number",
    PegasusSelectDescription: "select",
    PegasusButtonDescription: "button",
}


def matches(template: str, path: str) -> bool:
    """Whether path fits a documented route such as Dew/{portNumber}/{dewPower}."""
    pattern = "".join(
        "[^/]+" if part.startswith("{") else re.escape(part) for part in re.split(r"(\{[^}]+\})", template)
    )
    return re.fullmatch(pattern, path) is not None


def wanted_values(description: Control) -> list[object]:
    """The values a control is tried with."""
    if isinstance(description, PegasusSwitchDescription):
        return [True, False]
    if isinstance(description, PegasusNumberDescription):
        return [round(description.native_min_value), round(description.native_max_value)]
    if isinstance(description, PegasusSelectDescription):
        return list(description.options)
    if isinstance(description, PegasusButtonDescription):
        return [None]
    raise TypeError(description)


def check_driver(driver: str, spec, documented: dict, real: dict) -> list[str]:
    problems: list[str] = []
    routes = [(method, route) for method, route in documented["routes"]]
    gets = {route for method, route in routes if method == "GET"}
    readings = {**documented["examples"], **real.get(driver, {})}
    for path in (spec.report, *spec.fast, *spec.slow):
        if path not in gets:
            problems.append(f"reads undocumented path {path}")
    try:
        descriptions = spec.entities(readings)
    except Exception as error:
        return [*problems, f"cannot make entities: {error!r}"]
    names = json.loads(TRANSLATIONS.read_text(encoding="utf-8"))["entity"]
    for description in descriptions:
        name = names.get(PLATFORMS[type(description)], {}).get(description.translation_key or "", {}).get("name")
        if name is None:
            problems.append(f"{description.key}: no name for {description.translation_key}")
        elif "{port}" in name and not (description.placeholders or {}).get("port"):
            problems.append(f"{description.key}: its name needs a port")
    keys = [d.key for d in descriptions]
    if len(keys) != len(set(keys)):
        problems.append(f"duplicate keys: {sorted(k for k in keys if keys.count(k) > 1)}")
    for description in descriptions:
        if isinstance(description, Reading):
            for path in description.reads:
                if path not in readings:
                    problems.append(f"{description.key}: reads {path}, which is not polled or not documented")
            if description.reads:
                try:
                    if description.value(readings) is None:
                        problems.append(f"{description.key}: no value")
                except Exception as error:
                    problems.append(f"{description.key}: value fails: {error!r}")
        if isinstance(description, Control):
            for wanted in wanted_values(description):
                command = description.command(wanted)
                if not any(m == command.method and matches(r, command.path) for m, r in routes):
                    near = [f"{m} {r}" for m, r in routes if matches(r, command.path)]
                    problems.append(
                        f"{description.key}={wanted!r}: {command.method} {command.path} is not documented {near}"
                    )
    return problems


def main() -> int:
    documented = json.loads((HERE / "unity_api.json").read_text(encoding="utf-8"))["drivers"]
    real = json.loads((HERE / "real_answers.json").read_text(encoding="utf-8"))
    failed = 0
    for spec in SPECS:
        for driver in spec.drivers:
            if driver not in documented:
                print(f"FAIL {driver}: not in Unity's API document")
                failed += 1
                continue
            problems = check_driver(driver, spec, documented[driver], real)
            count = (
                len(spec.entities({**documented[driver]["examples"], **real.get(driver, {})})) if not problems else 0
            )
            print(f"{'FAIL' if problems else 'ok  '} {driver}: {count or ''} entities")
            for problem in problems:
                print(f"       {problem}")
            failed += bool(problems)
    unsupported = sorted(set(documented) - {d for spec in SPECS for d in spec.drivers})
    print(f"not supported: {', '.join(unsupported) or 'none'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
