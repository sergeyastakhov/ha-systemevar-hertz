"""Helpers shared by the config flow, setup and diagnostics."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, cast

from homeassistant.const import CONF_DEVICE, CONF_HOST, CONF_PORT
from modbus_connection import ModbusSerialParams, ModbusTcpParams

from .const import (
    CONF_BAUDRATE,
    CONF_PARITY,
    CONF_STOPBITS,
    CONF_TYPE,
    CONF_UNIT_ID,
    DEFAULT_BAUDRATE,
    MODEL,
    TYPE_SERIAL,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

    from homeassistant.core import HomeAssistant

# Where the modbus component keeps the connections it shares. Its own config flow
# would report a clash, but only when the path string matches exactly, so a port
# reached through two spellings of the same device looks free until the open fails.
CONNECTIONS_STORE = "modbus_connections"

# A `modbus:` setup in configuration.yaml is served by the legacy hub, which opens
# the port through its own client and lives in a different place. Those hubs are
# what a config flow cannot share with, and the reason a YAML-owned UART reports
# "could not open" while another integration is happily polling it.
YAML_HUBS_STORE = "modbus"


def create_modbus_params(data: Mapping[str, Any]) -> ModbusTcpParams | ModbusSerialParams:
    """Build the link parameters the ``modbus`` integration shares by."""
    if data[CONF_TYPE] == TYPE_SERIAL:
        return ModbusSerialParams(
            device=str(data[CONF_DEVICE]),
            baudrate=int(data.get(CONF_BAUDRATE, DEFAULT_BAUDRATE)),
            parity=cast('Literal["N", "E", "O"]', str(data[CONF_PARITY])),
            stopbits=cast("Literal[1, 2]", int(data[CONF_STOPBITS])),
            bytesize=8,
        )
    return ModbusTcpParams(host=str(data[CONF_HOST]), port=int(data[CONF_PORT]))


def create_unique_id(data: Mapping[str, Any]) -> str:
    """Identify the drive by its link settings and bus address.

    The drive exposes no serial number, so the link plus the unit id is what
    makes one physical drive unique. The same drive reached through another
    gateway is a different link and gets its own entry.
    """
    if data[CONF_TYPE] == TYPE_SERIAL:
        link = (
            f"serial:{data[CONF_DEVICE]}:{data[CONF_BAUDRATE]}:"
            f"{data[CONF_PARITY]}:{data[CONF_STOPBITS]}"
        )
    else:
        link = f"tcp:{data[CONF_HOST]}:{data[CONF_PORT]}"
    return f"{link}#{data[CONF_UNIT_ID]}"


def create_title(data: Mapping[str, Any]) -> str:
    """Name the entry after the drive type and its bus address."""
    return f"SystemeVar Hertz {MODEL} (address {data[CONF_UNIT_ID]})"


def create_link_label(data: Mapping[str, Any]) -> str:
    """What went wrong with, in the words the user typed."""
    if data[CONF_TYPE] == TYPE_SERIAL:
        return str(data[CONF_DEVICE])
    return f"{data[CONF_HOST]}:{data[CONF_PORT]}"


def serial_port_exists(data: Mapping[str, Any]) -> bool:
    """Whether the serial device the user picked is present.

    A path in ``/dev`` that does not exist is a different story from a port that
    exists but will not open: the first is usually a wrong choice in the list, the
    second is a port taken by another program or a permission problem.
    """
    if data[CONF_TYPE] != TYPE_SERIAL:
        return True
    return Path(str(data[CONF_DEVICE])).exists()


def present_serial_ports() -> list[str]:
    """Serial devices worth naming when a port will not open.

    A stable name appears under ``/dev/serial/by-id``; the same device is also
    reachable as ``ttyUSB*``, ``ttyACM*`` or a board UART such as ``ttyAMA*``. All
    of them are listed, because picking one of the other names of the same port is
    a common mistake.
    """
    patterns = ("serial/by-id/*", "ttyUSB*", "ttyACM*", "ttyAMA*")
    found: set[str] = set()
    for pattern in patterns:
        found.update(
            f"/dev/{path.name}" if "by-id" not in pattern else str(path)
            for path in Path("/dev").glob(pattern)
        )
    return sorted(found)


def held_serial_links(hass: HomeAssistant) -> list[str]:
    """Serial devices the modbus component already has a connection for."""
    connections = hass.data.get(CONNECTIONS_STORE) or {}
    found = []
    for key in connections:
        if isinstance(key, tuple) and len(key) == 2 and key[0] == "serial":
            found.append(str(key[1]))
    return sorted(found)


def same_device_under_another_path(hass: HomeAssistant, data: Mapping[str, Any]) -> str | None:
    """A path the modbus component holds for the same device as the one submitted.

    ``/dev/serial/by-id/...`` and ``/dev/ttyUSB0`` are the same port under two
    names. The modbus component keys connections by the name it was given, so the
    port looks free here and then fails to open.
    """
    if data[CONF_TYPE] != TYPE_SERIAL:
        return None
    wanted = Path(str(data[CONF_DEVICE]))
    try:
        wanted_device = wanted.resolve()
    except OSError:
        return None
    for held in held_serial_links(hass):
        if held == str(data[CONF_DEVICE]):
            continue
        try:
            if Path(held).resolve() == wanted_device:
                return held
        except OSError:
            continue
    return None


def yaml_hubs_using(hass: HomeAssistant) -> list[tuple[str, str]]:
    """Serial ports a ``modbus:`` setup in configuration.yaml holds, with the hub name."""
    hubs = hass.data.get(YAML_HUBS_STORE) or {}
    found: list[tuple[str, str]] = []
    for name, hub in hubs.items():
        endpoint = getattr(hub, "endpoint", None)
        if isinstance(endpoint, tuple) and len(endpoint) == 2 and endpoint[0] == "serial":
            found.append((str(name), str(endpoint[1])))
    return sorted(found)


def yaml_hub_for(hass: HomeAssistant, data: Mapping[str, Any]) -> str | None:
    """The hub name that already holds this device, under any of its names."""
    if data[CONF_TYPE] != TYPE_SERIAL:
        return None
    device = Path(str(data[CONF_DEVICE]))
    try:
        wanted = device.resolve()
    except OSError:
        wanted = device
    for name, port in yaml_hubs_using(hass):
        if port == str(data[CONF_DEVICE]):
            return name
        try:
            if Path(port).resolve() == wanted:
                return name
        except OSError:
            continue
    return None
