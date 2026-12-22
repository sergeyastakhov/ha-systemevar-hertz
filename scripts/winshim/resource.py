"""Minimal ``resource`` shim so the Home Assistant test tooling imports on Windows.

``homeassistant/util/resource.py`` raises the open-file descriptor limit at
startup, which Windows manages itself. The test harness does not depend on the
limit, so the calls become no-ops.

Development scaffolding for a Windows workstation; continuous integration uses
the real module on Linux.
"""

from __future__ import annotations

RLIMIT_NOFILE = 8
RLIM_INFINITY = -1
RLIMIT_AS = 9
RLIMIT_CORE = 4


def getrlimit(resource: int) -> tuple[int, int]:
    """Report a generous, self-managed limit."""
    return (8192, RLIM_INFINITY)


def setrlimit(resource: int, limits: tuple[int, int]) -> None:
    """Accept a limit change without doing anything: Windows manages its own."""
