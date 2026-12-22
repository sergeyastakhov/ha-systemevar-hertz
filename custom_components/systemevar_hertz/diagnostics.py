"""Diagnostics for a bug report: device state and raw registers, with the port hidden."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_DEVICE
from homeassistant.loader import async_get_integration
from modbus_connection import ModbusError
from modbus_connection.model import UpdateReport
from systemevar_hertz_modbus_library import __version__ as library_version

from .const import DOMAIN, MANUFACTURER, MODEL

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from . import SystemeVarHertzConfigEntry

TO_REDACT = {CONF_DEVICE}


def _report_summary(report: UpdateReport | None) -> dict[str, Any] | None:
    """Turn an update report into JSON-safe component names and error types."""
    if report is None:
        return None
    return {
        "updated": sorted(report.updated),
        "failed": {name: type(error).__name__ for name, error in report.failed.items()},
    }


def _device_data(entry: SystemeVarHertzConfigEntry) -> dict[str, Any]:
    """Read the cached library object without touching the bus."""
    coordinator = entry.runtime_data
    device = coordinator.device
    readings = device.readings
    settings = device.settings
    counters = device.counters
    status = device.operation.status
    fault = device.fault.code
    return {
        "entry": async_redact_data(dict(entry.data), TO_REDACT),
        "entry_title": entry.title,
        "manufacturer": MANUFACTURER,
        "model": MODEL,
        "measurements": {
            "frequency": readings.frequency,
            "target_frequency": readings.target_frequency,
            "dc_voltage": readings.dc_voltage,
            "output_voltage": readings.output_voltage,
            "output_current": readings.output_current,
            "output_power": readings.output_power,
            "torque": readings.torque,
            "motor_speed": readings.motor_speed,
            "bus_setpoint": readings.bus_setpoint,
            "bus_setpoint_frequency": device.bus_setpoint_frequency,
        },
        "operation": {
            "status_word": device.operation.status_word,
            "status": None if status is None else status.name,
        },
        "fault": {
            "fault_code": device.fault.fault_code,
            "code": None if fault is None else fault.name,
        },
        "settings": {
            "load_type": settings.load_type,
            "command_source": settings.command_source,
            "frequency_source": settings.frequency_source,
            "frequency_select": settings.frequency_select,
            "max_frequency": settings.max_frequency,
            "upper_frequency": settings.upper_frequency,
            "current_resolution": device.current_resolution.code,
        },
        "counters": {
            "run_hours": counters.run_hours,
            "powered_hours": counters.powered_hours,
            "energy": counters.energy,
            "software_version_raw": counters.software_version_raw,
            "build": device.firmware_build.build,
        },
        "firmware_version": device.firmware_version,
        "firmware_version_error": (
            coordinator.last_error if device.firmware_version is None else None
        ),
        "last_error": coordinator.last_error,
        "last_fast_report": _report_summary(coordinator.last_report),
    }


async def _async_collect(hass: HomeAssistant, entry: SystemeVarHertzConfigEntry) -> dict[str, Any]:
    """Shape one entry's diagnostics, degrading when the drive is silent."""
    device = entry.runtime_data.device
    integration = await async_get_integration(hass, DOMAIN)
    data = _device_data(entry)
    data["versions"] = {
        "integration": integration.version,
        "library": library_version,
    }
    try:
        data["raw_registers"] = await device.async_read_raw()
    except ModbusError as err:
        data["raw_registers_error"] = type(err).__name__
    return data


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: SystemeVarHertzConfigEntry
) -> dict[str, Any]:
    """Diagnostics for the whole entry."""
    return await _async_collect(hass, entry)


async def async_get_device_diagnostics(
    hass: HomeAssistant, entry: SystemeVarHertzConfigEntry, device: object
) -> dict[str, Any]:
    """Diagnostics for the one device the entry owns."""
    return await _async_collect(hass, entry)
