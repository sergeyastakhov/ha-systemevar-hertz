"""Constants for the SystemeVar Hertz integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "systemevar_hertz"
MANUFACTURER: Final = "Systeme Electric"
MODEL: Final = "STV050"

CONF_TYPE: Final = "type"
CONF_UNIT_ID: Final = "unit_id"
CONF_BAUDRATE: Final = "baudrate"
CONF_PARITY: Final = "parity"
CONF_STOPBITS: Final = "stopbits"

TYPE_TCP: Final = "tcp"
TYPE_SERIAL: Final = "serial"

DEFAULT_PORT: Final = 502
DEFAULT_BAUDRATE: Final = 9600
DEFAULT_PARITY: Final = "N"
DEFAULT_STOPBITS: Final = 1
DEFAULT_UNIT_ID: Final = 1

UNIT_ID_MIN: Final = 1
UNIT_ID_MAX: Final = 247

BAUDRATE_OPTIONS: Final = (
    "300",
    "600",
    "1200",
    "2400",
    "4800",
    "9600",
    "19200",
    "38400",
    "57600",
    "115200",
)
PARITY_OPTIONS: Final = ("N", "E", "O")
STOPBIT_OPTIONS: Final = (1, 2)

# The measured registers change at the rate the drive is controlled; settings and
# counters are read at setup and then once a minute.
SCAN_INTERVAL: Final = 5
SETTINGS_EVERY: Final = 12

# A single lost frame on an RS485 bus is ordinary; a run of three is an outage.
MAX_CONSECUTIVE_FAILURES: Final = 3

FREQUENCY_MIN: Final = 0.0
FREQUENCY_STEP: Final = 0.01
