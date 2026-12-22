"""Minimal ``fcntl`` shim so the Home Assistant test tooling imports on Windows.

Home Assistant itself requires POSIX, and ``homeassistant/runner.py`` imports
``fcntl`` for a file lock that only matters when running the CLI. The test
harness never takes that lock, so a no-op stand-in is enough to let
``pytest-homeassistant-custom-component`` load here.

This file is development scaffolding for a Windows workstation. Continuous
integration runs the same tests on Linux, where the real module is used.
"""

from __future__ import annotations

from typing import Any

LOCK_SH = 1
LOCK_EX = 2
LOCK_NB = 4
LOCK_UN = 8

F_GETFD = 1
F_SETFD = 2
FD_CLOEXEC = 1


def flock(fd: int, operation: int) -> None:
    """Pretend to lock a file: the test harness never relies on the lock."""


def ioctl(fd: int, request: int, arg: Any = 0, mutate_flag: bool = True) -> Any:
    """Reject ioctl, which no code path under test uses."""
    raise NotImplementedError("ioctl is not available on Windows")


def fcntl(fd: int, cmd: int, arg: Any = 0) -> Any:
    """Reject fcntl, which no code path under test uses."""
    raise NotImplementedError("fcntl is not available on Windows")
