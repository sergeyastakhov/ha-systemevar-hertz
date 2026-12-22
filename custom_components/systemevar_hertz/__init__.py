"""Integrate SystemeVar Hertz STV050 variable frequency drives over Modbus."""

from __future__ import annotations

from homeassistant.components.modbus import async_get_unit
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from systemevar_hertz_modbus_library import SystemeVarHertzDevice

from .const import CONF_UNIT_ID
from .coordinator import SystemeVarHertzCoordinator
from .helpers import create_modbus_params

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
]

type SystemeVarHertzConfigEntry = ConfigEntry[SystemeVarHertzCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: SystemeVarHertzConfigEntry) -> bool:
    """Set up one drive from a config entry.

    The connection belongs to the ``modbus`` integration: this integration asks
    for this unit and never opens a link of its own.
    """
    unit = async_get_unit(
        hass,
        entry,
        create_modbus_params(entry.data),
        int(entry.data[CONF_UNIT_ID]),
    )
    device = SystemeVarHertzDevice(unit)
    coordinator = SystemeVarHertzCoordinator(hass, entry, device)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: SystemeVarHertzConfigEntry) -> bool:
    """Unload the platforms. The shared connection is not ours to close."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
