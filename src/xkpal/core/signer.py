"""Who signed a program for Windows. A signature that is broken or not trusted counts as none."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from .layout import WINDOWS, for_powershell, of_windows

# The path is handed over beside the command, so nothing in it can become part of the command.
_SCRIPT = (
    "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
    "$objSigned=Get-AuthenticodeSignature -LiteralPath $env:XKPAL_FILE;"
    "if($objSigned.Status -eq 'Valid'){$objSigned.SignerCertificate.Subject}"
)


def signer(pthProgram: Path) -> str:
    """The company a program's signature names, or nothing."""
    if not WINDOWS:
        return ""
    try:
        objDone = subprocess.run(
            [of_windows(r"WindowsPowerShell\v1.0\powershell.exe"), "-NoProfile", "-NonInteractive", "-Command", _SCRIPT],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=60,
            env=for_powershell(XKPAL_FILE=str(pthProgram)),
            creationflags=subprocess.CREATE_NO_WINDOW,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    mchFound = re.search(r'(?:^|,\s*)O=(?:"([^"]+)"|([^,]+))', objDone.stdout.decode("utf-8", "replace").strip())
    return (mchFound[1] or mchFound[2]).strip() if mchFound else ""


def signed_by(pthProgram: Path, strMaker: str) -> bool:
    """Says if a program is really from this maker."""
    return re.match(rf"{re.escape(strMaker)}\b", signer(pthProgram)) is not None
