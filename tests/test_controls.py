"""Frequency setpoint, operation selection, fault reset and their guards."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.const import STATE_OFF, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er
from modbus_connection import IllegalDataAddressError, ModbusTimeoutError
from modbus_connection.mock import MockModbusUnit
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.systemevar_hertz.const import DOMAIN


def _entity_id(hass: HomeAssistant, entry: MockConfigEntry, domain: str, key: str) -> str:
    """Look an entity up by its unique id, independent of the device name."""
    registry = er.async_get(hass)
    found = registry.async_get_entity_id(domain, DOMAIN, f"{entry.entry_id}_{key}")
    assert found is not None
    return found


def _enable_entity(hass: HomeAssistant, entry: MockConfigEntry, domain: str, key: str) -> str:
    """Turn on an entity that ships disabled, and return its id."""
    found = _entity_id(hass, entry, domain, key)
    er.async_get(hass).async_update_entity(found, disabled_by=None)
    return found


def _mirror_commands(unit: MockModbusUnit) -> None:
    """Make the mock drive reflect a command in the status word it reports next."""

    def on_write(event: Any) -> None:
        if event.address != 0x2000:
            return
        command = event.values[0]
        if command == 1:
            unit.holding[0x3000] = [1]
        elif command == 2:
            unit.holding[0x3000] = [2]
        elif command == 6:
            unit.holding[0x3000] = [3]
        elif command == 7:
            unit.holding[0x8000] = [0]

    unit.on_write(on_write)


def _mirror_setpoint(unit: MockModbusUnit) -> None:
    """Make the mock drive reflect the written setpoint in D0.28."""
    unit.on_write(
        lambda event: (
            unit.holding.__setitem__(0x701C, [event.values[0]]) if event.address == 0x1000 else None
        )
    )


async def _set_number(hass: HomeAssistant, entity_id: str, value: float) -> None:
    """Call the number.set_value service and wait for the state update."""
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": entity_id, "value": value},
        blocking=True,
    )
    await hass.async_block_till_done()


async def _select(hass: HomeAssistant, entity_id: str, option: str) -> None:
    """Call the select.select_option service and wait for the state update."""
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": entity_id, "option": option},
        blocking=True,
    )
    await hass.async_block_till_done()


async def test_frequency_setpoint_shows_hertz_and_effective_max(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
) -> None:
    """The number reads the bus setpoint and adopts the narrower drive limit."""
    entity_id = _entity_id(hass, loaded_entry, "number", "frequency_setpoint")
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == "25.0"
    assert state.attributes["unit_of_measurement"] == "Hz"
    assert state.attributes["min"] == 0.0
    assert state.attributes["max"] == 50.0
    assert state.attributes["step"] == 0.01


async def test_upper_speed_limits_below_maximum_frequency(
    hass: HomeAssistant,
    mock_unit: MockModbusUnit,
    mock_entry: MockConfigEntry,
) -> None:
    """An upper speed of 50 Hz limits a 100 Hz F0.10 maximum."""
    mock_unit.holding[0xF00A] = [1000]
    mock_unit.holding[0xF00C] = [500]
    mock_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()
    entity_id = _entity_id(hass, mock_entry, "number", "frequency_setpoint")
    assert hass.states.get(entity_id).attributes["max"] == 50.0

    await _set_number(hass, entity_id, 50.0)
    assert hass.states.get(entity_id).state == "50.0"
    writes: list[Any] = []
    mock_unit.on_write(writes.append)
    with pytest.raises(ServiceValidationError):
        await _set_number(hass, entity_id, 50.01)
    assert writes == []


async def test_number_is_unavailable_without_both_limits(
    hass: HomeAssistant,
    mock_unit: MockModbusUnit,
    mock_entry: MockConfigEntry,
) -> None:
    """Without either frequency limit the number cannot know its range."""
    mock_unit.fail_read(0xF00C, IllegalDataAddressError("no upper frequency"))
    mock_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get(_entity_id(hass, mock_entry, "number", "frequency_setpoint"))
    assert state is not None
    assert state.state == STATE_UNAVAILABLE


async def test_frequency_write_round_trip_refreshes(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    mock_unit: MockModbusUnit,
) -> None:
    """A valid setpoint writes once and then reflects the updated bus register."""
    _mirror_setpoint(mock_unit)
    writes: list[Any] = []
    mock_unit.on_write(writes.append)
    entity_id = _entity_id(hass, loaded_entry, "number", "frequency_setpoint")
    initial_reads = len(mock_unit.read_events)

    await _set_number(hass, entity_id, 12.5)

    assert [(event.address, event.values, event.function_code) for event in writes] == [
        (0x1000, [2500], 0x06)
    ]
    assert hass.states.get(entity_id).state == "12.5"
    assert len(mock_unit.read_events) == initial_reads + 5


async def test_frequency_out_of_range_is_rejected_before_the_bus(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    mock_unit: MockModbusUnit,
) -> None:
    """A value above the effective limit never reaches the unit."""
    writes: list[Any] = []
    mock_unit.on_write(writes.append)
    entity_id = _entity_id(hass, loaded_entry, "number", "frequency_setpoint")

    with pytest.raises(ServiceValidationError) as caught:
        await hass.services.async_call(
            "number",
            "set_value",
            {"entity_id": entity_id, "value": 50.01},
            blocking=True,
        )

    assert caught.value.translation_key == "out_of_range"
    assert writes == []
    assert hass.states.get(entity_id).state == "25.0"
    with pytest.raises(ServiceValidationError) as direct:
        await loaded_entry.runtime_data.async_set_frequency(50.01)
    assert direct.value.translation_key == "frequency_out_of_range"
    assert writes == []


@pytest.mark.parametrize(
    ("register", "value"),
    [(0xF003, 8), (0xF007, 1)],
)
async def test_frequency_source_must_be_the_bus(
    hass: HomeAssistant,
    mock_unit: MockModbusUnit,
    mock_entry: MockConfigEntry,
    register: int,
    value: int,
) -> None:
    """A known non-bus frequency source refuses the write and names F0.03/F0.07."""
    mock_unit.holding[register] = [value]
    mock_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()
    writes: list[Any] = []
    mock_unit.on_write(writes.append)
    entity_id = _entity_id(hass, mock_entry, "number", "frequency_setpoint")

    with pytest.raises(ServiceValidationError) as caught:
        await _set_number(hass, entity_id, 20.0)

    assert caught.value.translation_key == "frequency_source_not_bus"
    assert writes == []
    assert hass.states.get(entity_id).state == "25.0"


async def test_frequency_limits_unknown_refuses_a_direct_write(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    mock_unit: MockModbusUnit,
) -> None:
    """The coordinator also defends its own callers when limits are missing."""
    writes: list[Any] = []
    mock_unit.on_write(writes.append)
    coordinator = loaded_entry.runtime_data
    coordinator.device.settings._values.pop("max_frequency", None)

    with pytest.raises(ServiceValidationError) as caught:
        await coordinator.async_set_frequency(25.0)

    assert caught.value.translation_key == "frequency_limits_unavailable"
    assert writes == []


async def test_a_library_range_error_is_also_translated(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
) -> None:
    """A range refusal from the library falls back to the integration's message."""
    coordinator = loaded_entry.runtime_data
    with (
        patch.object(
            coordinator.device,
            "async_set_frequency",
            new=AsyncMock(side_effect=ValueError("range")),
        ),
        pytest.raises(ServiceValidationError) as caught,
    ):
        await coordinator.async_set_frequency(25.0)

    assert caught.value.translation_key == "frequency_out_of_range"


@pytest.mark.parametrize(
    ("error", "translation_key"),
    [
        pytest.param(ModbusTimeoutError(), "no_answer", id="no-answer"),
        pytest.param(IllegalDataAddressError("refused"), "device_rejected", id="refused"),
    ],
)
async def test_frequency_write_errors_are_translated(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    mock_unit: MockModbusUnit,
    error: Exception,
    translation_key: str,
) -> None:
    """Transport failures become the integration's translated error."""
    mock_unit.fail_write(0x1000, error)
    entity_id = _entity_id(hass, loaded_entry, "number", "frequency_setpoint")

    with pytest.raises(HomeAssistantError) as caught:
        await _set_number(hass, entity_id, 20.0)

    assert caught.value.translation_key == translation_key
    assert hass.states.get(entity_id).state == "25.0"


async def test_a_failed_refresh_after_a_write_keeps_the_write(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    mock_unit: MockModbusUnit,
) -> None:
    """The write already happened; a later failed poll must not turn it into an error."""
    writes: list[Any] = []
    mock_unit.on_write(writes.append)
    original = loaded_entry.runtime_data.device.async_set_frequency

    async def write_then_silence(value: float) -> None:
        await original(value)
        mock_unit.fail_requests(ModbusTimeoutError())

    with patch.object(
        loaded_entry.runtime_data.device,
        "async_set_frequency",
        new=write_then_silence,
    ):
        await _set_number(
            hass,
            _entity_id(hass, loaded_entry, "number", "frequency_setpoint"),
            20.0,
        )

    assert len(writes) == 1
    assert writes[0].address == 0x1000
    assert loaded_entry.runtime_data.last_error == "ModbusTimeoutError"


@pytest.mark.parametrize(
    ("status", "expected"),
    [(1, "forward"), (2, "reverse"), (3, "stop")],
)
async def test_operation_selector_follows_the_status_word(
    hass: HomeAssistant,
    mock_unit: MockModbusUnit,
    mock_entry: MockConfigEntry,
    status: int,
    expected: str,
) -> None:
    """The current option is derived from the drive's word, not from a local wish."""
    mock_unit.holding[0x3000] = [status]
    mock_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get(_entity_id(hass, mock_entry, "select", "operation"))
    assert state is not None and state.state == expected


@pytest.mark.parametrize(
    ("option", "current", "command", "new_status"),
    [
        ("forward", 3, 1, 1),
        ("reverse", 3, 2, 2),
        ("stop", 1, 6, 3),
    ],
)
async def test_operation_select_sends_the_documented_command(
    hass: HomeAssistant,
    mock_unit: MockModbusUnit,
    mock_entry: MockConfigEntry,
    option: str,
    current: int,
    command: int,
    new_status: int,
) -> None:
    """Each selector option becomes one function-0x06 control-word write."""
    mock_unit.holding[0x3000] = [current]
    _mirror_commands(mock_unit)
    mock_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()
    writes: list[Any] = []
    mock_unit.on_write(writes.append)
    entity_id = _entity_id(hass, mock_entry, "select", "operation")

    await _select(hass, entity_id, option)

    assert [(event.address, event.values, event.function_code) for event in writes] == [
        (0x2000, [command], 0x06)
    ]
    assert hass.states.get(entity_id).state == option


async def test_repeating_the_current_operation_writes_nothing(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    mock_unit: MockModbusUnit,
) -> None:
    """Choosing forward while already running forward is a no-op."""
    writes: list[Any] = []
    mock_unit.on_write(writes.append)
    entity_id = _entity_id(hass, loaded_entry, "select", "operation")

    await _select(hass, entity_id, "forward")

    assert writes == []


@pytest.mark.parametrize("fault_code", [16, 1234])
async def test_a_fault_blocks_start_even_when_its_code_is_unknown(
    hass: HomeAssistant,
    mock_unit: MockModbusUnit,
    mock_entry: MockConfigEntry,
    fault_code: int,
) -> None:
    """Any non-zero raw fault code blocks a start, not only named ones."""
    mock_unit.holding[0x3000] = [3]
    mock_unit.holding[0x8000] = [fault_code]
    mock_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()
    writes: list[Any] = []
    mock_unit.on_write(writes.append)
    entity_id = _entity_id(hass, mock_entry, "select", "operation")

    with pytest.raises(ServiceValidationError) as caught:
        await _select(hass, entity_id, "forward")

    assert caught.value.translation_key == "fault_active"
    assert writes == []
    assert hass.states.get(entity_id).state == "stop"


async def test_command_source_must_accept_the_bus(
    hass: HomeAssistant,
    mock_unit: MockModbusUnit,
    mock_entry: MockConfigEntry,
) -> None:
    """A drive configured for panel commands refuses the start in the integration."""
    mock_unit.holding[0x3000] = [3]
    mock_unit.holding[0xF002] = [0]
    mock_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()
    writes: list[Any] = []
    mock_unit.on_write(writes.append)

    with pytest.raises(ServiceValidationError) as caught:
        await _select(hass, _entity_id(hass, mock_entry, "select", "operation"), "forward")

    assert caught.value.translation_key == "command_source_not_bus"
    assert writes == []


async def test_reverse_on_the_fly_is_blocked_until_stopped(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    mock_unit: MockModbusUnit,
) -> None:
    """The first version requires a stop before changing direction."""
    writes: list[Any] = []
    mock_unit.on_write(writes.append)
    entity_id = _entity_id(hass, loaded_entry, "select", "operation")

    with pytest.raises(ServiceValidationError) as caught:
        await _select(hass, entity_id, "reverse")

    assert caught.value.translation_key == "stop_before_direction_change"
    assert writes == []
    assert hass.states.get(entity_id).state == "forward"


async def test_stop_is_allowed_even_with_a_fault_and_wrong_source(
    hass: HomeAssistant,
    mock_unit: MockModbusUnit,
    mock_entry: MockConfigEntry,
) -> None:
    """The safe stop is not hidden by the start guards."""
    mock_unit.holding[0x8000] = [16]
    mock_unit.holding[0xF002] = [0]
    _mirror_commands(mock_unit)
    mock_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()
    writes: list[Any] = []
    mock_unit.on_write(writes.append)
    entity_id = _entity_id(hass, mock_entry, "select", "operation")

    await _select(hass, entity_id, "stop")

    assert [(event.address, event.values) for event in writes] == [(0x2000, [6])]
    assert hass.states.get(entity_id).state == "stop"


async def test_an_unknown_option_is_refused_without_a_write(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    mock_unit: MockModbusUnit,
) -> None:
    """The coordinator does not trust an option that bypasses the entity enum."""
    writes: list[Any] = []
    mock_unit.on_write(writes.append)

    with pytest.raises(ServiceValidationError) as caught:
        await loaded_entry.runtime_data.async_select_operation("jump")

    assert caught.value.translation_key == "invalid_operation"
    assert writes == []


@pytest.mark.parametrize(
    ("error", "translation_key"),
    [
        pytest.param(ModbusTimeoutError(), "no_answer", id="no-answer"),
        pytest.param(IllegalDataAddressError("refused"), "device_rejected", id="refused"),
    ],
)
async def test_operation_write_errors_are_translated_and_keep_state(
    hass: HomeAssistant,
    mock_unit: MockModbusUnit,
    mock_entry: MockConfigEntry,
    error: Exception,
    translation_key: str,
) -> None:
    """A failed command keeps the state the drive last reported."""
    mock_unit.holding[0x3000] = [3]
    mock_unit.fail_write(0x2000, error)
    mock_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()
    entity_id = _entity_id(hass, mock_entry, "select", "operation")

    with pytest.raises(HomeAssistantError) as caught:
        await _select(hass, entity_id, "forward")

    assert caught.value.translation_key == translation_key
    assert hass.states.get(entity_id).state == "stop"


async def test_reset_button_is_disabled_by_default(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
) -> None:
    """Fault reset is opt-in because resetting can restart the drive."""
    registry = er.async_get(hass)
    found = registry.async_get(_entity_id(hass, loaded_entry, "button", "reset_fault"))
    assert found is not None
    assert found.disabled_by is not None
    assert hass.states.get(found.entity_id) is None


async def test_enabled_reset_button_sends_the_reset_command(
    hass: HomeAssistant,
    mock_unit: MockModbusUnit,
    mock_entry: MockConfigEntry,
) -> None:
    """After the user enables it, pressing writes one command 7 and refreshes."""
    mock_unit.holding[0x8000] = [16]
    _mirror_commands(mock_unit)
    mock_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()
    button = _enable_entity(hass, mock_entry, "button", "reset_fault")
    await hass.config_entries.async_reload(mock_entry.entry_id)
    await hass.async_block_till_done()
    writes: list[Any] = []
    mock_unit.on_write(writes.append)

    await hass.services.async_call("button", "press", {"entity_id": button}, blocking=True)
    await hass.async_block_till_done()

    assert [(event.address, event.values, event.function_code) for event in writes] == [
        (0x2000, [7], 0x06)
    ]
    fault = _entity_id(hass, mock_entry, "binary_sensor", "fault")
    assert hass.states.get(fault).state == STATE_OFF


async def test_reset_without_a_fault_is_still_sent(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    mock_unit: MockModbusUnit,
) -> None:
    """The button is not conditionally hidden while no fault is active."""
    button = _enable_entity(hass, loaded_entry, "button", "reset_fault")
    await hass.config_entries.async_reload(loaded_entry.entry_id)
    await hass.async_block_till_done()
    writes: list[Any] = []
    mock_unit.on_write(writes.append)

    await hass.services.async_call("button", "press", {"entity_id": button}, blocking=True)
    await hass.async_block_till_done()

    assert [(event.address, event.values) for event in writes] == [(0x2000, [7])]


async def test_reset_write_error_is_translated(
    hass: HomeAssistant,
    mock_unit: MockModbusUnit,
    mock_entry: MockConfigEntry,
) -> None:
    """A reset that times out reaches the user as the translated write failure."""
    mock_unit.fail_write(0x2000, ModbusTimeoutError())
    mock_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()
    button = _enable_entity(hass, mock_entry, "button", "reset_fault")
    await hass.config_entries.async_reload(mock_entry.entry_id)
    await hass.async_block_till_done()

    with pytest.raises(HomeAssistantError) as caught:
        await hass.services.async_call("button", "press", {"entity_id": button}, blocking=True)

    assert caught.value.translation_key == "no_answer"


async def test_control_writes_never_touch_settings_parameters(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    mock_unit: MockModbusUnit,
) -> None:
    """The integration only writes the setpoint and control word, never F/Fd/F7/F9."""
    _mirror_setpoint(mock_unit)
    _mirror_commands(mock_unit)
    writes: list[Any] = []
    mock_unit.on_write(writes.append)

    await _set_number(hass, _entity_id(hass, loaded_entry, "number", "frequency_setpoint"), 12.5)
    await _select(hass, _entity_id(hass, loaded_entry, "select", "operation"), "stop")
    await loaded_entry.runtime_data.async_reset_fault()

    assert [event.address for event in writes] == [0x1000, 0x2000, 0x2000]
    assert all(event.function_code == 0x06 for event in writes)
