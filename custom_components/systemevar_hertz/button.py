"""The opt-in fault-reset button."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import SystemeVarHertzConfigEntry
from .coordinator import SystemeVarHertzCoordinator
from .entity import SystemeVarHertzEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SystemeVarHertzConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add the fault-reset button."""
    async_add_entities([SystemeVarHertzFaultReset(entry.runtime_data)])


class SystemeVarHertzFaultReset(SystemeVarHertzEntity, ButtonEntity):
    """A manual fault reset, disabled by default because it can restart the drive."""

    _attr_translation_key = "reset_fault"
    _attr_entity_registry_enabled_default = False

    def __init__(self, coordinator: SystemeVarHertzCoordinator) -> None:
        """Bind the button to its coordinator."""
        super().__init__(coordinator, "reset_fault")

    async def async_press(self) -> None:
        """Send the reset command for this explicit press only."""
        await self.coordinator.async_reset_fault()
