"""Adds a Windows Firewall rule for the game port, with the user's permission."""

from __future__ import annotations

import subprocess

from .layout import WINDOWS

RULE = "Palworld server (xKiller)"


def is_open(port: int) -> bool | None:
    """True or False when Windows can tell us, otherwise None."""
    if not WINDOWS:
        return None
    try:
        result = subprocess.run(
            ["netsh", "advfirewall", "firewall", "show", "rule", f"name={RULE}"],  # noqa: S607
            capture_output=True,
            text=True,
            errors="replace",
            timeout=15,
            creationflags=subprocess.CREATE_NO_WINDOW,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.returncode == 0 and str(port) in result.stdout.split()


def open_port(port: int) -> bool:
    """Windows shows its own permission prompt. Returns False when it is declined."""
    if not WINDOWS:
        return False
    import ctypes

    arguments = (
        f'/d /c netsh advfirewall firewall delete rule name="{RULE}" & '
        f'netsh advfirewall firewall add rule name="{RULE}" dir=in action=allow protocol=UDP localport={int(port)}'
    )
    hidden = 0
    result = ctypes.windll.shell32.ShellExecuteW(None, "runas", "cmd.exe", arguments, None, hidden)
    return result > 32
