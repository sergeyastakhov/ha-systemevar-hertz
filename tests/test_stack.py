"""The declared Home Assistant version and pins match the test stack."""

from __future__ import annotations

import json
from importlib.metadata import version
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HACS = json.loads((ROOT / "hacs.json").read_text(encoding="utf-8"))
REQUIREMENTS = (ROOT / "requirements_test.txt").read_text(encoding="utf-8")
MANIFEST = json.loads(
    (ROOT / "custom_components" / "systemevar_hertz" / "manifest.json").read_text(encoding="utf-8")
)


def _pinned(name: str) -> str:
    """The exact version of one requirement, or a failure naming what is missing."""
    for line in REQUIREMENTS.splitlines():
        entry = line.strip()
        if entry.startswith(f"{name}=="):
            return entry.split("==", 1)[1]
    message = f"{name} is not pinned in requirements_test.txt"
    raise AssertionError(message)


def test_declared_minimum_is_the_tested_version() -> None:
    """hacs.json promises the version the harness runs."""
    assert HACS["homeassistant"] == version("homeassistant")


def test_harness_pin_is_the_installed_version() -> None:
    """The pinned harness is the one the test environment actually uses."""
    assert _pinned("pytest-homeassistant-custom-component") == version(
        "pytest-homeassistant-custom-component"
    )


def test_library_pin_matches_the_manifest() -> None:
    """The test requirement and the manifest use the same published library."""
    assert (
        _pinned("systemevar-hertz-modbus-library") == MANIFEST["requirements"][0].split("==", 1)[1]
    )


def test_modbus_stack_is_pinned_to_the_installed_versions() -> None:
    """The protocol transport pins in requirements_test are what the tests import."""
    assert _pinned("modbus-connection[tmodbus]") == version("modbus-connection")
    assert _pinned("tmodbus") == version("tmodbus")
    assert _pinned("pymodbus") == version("pymodbus")


def test_harness_support_pins_are_the_installed_versions() -> None:
    """The harness' Bluetooth shim and snapshot serializer do not float."""
    assert _pinned("habluetooth") == version("habluetooth")
    assert _pinned("syrupy") == version("syrupy")


def test_declared_version_is_semantic() -> None:
    """The integration declares the release version and it is a plain SemVer."""
    assert MANIFEST["version"] == "0.1.0"
