"""Turn Unity's own API document into the fixture the checks use: per driver, its routes and a sample answer of
every GET, built from the response schemas.

Get the document from a running Unity: http://<computer>:32000/docs/peg/api.json
Usage: python3 -I tests/contract/extract.py api.json tests/contract/unity_api.json
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

# Values for fields whose meaning the type alone does not give. Ports are numbered by their place in a list.
BY_NAME: dict[str, object] = {
    "state": "ON",
    "upTime": "2.03:04:05.0000000",
    "control": "Manual",
    "mode": "Equatorial",
    "standardFormat": "12:34:56",
    "voltage": 12,
    "volt": 12.1,
    "level": 50,
    "power": 40,
    "position": 2,
    "degrees": 123.4,
    "steps": 25000,
    "temperature": 8.5,
    "humidity": 70,
    "percentage": 30,
    "dewPoint": 3.4,
    "hPa": 1012.5,
    "mpsas": 20.1,
    "lux": 0.02,
    "vMag": 5.9,
    "decimalHours": 5.5,
    "decimalDegree": 45.25,
}
LIST_LENGTH = 5  # enough for the ports that only exist from 3 up, such as power-port levels


def sample(schema: dict, schemas: dict, name: str = "", index: int = 0, depth: int = 0) -> object:
    """A plausible value for schema."""
    if depth > 12:
        return None
    if "$ref" in schema:
        return sample(schemas[schema["$ref"].split("/")[-1]], schemas, name, index, depth + 1)
    if "allOf" in schema:
        return sample(schema["allOf"][0], schemas, name, index, depth + 1)
    kind = schema.get("type")
    if kind == "object" or "properties" in schema:
        return {
            key: sample(value, schemas, key, index, depth + 1)
            for key, value in schema.get("properties", {}).items()
            if key != "messageType"
        }
    if kind == "array":
        return [sample(schema.get("items", {}), schemas, name, i, depth + 1) for i in range(LIST_LENGTH)]
    if name in ("number", "portNumber", "profileID", "id"):
        return index + 1
    if name in BY_NAME:
        return BY_NAME[name]
    if kind == "boolean":
        return False
    if kind == "integer":
        return 7
    if kind == "number":
        return 1.25
    if kind == "string" and schema.get("format") == "date-time":
        return "2026-12-18T21:00:00Z"
    return "text"


def message_schema(operation: dict, schemas: dict) -> dict | None:
    """The schema of data.message in a driver's answer."""
    for response in operation.get("responses", {}).values():
        content = response.get("content", {}).get("application/json")
        if not content:
            continue
        result = schemas[content["schema"]["$ref"].split("/")[-1]]
        data = result["properties"].get("data", {})
        if "$ref" in data:
            wrapper = schemas[data["$ref"].split("/")[-1]]
            return wrapper.get("properties", {}).get("message")
    return None


def main(source: Path, target: Path) -> None:
    document = json.loads(source.read_text(encoding="utf-8"))
    schemas = document["components"]["schemas"]
    drivers: dict[str, dict] = {}
    for path, operations in document["paths"].items():
        match = re.fullmatch(r"/Driver/([^/]+)/(.+)", path)
        if not match:
            continue
        driver, route = match.groups()
        entry = drivers.setdefault(driver, {"routes": [], "examples": {}})
        for method, operation in operations.items():
            entry["routes"].append([method.upper(), route])
            schema = message_schema(operation, schemas) if method == "get" and "{" not in route else None
            if schema:
                entry["examples"][route] = sample(schema, schemas)
    version = document.get("info", {}).get("version", "")
    out = {"source": f"Unity server API document {version}", "drivers": dict(sorted(drivers.items()))}
    target.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
