"""Shared fixtures for the SystemeVar Hertz tests."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import pytest
from homeassistant.const import CONF_DEVICE, CONF_HOST, CONF_PORT
from modbus_connection.mock import MockModbusConnection, MockModbusUnit
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.systemevar_hertz.const import (
    CONF_BAUDRATE,
    CONF_PARITY,
    CONF_STOPBITS,
    CONF_TYPE,
    CONF_UNIT_ID,
    DOMAIN,
    TYPE_TCP,
)

if TYPE_CHECKING:
    from collections.abc import Generator


SETUP_UNIT = "custom_components.systemevar_hertz.async_get_unit"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> Generator[None]:
    """Let the harness load this custom component in every test."""
    yield


def seed_drive(unit: MockModbusUnit) -> MockModbusUnit:
    """Put a running drive with its factory settings into the holding registers."""
    unit.holding[0x7000] = [250, 125, 3100, 220, 100, 5, 125]
    unit.holding[0x7013] = [1450]
    unit.holding[0x701C] = [5000]
    unit.holding[0x3000] = [1]
    unit.holding[0x8000] = [0]
    unit.holding[0xF000] = [2, 0, 2, 9, 0, 0, 100, 0, 500, 0, 500, 0, 500]
    unit.holding[0xFD06] = [0]
    unit.holding[0xF709] = [120, 3, 1120, 1, 150, 42]
    unit.holding[0xF935] = [2]
    return unit


@pytest.fixture
def mock_unit() -> MockModbusUnit:
    """A unit whose registers hold the running drive used by the tests."""
    return seed_drive(MockModbusConnection().for_unit(1))


@pytest.fixture(autouse=True)
def patched_unit(mock_unit: MockModbusUnit) -> Generator[MockModbusUnit]:
    """Hand the integration the seeded unit instead of opening a socket."""
    with patch(SETUP_UNIT, return_value=mock_unit):
        yield mock_unit


@pytest.fixture
def tcp_form() -> dict[str, Any]:
    """What the user submits on the network step."""
    return {CONF_HOST: "192.168.1.50", CONF_PORT: 502, CONF_UNIT_ID: 1}


@pytest.fixture
def entry_data(tcp_form: dict[str, Any]) -> dict[str, Any]:
    """Data of an entry for one drive behind a Modbus TCP gateway."""
    return {CONF_TYPE: TYPE_TCP, **tcp_form}


@pytest.fixture
def serial_form() -> dict[str, Any]:
    """What the user submits on the serial step."""
    return {
        CONF_DEVICE: "/dev/ttyUSB0",
        CONF_BAUDRATE: 9600,
        CONF_PARITY: "N",
        CONF_STOPBITS: 1,
        CONF_UNIT_ID: 1,
    }


@pytest.fixture
def mock_entry(entry_data: dict[str, Any]) -> MockConfigEntry:
    """A config entry describing that drive."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="SystemeVar Hertz STV050 (address 1)",
        data=entry_data,
        unique_id="tcp:192.168.1.50:502#1",
    )


@pytest.fixture
async def loaded_entry(
    hass: Any, mock_entry: MockConfigEntry, patched_unit: MockModbusUnit
) -> MockConfigEntry:
    """Add the entry and set it up, as Home Assistant does on start."""
    mock_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()
    return mock_entry
