"""Adds a Windows Firewall rule for the game port, with the user's permission."""

from __future__ import annotations

import subprocess

from .layout import WINDOWS, of_windows

RULE = "Palworld server (xKiller)"


def is_open(intPort: int) -> bool | None:
    """True or False when Windows can tell us, otherwise None."""
    if not WINDOWS:
        return None
    try:
        objResult = subprocess.run(
            [of_windows("netsh.exe"), "advfirewall", "firewall", "show", "rule", f"name={RULE}"],
            capture_output=True,
            text=True,
            errors="replace",
            timeout=15,
            creationflags=subprocess.CREATE_NO_WINDOW,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return objResult.returncode == 0 and str(intPort) in objResult.stdout.split()


def open_port(intPort: int) -> bool:
    """Windows shows its own permission prompt. Returns False when it is declined."""
    if not WINDOWS:
        return False
    import ctypes

    strArguments = (
        f'/d /c netsh advfirewall firewall delete rule name="{RULE}" & '
        f'netsh advfirewall firewall add rule name="{RULE}" dir=in action=allow protocol=UDP localport={int(intPort)}'
    )
    intHidden = 0
    varResult = ctypes.windll.shell32.ShellExecuteW(None, "runas", of_windows("cmd.exe"), strArguments, None, intHidden)
    return varResult > 32
