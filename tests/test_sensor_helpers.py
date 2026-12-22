"""The load type and fault-name mappings have explicit unknown outcomes."""

from __future__ import annotations

from modbus_connection.mock import MockModbusConnection, MockModbusUnit
from systemevar_hertz_modbus_library import SystemeVarHertzDevice

from custom_components.systemevar_hertz.sensor import _fault_state, _load_type


def _device() -> SystemeVarHertzDevice:
    """A freshly created device with no reading yet."""
    unit: MockModbusUnit = MockModbusConnection().for_unit(1)
    return SystemeVarHertzDevice(unit)


def test_unread_fault_and_load_type_are_unknown() -> None:
    """Nothing is guessed before the corresponding block has been read."""
    device = _device()
    assert _fault_state(device) is None
    assert _load_type(device) is None


def test_load_type_maps_g_p_and_unknown() -> None:
    """Both documented load types have a label; any other raw code is unknown."""
    device = _device()
    device.settings._values["load_type"] = 1
    assert _load_type(device) == "G"
    device.settings._values["load_type"] = 2
    assert _load_type(device) == "P"
    device.settings._values["load_type"] = 9
    assert _load_type(device) is None
