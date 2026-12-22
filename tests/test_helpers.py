"""Link helpers, defaults and identity."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import pytest
from homeassistant.const import CONF_HOST, CONF_PORT
from modbus_connection import ModbusSerialParams, ModbusTcpParams

from custom_components.systemevar_hertz.const import (
    CONF_TYPE,
    CONF_UNIT_ID,
    TYPE_SERIAL,
    TYPE_TCP,
)
from custom_components.systemevar_hertz.helpers import (
    CONNECTIONS_STORE,
    YAML_HUBS_STORE,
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


def test_tcp_params_and_identity(tcp_form: dict[str, Any]) -> None:
    """TCP parameters keep the gateway port and address in separate forms."""
    data = {CONF_TYPE: TYPE_TCP, **tcp_form}
    params = create_modbus_params(data)

    assert isinstance(params, ModbusTcpParams)
    assert params.host == "192.168.1.50"
    assert params.port == 502
    assert create_unique_id(data) == "tcp:192.168.1.50:502#1"
    assert create_title(data) == "SystemeVar Hertz STV050 (address 1)"
    assert create_link_label(data) == "192.168.1.50:502"


def test_serial_params_are_fixed_to_eight_data_bits(serial_form: dict[str, Any]) -> None:
    """The serial link always has eight data bits, even when the form omits them."""
    data = {CONF_TYPE: TYPE_SERIAL, **serial_form}
    params = create_modbus_params(data)

    assert isinstance(params, ModbusSerialParams)
    assert params.device == "/dev/ttyUSB0"
    assert params.baudrate == 9600
    assert params.parity == "N"
    assert params.stopbits == 1
    assert params.bytesize == 8
    assert create_unique_id(data) == "serial:/dev/ttyUSB0:9600:N:1#1"
    assert create_link_label(data) == "/dev/ttyUSB0"


@pytest.mark.parametrize(("unit_id", "expected"), [(1, "tcp:h:502#1"), (247, "tcp:h:502#247")])
def test_identity_keeps_address_bounds(unit_id: int, expected: str) -> None:
    """The address is part of the identity and the supported bounds are preserved."""
    assert (
        create_unique_id(
            {
                CONF_TYPE: TYPE_TCP,
                CONF_HOST: "h",
                CONF_PORT: 502,
                CONF_UNIT_ID: unit_id,
            }
        )
        == expected
    )


def test_serial_port_existence(tmp_path: Path) -> None:
    """A missing serial device is reported separately from one that will not open."""
    present = {"type": TYPE_SERIAL, "device": str(tmp_path)}
    missing = {"type": TYPE_SERIAL, "device": str(tmp_path / "missing")}

    assert serial_port_exists(present) is True
    assert serial_port_exists(missing) is False
    assert serial_port_exists({"type": TYPE_TCP}) is True


def test_present_serial_ports_lists_common_names(tmp_path: Path) -> None:
    """The hint lists the usual Linux names for a serial adapter."""
    (tmp_path / "serial" / "by-id").mkdir(parents=True)
    (tmp_path / "serial" / "by-id" / "usb-1").touch()
    (tmp_path / "ttyUSB0").touch()
    original_path = Path

    def fake_path(value: str) -> Path:
        return tmp_path if value == "/dev" else original_path(value)

    with patch("custom_components.systemevar_hertz.helpers.Path", side_effect=fake_path):
        ports = present_serial_ports()

    assert str(tmp_path / "serial" / "by-id" / "usb-1") in ports
    assert "/dev/ttyUSB0" in ports


def test_held_serial_links_keeps_only_serial_endpoints(hass: Any) -> None:
    """The shared registry names serial links, not TCP endpoints."""
    hass.data[CONNECTIONS_STORE] = {
        ("serial", "/dev/ttyUSB0"): object(),
        ("tcp", "192.168.1.50", 502): object(),
        ("unrelated",): object(),
    }
    assert held_serial_links(hass) == ["/dev/ttyUSB0"]


def test_same_device_under_another_path(hass: Any, tmp_path: Path) -> None:
    """Two spellings of one device are one occupied port."""
    alias = tmp_path / "sub" / ".." / "port"
    device = tmp_path / "port"
    (tmp_path / "sub").mkdir()
    device.touch()
    data = {"type": TYPE_SERIAL, "device": str(device)}
    with patch(
        "custom_components.systemevar_hertz.helpers.held_serial_links",
        return_value=[str(alias), str(device)],
    ):
        assert same_device_under_another_path(hass, data) == str(alias)

    with patch(
        "custom_components.systemevar_hertz.helpers.held_serial_links",
        return_value=[str(device)],
    ):
        assert same_device_under_another_path(hass, data) is None
    assert same_device_under_another_path(hass, {"type": TYPE_TCP}) is None


def test_yaml_hubs_using_and_alias_match(hass: Any, tmp_path: Path) -> None:
    """A YAML hub is matched by the exact path or by resolving its alias."""
    (tmp_path / "sub").mkdir()
    device = tmp_path / "port"
    device.touch()
    alias = tmp_path / "sub" / ".." / "port"
    hass.data[YAML_HUBS_STORE] = {
        "default": SimpleNamespace(endpoint=("serial", str(alias))),
        "other": SimpleNamespace(endpoint=("tcp", "host", 502)),
    }
    data = {"type": TYPE_SERIAL, "device": str(device)}

    assert yaml_hubs_using(hass) == [("default", str(alias))]
    assert yaml_hub_for(hass, data) == "default"
    assert yaml_hub_for(hass, {**data, "device": str(tmp_path / "missing")}) is None
    assert yaml_hub_for(hass, {"type": TYPE_TCP}) is None
