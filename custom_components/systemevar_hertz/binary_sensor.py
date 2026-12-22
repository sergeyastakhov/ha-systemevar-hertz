"""Running state and the fault flag."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.components.binary_sensor.const import BinarySensorDeviceClass
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from systemevar_hertz_modbus_library import OperationStatus

from . import SystemeVarHertzConfigEntry
from .coordinator import SystemeVarHertzCoordinator
from .entity import SystemeVarHertzEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SystemeVarHertzConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add the two state flags of this entry."""
    coordinator = entry.runtime_data
    async_add_entities(
        [
            SystemeVarHertzRunningSensor(coordinator),
            SystemeVarHertzFaultSensor(coordinator),
        ]
    )


class SystemeVarHertzRunningSensor(SystemeVarHertzEntity, BinarySensorEntity):
    """Whether the drive reports itself running in either direction."""

    _attr_device_class = BinarySensorDeviceClass.RUNNING
    _attr_translation_key = "running"

    def __init__(self, coordinator: SystemeVarHertzCoordinator) -> None:
        """Create the running flag."""
        super().__init__(coordinator, "running")

    @property
    def is_on(self) -> bool | None:
        """Follow the operation word, keeping an unknown state unknown."""
        status = self.coordinator.device.operation.status
        if status is None:
            return None
        return status in (OperationStatus.FORWARD, OperationStatus.REVERSE)


class SystemeVarHertzFaultSensor(SystemeVarHertzEntity, BinarySensorEntity):
    """Whether the drive reports a non-zero fault code."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_translation_key = "fault"

    def __init__(self, coordinator: SystemeVarHertzCoordinator) -> None:
        """Create the fault flag."""
        super().__init__(coordinator, "fault")

    @property
    def is_on(self) -> bool | None:
        """A non-zero raw fault code means a fault even when its name is unknown."""
        code = self.coordinator.device.fault.fault_code
        if code is None:
            return None
        return code != 0
