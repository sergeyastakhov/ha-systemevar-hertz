"""Poll one STV050 and decide when it counts as unavailable."""

from __future__ import annotations

import logging
import math
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Final

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from modbus_connection import ModbusError, ModbusExceptionError
from modbus_connection.model import UpdateReport
from systemevar_hertz_modbus_library import Command, OperationStatus, SystemeVarHertzDevice

from .const import DOMAIN, MAX_CONSECUTIVE_FAILURES, SCAN_INTERVAL, SETTINGS_EVERY

_LOGGER = logging.getLogger(__name__)

OPERATION_COMMANDS: Final = {
    "stop": Command.RAMP_STOP,
    "forward": Command.FORWARD,
    "reverse": Command.REVERSE,
}
OPERATION_OPTIONS: Final = tuple(OPERATION_COMMANDS)
_OPTION_BY_STATUS: Final = {
    OperationStatus.STOP: "stop",
    OperationStatus.FORWARD: "forward",
    OperationStatus.REVERSE: "reverse",
}


def _display_code(value: int | None) -> str:
    """Show an unread code without making it look like a known value."""
    return "unknown" if value is None else str(value)


class SystemeVarHertzCoordinator(DataUpdateCoordinator[SystemeVarHertzDevice]):
    """Read the drive and keep the writes behind one set of guards."""

    config_entry: ConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        device: SystemeVarHertzDevice,
    ) -> None:
        """Set up the coordinator for one drive."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=entry.title,
            update_interval=timedelta(seconds=SCAN_INTERVAL),
        )
        self.device = device
        self._failures = 0
        self._unavailable_logged = False
        self._polls = 0
        self.last_error: str | None = None
        self.last_report: UpdateReport | None = None

    async def _async_update_data(self) -> SystemeVarHertzDevice:
        """Read the fast block, then the slow block once a minute."""
        try:
            report = await self.device.async_update_readings()
        except ModbusError as err:
            return self._failed_poll(err)
        self.last_report = report
        if report.failed:
            for component, error in report.failed.items():
                _LOGGER.debug("%s: could not read %s: %s", self.name, component, error)
            return self._failed_poll(next(iter(report.failed.values())))

        if self._failures:
            self._failures = 0
            if self._unavailable_logged:
                _LOGGER.info("%s: drive is answering again", self.name)
                self._unavailable_logged = False

        self._polls += 1
        if (self._polls - 1) % SETTINGS_EVERY == 0:
            await self._async_update_slow()
        return self.device

    def _failed_poll(self, err: ModbusError) -> SystemeVarHertzDevice:
        """Count a failed fast poll and raise only after the threshold."""
        self.last_error = type(err).__name__
        self._failures += 1
        if self._failures < MAX_CONSECUTIVE_FAILURES and self.data is not None:
            _LOGGER.debug("%s: poll %s failed, retrying: %s", self.name, self._failures, err)
            return self.data
        self._log_unavailable()
        raise UpdateFailed(f"cannot read {self.name}") from err

    async def _async_update_slow(self) -> None:
        """Read settings and information without making a transient failure an outage."""
        for label, update in (
            ("settings", self.device.async_update_settings),
            ("information", self.device.async_update_info),
        ):
            try:
                report = await update()
            except ModbusError as err:
                self.last_error = type(err).__name__
                _LOGGER.debug("%s: could not read %s: %s", self.name, label, err)
                continue
            for component, error in report.failed.items():
                self.last_error = type(error).__name__
                _LOGGER.debug("%s: could not read %s: %s", self.name, component, error)

    def _log_unavailable(self) -> None:
        """Say the drive is gone once, not on every failed poll."""
        if not self._unavailable_logged:
            _LOGGER.warning(
                "%s: no answer after %s polls, marking unavailable",
                self.name,
                self._failures,
            )
            self._unavailable_logged = True

    @property
    def frequency_limit(self) -> float | None:
        """The effective upper limit for a frequency setpoint, if both are known."""
        max_frequency = self.device.settings.max_frequency
        upper_frequency = self.device.settings.upper_frequency
        if (
            max_frequency is None
            or upper_frequency is None
            or max_frequency <= 0
            or upper_frequency <= 0
        ):
            return None
        return min(max_frequency, upper_frequency)

    @property
    def operation_option(self) -> str | None:
        """The current operation as the select entity's option, if known."""
        status = self.device.operation.status
        if status is None:
            return None
        return _OPTION_BY_STATUS[status]

    async def async_set_frequency(self, value: float) -> None:
        """Guard and write one frequency setpoint in hertz."""
        limit = self.frequency_limit
        if limit is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="frequency_limits_unavailable",
            )
        if not math.isfinite(value) or value < 0 or value > limit:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="frequency_out_of_range",
                translation_placeholders={
                    "value": f"{value:g}",
                    "maximum": f"{limit:g}",
                },
            )
        self._require_frequency_source()
        try:
            await self._async_write(lambda: self.device.async_set_frequency(value))
        except ValueError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="frequency_out_of_range",
                translation_placeholders={
                    "value": f"{value:g}",
                    "maximum": f"{limit:g}",
                },
            ) from err

    def _require_frequency_source(self) -> None:
        """Refuse a frequency write when a known source is not the bus."""
        source = self.device.settings.frequency_source
        selector = self.device.settings.frequency_select
        if (source is not None and source != 9) or (selector is not None and selector != 0):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="frequency_source_not_bus",
                translation_placeholders={
                    "frequency_source": _display_code(source),
                    "frequency_select": _display_code(selector),
                },
            )

    async def async_select_operation(self, option: str) -> None:
        """Turn a select option into one guarded control-word command."""
        command = OPERATION_COMMANDS.get(option)
        if command is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_operation",
                translation_placeholders={"option": option},
            )
        current = self.operation_option
        if current == option:
            return
        if option != "stop":
            fault_code = self.device.fault.fault_code
            if fault_code is not None and fault_code != 0:
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key="fault_active",
                    translation_placeholders={"code": str(fault_code)},
                )
            source = self.device.settings.command_source
            if source is not None and source != 2:
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key="command_source_not_bus",
                    translation_placeholders={"value": str(source)},
                )
            if (option == "forward" and current == "reverse") or (
                option == "reverse" and current == "forward"
            ):
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key="stop_before_direction_change",
                )
        await self._async_write(lambda: self.device.async_command(command))

    async def async_reset_fault(self) -> None:
        """Send the documented fault-reset command."""
        await self._async_write(lambda: self.device.async_command(Command.RESET_FAULT))

    async def _async_write(self, write: Callable[[], Awaitable[None]]) -> None:
        """Translate a write failure, then refresh the cached state."""
        try:
            await write()
        except ModbusExceptionError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="device_rejected"
            ) from err
        except ModbusError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="no_answer"
            ) from err
        await self.async_refresh()
