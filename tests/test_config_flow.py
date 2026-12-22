"""The config flow: transport choice, validation, uniqueness and reconfiguration."""

from __future__ import annotations

from collections.abc import AsyncIterator, Generator, Mapping
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

import probatio
import pytest
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from modbus_connection import (
    IllegalDataAddressError,
    ModbusConnectionError,
    ModbusExceptionError,
    ModbusTimeoutError,
    ReadBlock,
)
from modbus_connection.mock import MockModbusUnit
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.systemevar_hertz.config_flow import (
    RECONFIGURE_SERIAL,
    RECONFIGURE_TCP,
    _async_validate,
    _serial_schema,
    _tcp_schema,
)
from custom_components.systemevar_hertz.const import (
    CONF_BAUDRATE,
    CONF_PARITY,
    CONF_STOPBITS,
    CONF_TYPE,
    CONF_UNIT_ID,
    DOMAIN,
    TYPE_SERIAL,
    TYPE_TCP,
)
from custom_components.systemevar_hertz.helpers import YAML_HUBS_STORE

VALIDATE = "custom_components.systemevar_hertz.config_flow._async_validate"


@pytest.fixture
def validating() -> Generator[AsyncMock]:
    """Pretend the drive answered, without touching a bus."""
    with patch(VALIDATE, new_callable=AsyncMock) as validate:
        yield validate


async def _open_step(hass: HomeAssistant, step: str) -> dict[str, Any]:
    """Open the user menu and choose one of its link types."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    return await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": step})


async def test_menu_offers_both_link_types(hass: HomeAssistant) -> None:
    """The first step asks how the drive is reached."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )

    assert result["type"] is FlowResultType.MENU
    assert result["step_id"] == "user"
    assert result["menu_options"] == ["serial", "tcp"]


async def test_serial_entry_uses_factory_defaults(
    hass: HomeAssistant, validating: AsyncMock
) -> None:
    """An untouched form submits 9600 8N1 with address 1."""
    result = await _open_step(hass, TYPE_SERIAL)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {"device": "/dev/ttyUSB0", CONF_UNIT_ID: 3},
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "SystemeVar Hertz STV050 (address 3)"
    assert result["data"] == {
        CONF_TYPE: TYPE_SERIAL,
        "device": "/dev/ttyUSB0",
        CONF_BAUDRATE: 9600,
        CONF_PARITY: "N",
        CONF_STOPBITS: 1,
        CONF_UNIT_ID: 3,
    }
    assert result["result"].unique_id == "serial:/dev/ttyUSB0:9600:N:1#3"
    validating.assert_awaited_once()


async def test_tcp_entry_is_created(
    hass: HomeAssistant,
    validating: AsyncMock,
    entry_data: dict[str, Any],
    tcp_form: dict[str, Any],
) -> None:
    """A reachable drive produces an entry with its link settings."""
    result = await _open_step(hass, TYPE_TCP)
    assert result["step_id"] == TYPE_TCP

    result = await hass.config_entries.flow.async_configure(result["flow_id"], tcp_form)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "SystemeVar Hertz STV050 (address 1)"
    assert result["data"] == entry_data
    assert result["result"].unique_id == "tcp:192.168.1.50:502#1"


@pytest.mark.parametrize(
    ("baudrate", "stopbits"),
    [
        pytest.param("9600", "1", id="strings-from-the-frontend"),
        pytest.param(9600, 1, id="numbers-from-a-script"),
    ],
)
async def test_numeric_selectors_accept_either_form(
    hass: HomeAssistant,
    validating: AsyncMock,
    baudrate: str | int,
    stopbits: str | int,
) -> None:
    """The selectors normalize the browser's strings into entry integers."""
    result = await _open_step(hass, TYPE_SERIAL)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            "device": "/dev/ttyUSB0",
            CONF_BAUDRATE: baudrate,
            CONF_STOPBITS: stopbits,
            CONF_UNIT_ID: 1,
        },
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_BAUDRATE] == 9600
    assert result["data"][CONF_STOPBITS] == 1


@pytest.mark.parametrize(
    ("schema_factory", "form", "field", "bad_value"),
    [
        pytest.param(_tcp_schema, {}, CONF_UNIT_ID, 0, id="tcp-address-zero"),
        pytest.param(_tcp_schema, {}, CONF_UNIT_ID, 248, id="tcp-address-248"),
        pytest.param(
            _serial_schema,
            {"device": "/dev/ttyUSB0"},
            CONF_UNIT_ID,
            0,
            id="serial-address-zero",
        ),
        pytest.param(
            _serial_schema,
            {"device": "/dev/ttyUSB0"},
            CONF_UNIT_ID,
            248,
            id="serial-address-248",
        ),
    ],
)
def test_address_outside_range_is_rejected(
    schema_factory: Any,
    form: dict[str, Any],
    field: str,
    bad_value: int,
) -> None:
    """The schema rejects an address outside the supported range."""
    with pytest.raises(probatio.Invalid):
        schema_factory()({**form, field: bad_value})


async def test_unreachable_drive_shows_an_error(
    hass: HomeAssistant, tcp_form: dict[str, Any]
) -> None:
    """A silent drive keeps the form open and creates nothing."""
    with patch(VALIDATE, new_callable=AsyncMock, side_effect=ModbusTimeoutError()):
        result = await _open_step(hass, TYPE_TCP)
        result = await hass.config_entries.flow.async_configure(result["flow_id"], tcp_form)

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}
    assert result["description_placeholders"]["link"] == "192.168.1.50:502"
    assert result["description_placeholders"]["address"] == "1"
    assert not hass.config_entries.async_entries(DOMAIN)


async def test_link_conflict_shows_its_own_error(
    hass: HomeAssistant, tcp_form: dict[str, Any]
) -> None:
    """The modbus integration refuses a second set of link settings; we say so."""
    with patch(
        VALIDATE,
        new_callable=AsyncMock,
        side_effect=HomeAssistantError("different settings"),
    ):
        result = await _open_step(hass, TYPE_TCP)
        result = await hass.config_entries.flow.async_configure(result["flow_id"], tcp_form)

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "connection_conflict"}


@pytest.mark.parametrize(
    ("error", "register"),
    [
        pytest.param(
            ModbusExceptionError(2, block=ReadBlock("holding", 0x3000, 1)),
            "0x3000",
            id="block-address",
        ),
        pytest.param(ModbusExceptionError(2), "unknown", id="no-block"),
    ],
)
async def test_device_refusal_names_the_register(
    hass: HomeAssistant,
    tcp_form: dict[str, Any],
    error: ModbusExceptionError,
    register: str,
) -> None:
    """A reply that refuses the read is not reported as an unreachable link."""
    with patch(VALIDATE, new_callable=AsyncMock, side_effect=error):
        result = await _open_step(hass, TYPE_TCP)
        result = await hass.config_entries.flow.async_configure(result["flow_id"], tcp_form)

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "device_refused_check"}
    assert result["description_placeholders"]["register"] == register


async def test_failed_check_keeps_what_the_user_typed(
    hass: HomeAssistant, tcp_form: dict[str, Any]
) -> None:
    """After a failure the form comes back with the settings, not the defaults."""
    submitted = {**tcp_form, CONF_UNIT_ID: 9}
    with patch(VALIDATE, new_callable=AsyncMock, side_effect=ModbusTimeoutError()):
        result = await _open_step(hass, TYPE_TCP)
        result = await hass.config_entries.flow.async_configure(result["flow_id"], submitted)

    assert result["type"] is FlowResultType.FORM
    suggested = {
        marker.schema: marker.description["suggested_value"]
        for marker in result["data_schema"].schema
        if getattr(marker, "description", None)
    }
    assert suggested[CONF_UNIT_ID] == 9
    assert suggested["host"] == submitted["host"]


async def test_a_tcp_link_that_cannot_be_opened_says_so(
    hass: HomeAssistant, tcp_form: dict[str, Any]
) -> None:
    """A connection failure that is not about a serial path gets its own message."""
    with patch(
        VALIDATE,
        new_callable=AsyncMock,
        side_effect=ModbusConnectionError("connection refused"),
    ):
        result = await _open_step(hass, TYPE_TCP)
        result = await hass.config_entries.flow.async_configure(result["flow_id"], tcp_form)

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_open_link"}


async def test_a_missing_serial_device_says_it_is_missing(
    hass: HomeAssistant, validating: AsyncMock
) -> None:
    """A path that does not exist is not the same as a port that will not open."""
    missing = "/dev/ttyAMA99"
    with patch(
        VALIDATE,
        new_callable=AsyncMock,
        side_effect=ModbusConnectionError(f"could not open serial port {missing}"),
    ):
        result = await _open_step(hass, TYPE_SERIAL)
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {"device": missing, CONF_UNIT_ID: 1},
        )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "port_missing"}
    assert result["description_placeholders"]["link"] == missing


async def test_a_missing_serial_device_that_exists_cannot_open(
    hass: HomeAssistant, validating: AsyncMock, tmp_path: Any
) -> None:
    """An existing but busy port is a different failure from a missing path."""
    device = tmp_path / "port"
    device.touch()
    with patch(
        VALIDATE,
        new_callable=AsyncMock,
        side_effect=ModbusConnectionError("could not open serial port"),
    ):
        result = await _open_step(hass, TYPE_SERIAL)
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {"device": str(device), CONF_UNIT_ID: 1},
        )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_open_link"}


async def test_a_port_open_under_another_name_is_reported(
    hass: HomeAssistant, validating: AsyncMock
) -> None:
    """The same device under two spellings looks free until the open fails."""
    device = "/dev/ttyUSB0"
    with (
        patch(
            VALIDATE,
            new_callable=AsyncMock,
            side_effect=ModbusConnectionError("could not open serial port"),
        ),
        patch(
            "custom_components.systemevar_hertz.config_flow.same_device_under_another_path",
            return_value="/dev/serial/by-id/usb-ftdi-1",
        ),
    ):
        result = await _open_step(hass, TYPE_SERIAL)
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {"device": device, CONF_UNIT_ID: 1},
        )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "port_held_elsewhere"}
    assert result["description_placeholders"]["held"] == "/dev/serial/by-id/usb-ftdi-1"


async def test_a_port_held_by_a_yaml_setup_is_named(
    hass: HomeAssistant, validating: AsyncMock
) -> None:
    """A `modbus:` entry in configuration.yaml keeps its port to itself."""
    hass.data[YAML_HUBS_STORE] = {"default": SimpleNamespace(endpoint=("serial", "/dev/ttyAMA0"))}
    with patch(
        VALIDATE,
        new_callable=AsyncMock,
        side_effect=ModbusConnectionError("could not open serial port /dev/ttyAMA0"),
    ):
        result = await _open_step(hass, TYPE_SERIAL)
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {"device": "/dev/ttyAMA0", CONF_UNIT_ID: 1},
        )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "port_used_by_yaml_hub"}
    assert result["description_placeholders"]["hub"] == "default"
    assert result["description_placeholders"]["link"] == "/dev/ttyAMA0"


async def test_adding_the_same_drive_twice_aborts(
    hass: HomeAssistant,
    validating: AsyncMock,
    mock_entry: MockConfigEntry,
    tcp_form: dict[str, Any],
) -> None:
    """One drive on one link is one entry."""
    mock_entry.add_to_hass(hass)

    result = await _open_step(hass, TYPE_TCP)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], tcp_form)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_a_stale_user_flow_is_aborted_by_a_retry(
    hass: HomeAssistant, tcp_form: dict[str, Any]
) -> None:
    """A failed attempt survives a reload, but a new attempt for the same drive wins."""
    with patch(
        VALIDATE,
        new_callable=AsyncMock,
        side_effect=[ModbusTimeoutError(), None],
    ):
        first = await _open_step(hass, TYPE_TCP)
        first = await hass.config_entries.flow.async_configure(first["flow_id"], tcp_form)
        assert first["type"] is FlowResultType.FORM
        first_flow_id = first["flow_id"]
        assert first_flow_id in [
            progress["flow_id"]
            for progress in hass.config_entries.flow.async_progress_by_handler(DOMAIN)
        ]

        second = await _open_step(hass, TYPE_TCP)
        second = await hass.config_entries.flow.async_configure(second["flow_id"], tcp_form)

    assert second["type"] is FlowResultType.CREATE_ENTRY
    assert first_flow_id not in [
        progress["flow_id"]
        for progress in hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    ]


async def test_a_flow_for_another_drive_survives(
    hass: HomeAssistant, tcp_form: dict[str, Any]
) -> None:
    """Another device's unfinished flow is not touched by a successful retry."""
    with patch(
        VALIDATE,
        new_callable=AsyncMock,
        side_effect=[ModbusTimeoutError(), None],
    ):
        first = await _open_step(hass, TYPE_TCP)
        first = await hass.config_entries.flow.async_configure(
            first["flow_id"], {**tcp_form, CONF_UNIT_ID: 2}
        )
        first_flow_id = first["flow_id"]
        second = await _open_step(hass, TYPE_TCP)
        second = await hass.config_entries.flow.async_configure(second["flow_id"], tcp_form)

    assert second["type"] is FlowResultType.CREATE_ENTRY
    assert first_flow_id in [
        progress["flow_id"]
        for progress in hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    ]


async def test_reconfigure_is_not_aborted_by_a_user_retry(
    hass: HomeAssistant,
    validating: AsyncMock,
    mock_entry: MockConfigEntry,
    tcp_form: dict[str, Any],
) -> None:
    """Only unfinished user flows for the same device are stale."""
    mock_entry.add_to_hass(hass)
    reconfigure = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={
            "source": config_entries.SOURCE_RECONFIGURE,
            "entry_id": mock_entry.entry_id,
        },
    )
    reconfigure = await hass.config_entries.flow.async_configure(
        reconfigure["flow_id"], {"next_step_id": RECONFIGURE_TCP}
    )

    result = await _open_step(hass, TYPE_TCP)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], tcp_form)

    assert result["type"] is FlowResultType.ABORT
    assert reconfigure["flow_id"] in [
        progress["flow_id"]
        for progress in hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    ]


async def test_validation_reads_through_a_temporary_unit(
    hass: HomeAssistant, tcp_form: dict[str, Any], mock_unit: MockModbusUnit
) -> None:
    """The setup check runs on a unit nobody holds, not on a stored entry."""
    seen: dict[str, Any] = {}

    @asynccontextmanager
    async def temporary_unit(
        hass: HomeAssistant, params: Mapping[str, Any], unit_id: int
    ) -> AsyncIterator[MockModbusUnit]:
        seen["unit_id"] = unit_id
        seen["params"] = params
        yield mock_unit

    with patch(
        "custom_components.systemevar_hertz.config_flow.async_get_temporary_unit", temporary_unit
    ):
        await _async_validate(hass, {CONF_TYPE: TYPE_TCP, **tcp_form})

    assert seen["unit_id"] == 1
    assert seen["params"].host == tcp_form["host"]


async def test_validation_raises_a_failed_component(
    hass: HomeAssistant,
    tcp_form: dict[str, Any],
    mock_unit: MockModbusUnit,
) -> None:
    """A refusal inside the fast poll fails the setup check instead of passing silently."""
    mock_unit.fail_read(0x3000, IllegalDataAddressError("no status"))

    @asynccontextmanager
    async def temporary_unit(
        hass: HomeAssistant, params: Mapping[str, Any], unit_id: int
    ) -> AsyncIterator[MockModbusUnit]:
        yield mock_unit

    with (
        patch(
            "custom_components.systemevar_hertz.config_flow.async_get_temporary_unit",
            temporary_unit,
        ),
        pytest.raises(ModbusExceptionError),
    ):
        await _async_validate(hass, {CONF_TYPE: TYPE_TCP, **tcp_form})


async def test_reconfigure_menu_offers_both_link_types(
    hass: HomeAssistant, mock_entry: MockConfigEntry
) -> None:
    """A reconfigure flow can switch the kind of link."""
    mock_entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={
            "source": config_entries.SOURCE_RECONFIGURE,
            "entry_id": mock_entry.entry_id,
        },
    )

    assert result["type"] is FlowResultType.MENU
    assert result["step_id"] == "reconfigure"
    assert result["menu_options"] == [RECONFIGURE_SERIAL, RECONFIGURE_TCP]


async def test_reconfigure_changes_the_bus_address(
    hass: HomeAssistant,
    validating: AsyncMock,
    mock_entry: MockConfigEntry,
    tcp_form: dict[str, Any],
) -> None:
    """Changing the address keeps the entry and its entities."""
    mock_entry.add_to_hass(hass)
    old_entry_id = mock_entry.entry_id
    assert await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()
    registry = er.async_get(hass)
    old_entity_id = registry.async_get_entity_id(
        "sensor", DOMAIN, f"{mock_entry.entry_id}_output_frequency"
    )
    assert old_entity_id is not None
    old_unique_id = registry.async_get(old_entity_id).unique_id

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={
            "source": config_entries.SOURCE_RECONFIGURE,
            "entry_id": mock_entry.entry_id,
        },
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": RECONFIGURE_TCP}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == RECONFIGURE_TCP

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**tcp_form, CONF_UNIT_ID: 5}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert mock_entry.entry_id == old_entry_id
    assert mock_entry.data[CONF_UNIT_ID] == 5
    assert mock_entry.unique_id == "tcp:192.168.1.50:502#5"
    assert mock_entry.title == "SystemeVar Hertz STV050 (address 5)"
    assert (
        registry.async_get_entity_id("sensor", DOMAIN, f"{mock_entry.entry_id}_output_frequency")
        == old_entity_id
    )
    assert registry.async_get(old_entity_id).unique_id == old_unique_id


async def test_reconfigure_changes_the_link_type(
    hass: HomeAssistant,
    validating: AsyncMock,
    mock_entry: MockConfigEntry,
    serial_form: dict[str, Any],
) -> None:
    """A TCP entry can move to a serial port without becoming a new entry."""
    mock_entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={
            "source": config_entries.SOURCE_RECONFIGURE,
            "entry_id": mock_entry.entry_id,
        },
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": RECONFIGURE_SERIAL}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**serial_form, CONF_UNIT_ID: 2}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert mock_entry.data == {CONF_TYPE: TYPE_SERIAL, **{**serial_form, CONF_UNIT_ID: 2}}
    assert mock_entry.unique_id == "serial:/dev/ttyUSB0:9600:N:1#2"
    assert mock_entry.title == "SystemeVar Hertz STV050 (address 2)"


async def test_a_failed_reconfigure_keeps_what_the_user_typed(
    hass: HomeAssistant,
    validating: AsyncMock,
    mock_entry: MockConfigEntry,
    tcp_form: dict[str, Any],
) -> None:
    """The reconfigure form keeps the edited address, not the stored one."""
    mock_entry.add_to_hass(hass)

    with patch(VALIDATE, new_callable=AsyncMock, side_effect=ModbusTimeoutError()):
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={
                "source": config_entries.SOURCE_RECONFIGURE,
                "entry_id": mock_entry.entry_id,
            },
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"next_step_id": RECONFIGURE_TCP}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {**tcp_form, CONF_UNIT_ID: 9}
        )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}
    suggested = {
        marker.schema: marker.description["suggested_value"]
        for marker in result["data_schema"].schema
        if getattr(marker, "description", None)
    }
    assert suggested[CONF_UNIT_ID] == 9


async def test_reconfigure_refuses_a_drive_another_entry_already_has(
    hass: HomeAssistant,
    validating: AsyncMock,
    mock_entry: MockConfigEntry,
    tcp_form: dict[str, Any],
) -> None:
    """Two entries must not end up describing the same drive on the bus."""
    mock_entry.add_to_hass(hass)
    MockConfigEntry(
        domain=DOMAIN,
        title="SystemeVar Hertz STV050 (address 2)",
        data={**tcp_form, CONF_UNIT_ID: 2},
        unique_id="tcp:192.168.1.50:502#2",
    ).add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={
            "source": config_entries.SOURCE_RECONFIGURE,
            "entry_id": mock_entry.entry_id,
        },
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": RECONFIGURE_TCP}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**tcp_form, CONF_UNIT_ID: 2}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "already_configured"}
    suggested = {
        marker.schema: marker.description["suggested_value"]
        for marker in result["data_schema"].schema
        if getattr(marker, "description", None)
    }
    assert suggested[CONF_UNIT_ID] == 2
    assert mock_entry.data[CONF_UNIT_ID] == 1


async def test_reconfigure_menu_can_be_reopened(
    hass: HomeAssistant, mock_entry: MockConfigEntry
) -> None:
    """Returning to the menu and choosing another link form clears the old fields."""
    mock_entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={
            "source": config_entries.SOURCE_RECONFIGURE,
            "entry_id": mock_entry.entry_id,
        },
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": RECONFIGURE_SERIAL}
    )
    assert result["step_id"] == RECONFIGURE_SERIAL

    flow = hass.config_entries.flow._progress[result["flow_id"]]
    back = await flow.async_step_reconfigure()
    assert back["type"] is FlowResultType.MENU
    flow.cur_step = back

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": RECONFIGURE_TCP}
    )
    fields = {str(marker.schema) for marker in result["data_schema"].schema}
    assert fields == {"host", "port", "unit_id"}
