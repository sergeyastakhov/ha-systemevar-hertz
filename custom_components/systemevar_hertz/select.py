"""The run, stop and reverse selector of the drive."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity, SelectEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import SystemeVarHertzConfigEntry
from .coordinator import OPERATION_OPTIONS, SystemeVarHertzCoordinator
from .entity import SystemeVarHertzEntity

PARALLEL_UPDATES = 0

OPERATION = SelectEntityDescription(
    key="operation",
    translation_key="operation",
    options=list(OPERATION_OPTIONS),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SystemeVarHertzConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add the operation selector."""
    async_add_entities([SystemeVarHertzOperation(entry.runtime_data)])


class SystemeVarHertzOperation(SystemeVarHertzEntity, SelectEntity):
    """The operation choice, following the drive's status word."""

    entity_description = OPERATION

    def __init__(self, coordinator: SystemeVarHertzCoordinator) -> None:
        """Bind the selector to its coordinator."""
        super().__init__(coordinator, OPERATION.key)

    @property
    def current_option(self) -> str | None:
        """The operation represented by the last status word."""
        return self.coordinator.operation_option

    async def async_select_option(self, option: str) -> None:
        """Ask the coordinator to guard and write the operation."""
        await self.coordinator.async_select_operation(option)
