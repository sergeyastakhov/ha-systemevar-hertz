"""Setup, unload, polling cadence and the unavailable threshold."""

from __future__ import annotations

import logging
from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from modbus_connection import IllegalDataAddressError, ModbusExceptionError, ModbusTimeoutError
from modbus_connection.mock import MockModbusUnit
from pytest_homeassistant_custom_component.common import MockConfigEntry
from systemevar_hertz_modbus_library import SystemeVarHertzDevice

from custom_components.systemevar_hertz.const import (
    DOMAIN,
    MAX_CONSECUTIVE_FAILURES,
    SETTINGS_EVERY,
)


def _entity_id(hass: HomeAssistant, entry: MockConfigEntry, domain: str, key: str) -> str:
    """Look an entity up by its unique id, independent of the device name."""
    registry = er.async_get(hass)
    found = registry.async_get_entity_id(domain, DOMAIN, f"{entry.entry_id}_{key}")
    assert found is not None
    return found


async def test_setup_loads_the_drive_and_its_entities(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    mock_unit: MockModbusUnit,
) -> None:
    """A successful first poll loads the entry and writes the fast state."""
    assert loaded_entry.state is ConfigEntryState.LOADED
    assert isinstance(loaded_entry.runtime_data.device, SystemeVarHertzDevice)
    state = hass.states.get(_entity_id(hass, loaded_entry, "sensor", "output_frequency"))
    assert state is not None
    assert state.state == "25.0"
    assert state.attributes["unit_of_measurement"] == "Hz"
    assert mock_unit.connected is True


async def test_first_poll_reads_every_component_block(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    mock_unit: MockModbusUnit,
) -> None:
    """The first poll reads telemetry, settings and information exactly once."""
    events = mock_unit.read_events
    assert [(event.address, event.count) for event in events] == [
        (0x7000, 7),
        (0x7013, 1),
        (0x701C, 1),
        (0x3000, 1),
        (0x8000, 1),
        (0xF000, 13),
        (0xFD06, 1),
        (0xF709, 6),
        (0xF935, 1),
    ]


async def test_slow_blocks_are_read_every_twelfth_poll(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    mock_unit: MockModbusUnit,
) -> None:
    """Between minute reads only the fast telemetry blocks are polled."""
    coordinator = loaded_entry.runtime_data
    initial = len(mock_unit.read_events)
    await coordinator.async_refresh()
    assert len(mock_unit.read_events) == initial + 5

    for _ in range(SETTINGS_EVERY - 2):
        await coordinator.async_refresh()
    assert len(mock_unit.read_events) == initial + 5 + 5 * (SETTINGS_EVERY - 2)

    await coordinator.async_refresh()
    assert len(mock_unit.read_events) == initial + 5 + 5 * (SETTINGS_EVERY - 2) + 9


async def test_three_failed_polls_make_the_entities_unavailable(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    mock_unit: MockModbusUnit,
    caplog: object,
) -> None:
    """A single lost frame is tolerated; a run of them is an outage."""
    entity = _entity_id(hass, loaded_entry, "sensor", "output_frequency")
    assert hass.states.get(entity).state == "25.0"
    caplog.set_level(logging.DEBUG, logger="custom_components.systemevar_hertz.coordinator")
    mock_unit.fail_requests(ModbusTimeoutError())
    coordinator = loaded_entry.runtime_data
    for _ in range(MAX_CONSECUTIVE_FAILURES - 1):
        await coordinator.async_refresh()
        await hass.async_block_till_done()
    assert hass.states.get(entity).state == "25.0"

    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(entity).state == STATE_UNAVAILABLE
    assert coordinator.last_error == "ModbusTimeoutError"

    mock_unit.fail_requests(None)
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(entity).state == "25.0"
    assert sum("marking unavailable" in record.message for record in caplog.records) == 1
    assert sum("answering again" in record.message for record in caplog.records) == 1


async def test_a_single_lost_poll_recovers_without_unavailable_log(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    mock_unit: MockModbusUnit,
    caplog: object,
) -> None:
    """A one-frame failure is tolerated and does not produce an outage log line."""
    entity = _entity_id(hass, loaded_entry, "sensor", "output_frequency")
    coordinator = loaded_entry.runtime_data
    caplog.set_level(logging.DEBUG, logger="custom_components.systemevar_hertz.coordinator")
    mock_unit.fail_requests(ModbusTimeoutError())
    await coordinator.async_refresh()
    assert hass.states.get(entity).state == "25.0"

    mock_unit.fail_requests(None)
    await coordinator.async_refresh()
    assert hass.states.get(entity).state == "25.0"
    assert coordinator._failures == 0
    assert not any("marking unavailable" in record.message for record in caplog.records)


async def test_a_failed_fast_component_counts_as_a_failed_poll(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    mock_unit: MockModbusUnit,
) -> None:
    """A component refused inside the fast poll is not ignored."""
    mock_unit.fail_read(0x3000, IllegalDataAddressError("no status"))
    coordinator = loaded_entry.runtime_data

    for _ in range(MAX_CONSECUTIVE_FAILURES):
        await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert coordinator.last_update_success is False
    assert "operation" in coordinator.last_report.failed
    assert coordinator.last_error == "ModbusExceptionError"


async def test_a_failed_component_is_reported_in_the_last_report(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    mock_unit: MockModbusUnit,
) -> None:
    """A failed fast component keeps its exception and the other results."""
    mock_unit.fail_read(0x3000, IllegalDataAddressError("no status"))
    coordinator = loaded_entry.runtime_data

    await coordinator.async_refresh()

    assert coordinator.last_report is not None
    assert isinstance(coordinator.last_report.failed["operation"], ModbusExceptionError)
    assert coordinator.last_report.updated == {"readings", "fault"}
    assert coordinator.last_update_success is True


async def test_slow_component_failures_leave_the_entry_available(
    hass: HomeAssistant,
    mock_unit: MockModbusUnit,
    mock_entry: MockConfigEntry,
) -> None:
    """Missing Fd.06 and F9.53 do not hide telemetry or unload the entry."""
    mock_unit.fail_read(0xFD06, IllegalDataAddressError("no resolution"))
    mock_unit.fail_read(0xF935, IllegalDataAddressError("no build"))
    mock_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_entry.state is ConfigEntryState.LOADED
    state = hass.states.get(_entity_id(hass, mock_entry, "sensor", "output_frequency"))
    assert state is not None
    assert state.state == "25.0"
    assert mock_entry.runtime_data.device.current_resolution.code is None
    assert mock_entry.runtime_data.device.firmware_version is None
    assert mock_entry.runtime_data.last_error == "ModbusExceptionError"


async def test_a_slow_read_exception_does_not_raise_out_of_the_poll(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
) -> None:
    """An exception from the minute read is logged and the fast state stays useful."""
    coordinator = loaded_entry.runtime_data
    coordinator._polls = SETTINGS_EVERY
    with patch.object(
        coordinator.device,
        "async_update_info",
        new=AsyncMock(side_effect=ModbusTimeoutError()),
    ):
        await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert coordinator.last_update_success is True
    assert coordinator.last_error == "ModbusTimeoutError"
    state = hass.states.get(_entity_id(hass, loaded_entry, "sensor", "output_frequency"))
    assert state is not None
    assert state.state == "25.0"


async def test_a_silent_drive_at_startup_retries_later(
    hass: HomeAssistant,
    mock_entry: MockConfigEntry,
    mock_unit: MockModbusUnit,
) -> None:
    """A drive that is off when Home Assistant starts is retried, not dropped."""
    mock_unit.fail_requests(ModbusTimeoutError())
    mock_entry.add_to_hass(hass)

    assert not await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_entry.state is ConfigEntryState.SETUP_RETRY


async def test_unload_and_reload_do_not_write_commands(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    mock_unit: MockModbusUnit,
) -> None:
    """Unload stops the poll and reload starts it without touching the control word."""
    writes: list[object] = []
    mock_unit.on_write(writes.append)
    assert writes == []

    assert await hass.config_entries.async_unload(loaded_entry.entry_id)
    await hass.async_block_till_done()
    assert loaded_entry.state is ConfigEntryState.NOT_LOADED
    assert writes == []

    assert await hass.config_entries.async_setup(loaded_entry.entry_id)
    await hass.async_block_till_done()
    assert loaded_entry.state is ConfigEntryState.LOADED
    assert writes == []
    assert (
        hass.states.get(_entity_id(hass, loaded_entry, "binary_sensor", "running")).state
        == STATE_ON
    )


async def test_a_failed_unload_keeps_the_entry(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    """When a platform refuses to unload, the entry stays loaded."""
    with patch.object(
        hass.config_entries,
        "async_unload_platforms",
        AsyncMock(return_value=False),
    ):
        assert not await hass.config_entries.async_unload(loaded_entry.entry_id)

    assert loaded_entry.state is ConfigEntryState.FAILED_UNLOAD
