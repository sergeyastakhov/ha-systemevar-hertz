"""Local Windows shim: stop the Home Assistant harness from blocking sockets.

The plugin allows only unix sockets, which Windows lacks, while asyncio builds its
event loop over a loopback socket there. Tests reach the device through mocks and
never touch the network, so the guard is what breaks the harness, not the tests.

Used only on this workstation via ``-p ha_socket_off``; continuous integration
keeps the real guard.
"""

from __future__ import annotations

from typing import Any

import pytest_socket


def pytest_configure(config: Any) -> None:
    """Replace the guard with no-ops before the harness installs it."""

    def _allow_all(*args: Any, **kwargs: Any) -> None:
        return None

    pytest_socket.disable_socket = _allow_all
    pytest_socket.socket_allow_hosts = _allow_all
