"""Diagnostics carry what helps and drop the serial installation path."""

from __future__ import annotations

from typing import Any

from homeassistant.const import CONF_DEVICE
from homeassistant.core import HomeAssistant
from modbus_connection import IllegalDataAddressError, ModbusTimeoutError
from modbus_connection.mock import MockModbusUnit
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.systemevar_hertz.const import (
    CONF_BAUDRATE,
    CONF_PARITY,
    CONF_STOPBITS,
    CONF_TYPE,
    CONF_UNIT_ID,
    DOMAIN,
    TYPE_SERIAL,
)
from custom_components.systemevar_hertz.diagnostics import (
    async_get_config_entry_diagnostics,
    async_get_device_diagnostics,
)


async def test_diagnostics_report_the_drive(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    mock_unit: MockModbusUnit,
) -> None:
    """Measurements, settings, counters, versions and raw registers reach the file."""
    diagnostics = await async_get_config_entry_diagnostics(hass, loaded_entry)

    assert diagnostics["entry"][CONF_UNIT_ID] == 1
    assert diagnostics["manufacturer"] == "Systeme Electric"
    assert diagnostics["model"] == "STV050"
    assert diagnostics["measurements"]["frequency"] == 25.0
    assert diagnostics["measurements"]["output_current"] == 1.0
    assert diagnostics["measurements"]["bus_setpoint_frequency"] == 25.0
    assert diagnostics["operation"] == {"status_word": 1, "status": "FORWARD"}
    assert diagnostics["fault"] == {"fault_code": 0, "code": "NO_FAULT"}
    assert diagnostics["settings"]["load_type"] == 2
    assert diagnostics["settings"]["max_frequency"] == 50.0
    assert diagnostics["settings"]["upper_frequency"] == 50.0
    assert diagnostics["settings"]["current_resolution"] == 0
    assert diagnostics["counters"]["run_hours"] == 120
    assert diagnostics["counters"]["powered_hours"] == 150
    assert diagnostics["counters"]["energy"] == 42
    assert diagnostics["firmware_version"] == "V1.120-2"
    assert diagnostics["firmware_version_error"] is None
    assert diagnostics["versions"] == {"integration": "0.1.0", "library": "0.1.0"}
    assert diagnostics["last_error"] is None
    assert diagnostics["last_fast_report"]["updated"] == ["fault", "operation", "readings"]
    assert diagnostics["last_fast_report"]["failed"] == {}
    assert diagnostics["raw_registers"]["holding"][0x701C] == 5000
    assert "raw_registers_error" not in diagnostics


async def test_the_device_diagnostics_use_the_same_collector(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
) -> None:
    """The per-device menu returns the same complete view as the entry."""
    diagnostics = await async_get_device_diagnostics(hass, loaded_entry, object())
    assert diagnostics["model"] == "STV050"
    assert diagnostics["raw_registers"]["holding"][0xF000] == 2


async def test_diagnostics_redact_the_serial_port(
    hass: HomeAssistant,
    patched_unit: MockModbusUnit,
) -> None:
    """The port path says where the installation is, so it is cut."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="SystemeVar Hertz STV050 (address 1)",
        data={
            CONF_TYPE: TYPE_SERIAL,
            CONF_DEVICE: "/dev/serial/by-id/usb-FTDI-if00-port0",
            CONF_BAUDRATE: 9600,
            CONF_PARITY: "N",
            CONF_STOPBITS: 1,
            CONF_UNIT_ID: 1,
        },
        unique_id="serial:/dev/serial/by-id/usb-FTDI-if00-port0:9600:N:1#1",
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    diagnostics = await async_get_config_entry_diagnostics(hass, entry)

    assert diagnostics["entry"][CONF_DEVICE] == "**REDACTED**"
    assert diagnostics["entry"][CONF_TYPE] == TYPE_SERIAL
    assert "/dev/serial/by-id" not in str(diagnostics)


async def test_diagnostics_survive_a_silent_drive(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    mock_unit: MockModbusUnit,
) -> None:
    """A user can still download diagnostics while the drive is off."""
    mock_unit.fail_requests(ModbusTimeoutError())
    await loaded_entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    diagnostics = await async_get_config_entry_diagnostics(hass, loaded_entry)

    assert "raw_registers" not in diagnostics
    assert diagnostics["raw_registers_error"] == "ModbusTimeoutError"
    assert diagnostics["last_error"] == "ModbusTimeoutError"
    assert diagnostics["entry"][CONF_UNIT_ID] == 1
    assert diagnostics["versions"]["library"] == "0.1.0"


async def test_a_missing_firmware_part_is_an_explicit_error(
    hass: HomeAssistant,
    mock_unit: MockModbusUnit,
    mock_entry: MockConfigEntry,
) -> None:
    """A version that was not read is a null plus the exchange error, not a guess."""
    mock_unit.fail_read(0xF935, IllegalDataAddressError("no build"))
    mock_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()

    diagnostics = await async_get_config_entry_diagnostics(hass, mock_entry)

    assert diagnostics["firmware_version"] is None
    assert diagnostics["firmware_version_error"] == "ModbusExceptionError"
    assert diagnostics["versions"]["integration"] == "0.1.0"


async def test_the_diagnostics_shape_is_snapshotted(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    snapshot: Any,
) -> None:
    """The shape of the file is the contract with the user who sends it to support."""
    diagnostics = await async_get_config_entry_diagnostics(hass, loaded_entry)
    diagnostics.pop("versions")
    assert diagnostics == snapshot
