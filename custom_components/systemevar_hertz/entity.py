"""Common base for the drive's entities."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER, MODEL
from .coordinator import SystemeVarHertzCoordinator


class SystemeVarHertzEntity(CoordinatorEntity[SystemeVarHertzCoordinator]):
    """An entity of one drive, named after the device.

    The unique id is built from the config entry and the entity key, so renaming
    the device or changing its address in the link keeps history intact.
    """

    _attr_has_entity_name = True

    def __init__(self, coordinator: SystemeVarHertzCoordinator, key: str) -> None:
        """Attach the entity to the entry's device."""
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            manufacturer=MANUFACTURER,
            model=MODEL,
            name=entry.title,
            sw_version=coordinator.device.firmware_version,
        )
