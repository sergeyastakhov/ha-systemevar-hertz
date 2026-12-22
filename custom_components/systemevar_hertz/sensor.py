"""Measurements, fault text and diagnostic sensors."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    REVOLUTIONS_PER_MINUTE,
    EntityCategory,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfFrequency,
    UnitOfPower,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.typing import StateType
from systemevar_hertz_modbus_library import FaultCode, SystemeVarHertzDevice

from . import SystemeVarHertzConfigEntry
from .coordinator import SystemeVarHertzCoordinator
from .entity import SystemeVarHertzEntity

PARALLEL_UPDATES = 0

FAULT_STATE_BY_CODE: dict[FaultCode, str] = {code: code.name.lower() for code in FaultCode}
FAULT_OPTIONS = [*FAULT_STATE_BY_CODE.values(), "unknown_code"]


def _fault_state(device: SystemeVarHertzDevice) -> str | None:
    """Name the fault, keeping an undocumented code distinguishable from no fault."""
    raw = device.fault.fault_code
    if raw is None:
        return None
    code = device.fault.code
    if code is None:
        return "unknown_code"
    return FAULT_STATE_BY_CODE[code]


def _load_type(device: SystemeVarHertzDevice) -> str | None:
    """Turn the load-type code into G or P."""
    value = device.settings.load_type
    if value == 1:
        return "G"
    if value == 2:
        return "P"
    return None


@dataclass(frozen=True, kw_only=True)
class SystemeVarHertzSensorDescription(SensorEntityDescription):
    """A sensor of the drive, reading one attribute of the library's model."""

    value_fn: Callable[[SystemeVarHertzDevice], StateType]


SENSORS: tuple[SystemeVarHertzSensorDescription, ...] = (
    SystemeVarHertzSensorDescription(
        key="output_frequency",
        translation_key="output_frequency",
        device_class=SensorDeviceClass.FREQUENCY,
        native_unit_of_measurement=UnitOfFrequency.HERTZ,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda device: device.readings.frequency,
    ),
    SystemeVarHertzSensorDescription(
        key="target_frequency",
        translation_key="target_frequency",
        device_class=SensorDeviceClass.FREQUENCY,
        native_unit_of_measurement=UnitOfFrequency.HERTZ,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda device: device.readings.target_frequency,
    ),
    SystemeVarHertzSensorDescription(
        key="dc_voltage",
        translation_key="dc_voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda device: device.readings.dc_voltage,
    ),
    SystemeVarHertzSensorDescription(
        key="output_voltage",
        translation_key="output_voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda device: device.readings.output_voltage,
    ),
    SystemeVarHertzSensorDescription(
        key="output_current",
        translation_key="output_current",
        device_class=SensorDeviceClass.CURRENT,
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda device: device.readings.output_current,
    ),
    SystemeVarHertzSensorDescription(
        key="output_power",
        translation_key="output_power",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.KILO_WATT,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda device: device.readings.output_power,
    ),
    SystemeVarHertzSensorDescription(
        key="torque",
        translation_key="torque",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda device: device.readings.torque,
    ),
    SystemeVarHertzSensorDescription(
        key="motor_speed",
        translation_key="motor_speed",
        native_unit_of_measurement=REVOLUTIONS_PER_MINUTE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda device: device.readings.motor_speed,
    ),
    SystemeVarHertzSensorDescription(
        key="energy",
        translation_key="energy",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda device: device.counters.energy,
    ),
    SystemeVarHertzSensorDescription(
        key="fault_code",
        translation_key="fault_code",
        device_class=SensorDeviceClass.ENUM,
        options=FAULT_OPTIONS,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_fault_state,
    ),
    SystemeVarHertzSensorDescription(
        key="firmware_version",
        translation_key="firmware_version",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda device: device.firmware_version,
    ),
    SystemeVarHertzSensorDescription(
        key="run_hours",
        translation_key="run_hours",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.HOURS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda device: device.counters.run_hours,
    ),
    SystemeVarHertzSensorDescription(
        key="powered_hours",
        translation_key="powered_hours",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.HOURS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda device: device.counters.powered_hours,
    ),
    SystemeVarHertzSensorDescription(
        key="load_type",
        translation_key="load_type",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=_load_type,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SystemeVarHertzConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add the sensors of this entry."""
    coordinator = entry.runtime_data
    async_add_entities(SystemeVarHertzSensor(coordinator, description) for description in SENSORS)


class SystemeVarHertzSensor(SystemeVarHertzEntity, SensorEntity):
    """One measurement or diagnostic value of the drive."""

    entity_description: SystemeVarHertzSensorDescription

    def __init__(
        self,
        coordinator: SystemeVarHertzCoordinator,
        description: SystemeVarHertzSensorDescription,
    ) -> None:
        """Create the sensor from its description."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> StateType:
        """Read the value out of the library's device model."""
        return self.entity_description.value_fn(self.coordinator.device)
