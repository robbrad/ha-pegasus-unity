"""Constants for the Pegasus Astro Unity integration."""

from datetime import timedelta

DOMAIN = "pegasus_unity"
MANUFACTURER = "Pegasus Astro"
MODEL = "Pocket Powerbox Advance"
DEFAULT_PORT = 32000

CONF_GUARD_ENTITIES = "guard_entities"

SCAN_INTERVAL = timedelta(seconds=10)
# Settings are read from the box itself over its slow serial line, so less often than the readings.
SETTINGS_INTERVAL = 60.0
DRIVER_START_INTERVAL = 60.0
