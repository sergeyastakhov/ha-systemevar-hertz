"""The frequency setpoint of the drive."""

from __future__ import annotations

from homeassistant.components.number import (
    NumberDeviceClass,
    NumberEntity,
    NumberEntityDescription,
    NumberMode,
)
from homeassistant.const import UnitOfFrequency
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import SystemeVarHertzConfigEntry
from .const import FREQUENCY_MIN, FREQUENCY_STEP
from .coordinator import SystemeVarHertzCoordinator
from .entity import SystemeVarHertzEntity

PARALLEL_UPDATES = 0

FREQUENCY_SETPOINT = NumberEntityDescription(
    key="frequency_setpoint",
    translation_key="frequency_setpoint",
    device_class=NumberDeviceClass.FREQUENCY,
    native_unit_of_measurement=UnitOfFrequency.HERTZ,
    native_min_value=FREQUENCY_MIN,
    native_step=FREQUENCY_STEP,
    mode=NumberMode.BOX,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SystemeVarHertzConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add the frequency setpoint."""
    async_add_entities([SystemeVarHertzFrequencySetpoint(entry.runtime_data)])


class SystemeVarHertzFrequencySetpoint(SystemeVarHertzEntity, NumberEntity):
    """The bus setpoint in hertz, limited by both drive frequency limits."""

    entity_description = FREQUENCY_SETPOINT

    def __init__(self, coordinator: SystemeVarHertzCoordinator) -> None:
        """Bind the number to its coordinator."""
        super().__init__(coordinator, FREQUENCY_SETPOINT.key)

    @property
    def available(self) -> bool:
        """A setpoint needs both drive limits to know its range."""
        return super().available and self.coordinator.frequency_limit is not None

    @property
    def native_max_value(self) -> float:
        """Keep the entity's range in step with the last settings poll."""
        limit = self.coordinator.frequency_limit
        return 0.0 if limit is None else limit

    @property
    def native_value(self) -> float | None:
        """The signed bus setpoint converted by the library."""
        return self.coordinator.device.bus_setpoint_frequency

    async def async_set_native_value(self, value: float) -> None:
        """Ask the coordinator to validate and write the setpoint."""
        await self.coordinator.async_set_frequency(value)
