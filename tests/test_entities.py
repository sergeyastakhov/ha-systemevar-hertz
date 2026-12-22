"""Entity composition, values, units, categories and the device card."""

from __future__ import annotations

from typing import Any

import pytest
from homeassistant.const import (
    STATE_OFF,
    STATE_ON,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from modbus_connection import IllegalDataAddressError
from modbus_connection.mock import MockModbusUnit
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.systemevar_hertz import (
    binary_sensor as binary_sensor_platform,
)
from custom_components.systemevar_hertz import button as button_platform
from custom_components.systemevar_hertz import number as number_platform
from custom_components.systemevar_hertz import select as select_platform
from custom_components.systemevar_hertz import sensor as sensor_platform
from custom_components.systemevar_hertz.const import DOMAIN

SENSOR_STATES = (
    ("output_frequency", "25.0", "Hz", "frequency"),
    ("target_frequency", "12.5", "Hz", "frequency"),
    ("dc_voltage", "310.0", "V", "voltage"),
    ("output_voltage", "220", "V", "voltage"),
    ("output_current", "1.0", "A", "current"),
    ("output_power", "0.5", "kW", "power"),
    ("torque", "12.5", "%", None),
    ("motor_speed", "1450", "rpm", None),
    ("energy", "42", "kWh", "energy"),
)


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


async def test_measurements_have_values_units_and_classes(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
) -> None:
    """Every measurement reaches the state machine in its documented unit."""
    for key, value, unit, device_class in SENSOR_STATES:
        state = hass.states.get(_entity_id(hass, loaded_entry, "sensor", key))
        assert state is not None, key
        assert state.state == value, key
        assert state.attributes.get("unit_of_measurement") == unit, key
        assert state.attributes.get("device_class") == device_class, key


async def test_measurements_declare_the_expected_state_classes(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
) -> None:
    """Measurements are measurements; the energy counter is total increasing."""
    for key, _, _, _ in SENSOR_STATES:
        state = hass.states.get(_entity_id(hass, loaded_entry, "sensor", key))
        assert state is not None
        expected = "total_increasing" if key == "energy" else "measurement"
        assert state.attributes.get("state_class") == expected, key


async def test_zero_values_are_numbers_not_unknown(
    hass: HomeAssistant,
    mock_unit: MockModbusUnit,
    mock_entry: MockConfigEntry,
) -> None:
    """A stopped drive reports zero, not an absent value."""
    mock_unit.holding[0x7000] = [0, 0, 0, 0, 0, 0, 0]
    mock_unit.holding[0x7013] = [0]
    mock_unit.holding[0x701C] = [0]
    mock_unit.holding[0x3000] = [3]
    mock_unit.holding[0x8000] = [0]
    mock_unit.holding[0xF70E] = [0]
    mock_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()

    for key, value in (
        ("output_frequency", "0.0"),
        ("output_current", "0.0"),
        ("output_power", "0.0"),
        ("motor_speed", "0"),
        ("energy", "0"),
    ):
        state = hass.states.get(_entity_id(hass, mock_entry, "sensor", key))
        assert state is not None
        assert state.state == value, key
    assert (
        hass.states.get(_entity_id(hass, mock_entry, "binary_sensor", "running")).state == STATE_OFF
    )


async def test_unknown_measurement_is_unknown(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
) -> None:
    """A missing value is shown as unknown instead of an invented zero."""
    coordinator = loaded_entry.runtime_data
    coordinator.device.readings._values.pop("frequency", None)
    coordinator.async_update_listeners()
    await hass.async_block_till_done()

    state = hass.states.get(_entity_id(hass, loaded_entry, "sensor", "output_frequency"))
    assert state is not None
    assert state.state == STATE_UNKNOWN


async def test_running_and_fault_flags_are_separate(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
) -> None:
    """Forward with no fault means running and no problem."""
    running = hass.states.get(_entity_id(hass, loaded_entry, "binary_sensor", "running"))
    fault = hass.states.get(_entity_id(hass, loaded_entry, "binary_sensor", "fault"))
    code = hass.states.get(_entity_id(hass, loaded_entry, "sensor", "fault_code"))
    assert running is not None and running.state == STATE_ON
    assert fault is not None and fault.state == STATE_OFF
    assert code is not None and code.state == "no_fault"


async def test_unknown_fault_is_loud_and_named(
    hass: HomeAssistant,
    mock_unit: MockModbusUnit,
    mock_entry: MockConfigEntry,
) -> None:
    """Unknown fault text stays distinguishable from no fault and keeps the alarm on."""
    mock_unit.holding[0x8000] = [0x1234]
    mock_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()

    fault = hass.states.get(_entity_id(hass, mock_entry, "binary_sensor", "fault"))
    code = hass.states.get(_entity_id(hass, mock_entry, "sensor", "fault_code"))
    assert fault is not None and fault.state == STATE_ON
    assert code is not None and code.state == "unknown_code"


async def test_missing_fault_code_is_unknown_not_a_fault(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
) -> None:
    """Without any fault data the flag is unknown, not a problem."""
    coordinator = loaded_entry.runtime_data
    coordinator.device.fault._values.pop("fault_code", None)
    coordinator.async_update_listeners()
    await hass.async_block_till_done()

    fault = hass.states.get(_entity_id(hass, loaded_entry, "binary_sensor", "fault"))
    assert fault is not None and fault.state == STATE_UNKNOWN


async def test_unknown_status_keeps_the_operation_unknown(
    hass: HomeAssistant,
    mock_unit: MockModbusUnit,
    mock_entry: MockConfigEntry,
) -> None:
    """An undocumented state word is not guessed as stopped or running."""
    mock_unit.holding[0x3000] = [4]
    mock_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()

    running = hass.states.get(_entity_id(hass, mock_entry, "binary_sensor", "running"))
    operation = hass.states.get(_entity_id(hass, mock_entry, "select", "operation"))
    assert running is not None and running.state == STATE_UNKNOWN
    assert operation is not None and operation.state == STATE_UNKNOWN


async def test_device_card_carries_manufacturer_model_and_firmware(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
) -> None:
    """The device card has the facts the drive does not report itself."""
    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, loaded_entry.entry_id), loaded_entry.entry_id
    )
    assert device is not None
    assert device.manufacturer == "Systeme Electric"
    assert device.model == "STV050"
    assert device.sw_version == "V1.120-2"
    assert device.name == "SystemeVar Hertz STV050 (address 1)"


async def test_entity_ids_are_built_from_the_entry_and_key(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
) -> None:
    """Renaming the device cannot change the stable unique id."""
    registry = er.async_get(hass)
    found = registry.async_get(_entity_id(hass, loaded_entry, "sensor", "output_frequency"))
    assert found is not None
    assert found.unique_id == f"{loaded_entry.entry_id}_output_frequency"


@pytest.mark.parametrize(
    ("key", "domain"),
    [
        ("firmware_version", "sensor"),
        ("run_hours", "sensor"),
        ("powered_hours", "sensor"),
        ("load_type", "sensor"),
    ],
)
async def test_diagnostic_sensors_are_disabled_by_default(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    key: str,
    domain: str,
) -> None:
    """Diagnostics exist but wait until someone needs them."""
    found = er.async_get(hass).async_get(_entity_id(hass, loaded_entry, domain, key))
    assert found is not None
    assert found.disabled_by is not None


async def test_enabled_diagnostics_show_counters_version_and_load(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
) -> None:
    """Counter units and the composed firmware string reach the state machine."""
    for key in ("firmware_version", "run_hours", "powered_hours", "load_type"):
        _enable_entity(hass, loaded_entry, "sensor", key)
    await hass.config_entries.async_reload(loaded_entry.entry_id)
    await hass.async_block_till_done()

    version = hass.states.get(_entity_id(hass, loaded_entry, "sensor", "firmware_version"))
    run_hours = hass.states.get(_entity_id(hass, loaded_entry, "sensor", "run_hours"))
    powered = hass.states.get(_entity_id(hass, loaded_entry, "sensor", "powered_hours"))
    load = hass.states.get(_entity_id(hass, loaded_entry, "sensor", "load_type"))
    assert version is not None and version.state == "V1.120-2"
    assert run_hours is not None and run_hours.state == "120"
    assert run_hours.attributes["unit_of_measurement"] == "h"
    assert run_hours.attributes["device_class"] == "duration"
    assert run_hours.attributes["state_class"] == "total_increasing"
    assert powered is not None and powered.state == "150"
    assert load is not None and load.state == "P"


async def test_a_missing_firmware_build_leaves_the_version_unknown(
    hass: HomeAssistant,
    mock_unit: MockModbusUnit,
    mock_entry: MockConfigEntry,
) -> None:
    """Without the build half the firmware sensor stays unknown, not a fabricated version."""
    mock_unit.fail_read(0xF935, IllegalDataAddressError("no build"))
    mock_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()
    _enable_entity(hass, mock_entry, "sensor", "firmware_version")
    await hass.config_entries.async_reload(mock_entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get(_entity_id(hass, mock_entry, "sensor", "firmware_version"))
    assert state is not None and state.state == STATE_UNKNOWN


async def test_all_platforms_serialise_updates(
    loaded_entry: MockConfigEntry,
) -> None:
    """The coordinator is the only caller of the shared unit."""
    assert sensor_platform.PARALLEL_UPDATES == 0
    assert binary_sensor_platform.PARALLEL_UPDATES == 0
    assert number_platform.PARALLEL_UPDATES == 0
    assert select_platform.PARALLEL_UPDATES == 0
    assert button_platform.PARALLEL_UPDATES == 0


async def test_enabled_entity_states_are_stable(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    snapshot: Any,
) -> None:
    """The public states are stable enough to snapshot."""
    states = {
        state.entity_id: {
            "state": state.state,
            "friendly_name": state.attributes.get("friendly_name"),
            "device_class": state.attributes.get("device_class"),
            "unit": state.attributes.get("unit_of_measurement"),
        }
        for state in sorted(hass.states.async_all(), key=lambda item: item.entity_id)
        if state.entity_id.startswith(("sensor.", "binary_sensor."))
    }
    assert states == snapshot
