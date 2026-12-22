"""Ask for the Modbus link and the bus address of one drive."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

import probatio
from homeassistant.components.modbus import async_get_temporary_unit
from homeassistant.config_entries import (
    SOURCE_USER,
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
)
from homeassistant.const import CONF_DEVICE, CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    SerialPortSelector,
    TextSelector,
)
from modbus_connection import ModbusConnectionError, ModbusError, ModbusExceptionError
from probatio import Schema
from systemevar_hertz_modbus_library import SystemeVarHertzDevice

from .const import (
    BAUDRATE_OPTIONS,
    CONF_BAUDRATE,
    CONF_PARITY,
    CONF_STOPBITS,
    CONF_TYPE,
    CONF_UNIT_ID,
    DEFAULT_BAUDRATE,
    DEFAULT_PARITY,
    DEFAULT_PORT,
    DEFAULT_STOPBITS,
    DEFAULT_UNIT_ID,
    DOMAIN,
    PARITY_OPTIONS,
    STOPBIT_OPTIONS,
    TYPE_SERIAL,
    TYPE_TCP,
    UNIT_ID_MAX,
    UNIT_ID_MIN,
)
from .helpers import (
    create_link_label,
    create_modbus_params,
    create_title,
    create_unique_id,
    held_serial_links,
    present_serial_ports,
    same_device_under_another_path,
    serial_port_exists,
    yaml_hub_for,
    yaml_hubs_using,
)

_LOGGER = logging.getLogger(__name__)

RECONFIGURE_SERIAL = "reconfigure_serial"
RECONFIGURE_TCP = "reconfigure_tcp"
RECONFIGURE_STEP_BY_TYPE = {
    TYPE_SERIAL: RECONFIGURE_SERIAL,
    TYPE_TCP: RECONFIGURE_TCP,
}


def _number(minimum: int, maximum: int) -> probatio.All[int]:
    """A boxed number field with hard bounds, handed back as an int."""
    return probatio.All(
        NumberSelector(NumberSelectorConfig(mode=NumberSelectorMode.BOX, min=minimum, max=maximum)),
        probatio.Coerce(int),
    )


def _select(options: list[str]) -> SelectSelector:
    """A dropdown of the given options."""
    return SelectSelector(SelectSelectorConfig(options=options, mode=SelectSelectorMode.DROPDOWN))


def _tcp_schema() -> Schema:
    """The network-link form, exposed for the form audit."""
    return Schema(
        {
            probatio.Required(CONF_HOST): TextSelector(),
            probatio.Required(CONF_PORT, default=DEFAULT_PORT): _number(1, 65535),
            probatio.Required(CONF_UNIT_ID, default=DEFAULT_UNIT_ID): _number(
                UNIT_ID_MIN, UNIT_ID_MAX
            ),
        }
    )


def _serial_schema() -> Schema:
    """The serial-link form, exposed for the form audit."""
    return Schema(
        {
            probatio.Required(CONF_DEVICE): SerialPortSelector(),
            probatio.Required(CONF_BAUDRATE, default=str(DEFAULT_BAUDRATE)): probatio.All(
                probatio.Coerce(str),
                _select(list(BAUDRATE_OPTIONS)),
                probatio.Coerce(int),
            ),
            probatio.Required(CONF_PARITY, default=DEFAULT_PARITY): _select(list(PARITY_OPTIONS)),
            probatio.Required(CONF_STOPBITS, default=str(DEFAULT_STOPBITS)): probatio.All(
                probatio.Coerce(str),
                _select([str(stopbits) for stopbits in STOPBIT_OPTIONS]),
                probatio.Coerce(int),
            ),
            probatio.Required(CONF_UNIT_ID, default=DEFAULT_UNIT_ID): _number(
                UNIT_ID_MIN, UNIT_ID_MAX
            ),
        }
    )


SCHEMAS = {TYPE_TCP: _tcp_schema(), TYPE_SERIAL: _serial_schema()}


async def _async_validate(hass: HomeAssistant, data: Mapping[str, Any]) -> None:
    """Read the drive once, through a unit nobody holds yet."""
    async with async_get_temporary_unit(
        hass, create_modbus_params(data), int(data[CONF_UNIT_ID])
    ) as unit:
        report = await SystemeVarHertzDevice(unit).async_update_readings()
        if report.failed:
            raise next(iter(report.failed.values()))


class SystemeVarHertzConfigFlow(ConfigFlow, domain=DOMAIN):
    """Collect the link settings and one bus address per drive."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Offer the two ways to reach a Modbus device."""
        return self.async_show_menu(step_id="user", menu_options=[TYPE_SERIAL, TYPE_TCP])

    async def async_step_tcp(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Collect network settings."""
        return await self._async_step_connection(TYPE_TCP, user_input)

    async def async_step_serial(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Collect serial port settings."""
        return await self._async_step_connection(TYPE_SERIAL, user_input)

    async def _async_step_connection(
        self, connection_type: str, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        """Validate the link with a real read, then create the entry."""
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {}
        if user_input is not None:
            data = {CONF_TYPE: connection_type, **user_input}
            unique_id = create_unique_id(data)
            self._abort_stale_flows(unique_id)
            await self.async_set_unique_id(unique_id)
            self._abort_if_unique_id_configured()
            errors, placeholders = await self._async_check(data)
            if not errors:
                return self.async_create_entry(title=create_title(data), data=data)
        return self.async_show_form(
            step_id=connection_type,
            data_schema=self._form(connection_type, user_input),
            errors=errors,
            description_placeholders=placeholders or None,
        )

    def _form(self, connection_type: str, user_input: dict[str, Any] | None) -> Schema:
        """The form, prefilled with what the user just typed when a check failed."""
        schema = SCHEMAS[connection_type]
        if user_input is None:
            return schema
        return self.add_suggested_values_to_schema(schema, user_input)

    def _abort_stale_flows(self, unique_id: str) -> None:
        """Drop an unfinished user flow for the same device left in the manager.

        A flow survives a browser reload. When the retry submits the same link,
        ``async_set_unique_id`` would find that flow and abort the new one with
        ``already_in_progress``.
        """
        for progress in self.hass.config_entries.flow.async_progress_by_handler(
            self.handler, include_uninitialized=True
        ):
            if progress["flow_id"] == self.flow_id:
                continue
            if progress["context"].get("source") != SOURCE_USER:
                continue
            if progress["context"].get("unique_id") == unique_id:
                self.hass.config_entries.flow.async_abort(progress["flow_id"])

    async def _async_check(self, data: Mapping[str, Any]) -> tuple[dict[str, str], dict[str, str]]:
        """Report why the drive could not be reached, if it could not."""
        placeholders = {
            "link": create_link_label(data),
            "address": str(data[CONF_UNIT_ID]),
        }
        try:
            await _async_validate(self.hass, data)
        except ModbusConnectionError as err:
            _LOGGER.debug("cannot open the link %s: %s", create_unique_id(data), err)
            _LOGGER.debug(
                "serial links the modbus component holds: %s",
                ", ".join(held_serial_links(self.hass)) or "none",
            )
            _LOGGER.debug(
                "serial ports used by a YAML modbus setup: %s",
                ", ".join(f"{port} ({name})" for name, port in yaml_hubs_using(self.hass))
                or "none",
            )
            error, extra = self._link_error(data)
        except ModbusExceptionError as err:
            _LOGGER.debug("the drive at %s refused the read: %s", create_unique_id(data), err)
            register = "unknown" if err.block is None else f"0x{err.block.address:04X}"
            error, extra = "device_refused_check", {"register": register}
        except ModbusError as err:
            _LOGGER.debug("no answer from %s: %s", create_unique_id(data), err)
            error, extra = "cannot_connect", {}
        except HomeAssistantError as err:
            _LOGGER.debug("the link %s is taken: %s", create_unique_id(data), err)
            error, extra = "connection_conflict", {}
        else:
            return {}, placeholders
        return {"base": error}, {**placeholders, **extra}

    def _link_error(self, data: Mapping[str, Any]) -> tuple[str, dict[str, str]]:
        """Name what occupies the port when the link could not be opened."""
        hub = yaml_hub_for(self.hass, data)
        if hub is not None:
            return "port_used_by_yaml_hub", {"hub": hub}
        held = same_device_under_another_path(self.hass, data)
        if held is not None:
            _LOGGER.debug("the same device is already open as %s", held)
            return "port_held_elsewhere", {"held": held}
        if not serial_port_exists(data):
            _LOGGER.debug("serial ports present: %s", ", ".join(present_serial_ports()) or "none")
            return "port_missing", {}
        return "cannot_open_link", {}

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask which kind of link an existing entry should use."""
        return self.async_show_menu(
            step_id="reconfigure",
            menu_options=[RECONFIGURE_SERIAL, RECONFIGURE_TCP],
        )

    async def async_step_reconfigure_serial(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Collect the serial link of an existing entry."""
        return await self._async_step_reconfigure(TYPE_SERIAL, user_input)

    async def async_step_reconfigure_tcp(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Collect the network link of an existing entry."""
        return await self._async_step_reconfigure(TYPE_TCP, user_input)

    async def _async_step_reconfigure(
        self, connection_type: str, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        """Change the link settings, or the bus address, of an existing entry."""
        entry: ConfigEntry = self._get_reconfigure_entry()
        step_id = RECONFIGURE_STEP_BY_TYPE[connection_type]
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {}
        if user_input is not None:
            data = {CONF_TYPE: connection_type, **user_input}
            unique_id = create_unique_id(data)
            if self._another_entry_owns(unique_id, entry):
                errors = {"base": "already_configured"}
                placeholders = {
                    "link": create_link_label(data),
                    "address": str(data[CONF_UNIT_ID]),
                }
            else:
                errors, placeholders = await self._async_check(data)
                if not errors:
                    await self.async_set_unique_id(unique_id)
                    return self.async_update_reload_and_abort(
                        entry,
                        unique_id=unique_id,
                        data=data,
                        title=create_title(data),
                    )
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(
                SCHEMAS[connection_type],
                user_input if user_input is not None else entry.data,
            ),
            errors=errors,
            description_placeholders=placeholders or None,
        )

    def _another_entry_owns(self, unique_id: str, entry: ConfigEntry) -> bool:
        """Whether a different entry already claims this drive's identity.

        The helper for uniqueness aborts on the entry being reconfigured as well,
        which would refuse a form submitted without changes.
        """
        return any(
            other.unique_id == unique_id and other.entry_id != entry.entry_id
            for other in self._async_current_entries()
        )
