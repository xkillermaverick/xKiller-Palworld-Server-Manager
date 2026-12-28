"""Cloudflare Tunnel: an address without an account, or one under a domain of the user's own."""

from __future__ import annotations

import json
import re
import secrets
from collections.abc import Mapping
from pathlib import Path

from ..download import DownloadError, fetch_json
from ..files import read_json, write_atomic
from ..layout import WINDOWS
from ..programs import run_long
from ..tasks import Cancelled, Task
from .helper import Helper
from .kit import Kit, KitError
from .makers import CLOUDFLARED

QUICK = re.compile(r"https://((?!api\.)[a-z0-9-]+\.trycloudflare\.com)")
READY = "Registered tunnel connection"
_SIGN_IN = re.compile(r"https://dash\.cloudflare\.com/\S+")
_LONGEST = 600.0  # Seconds to choose a domain in the browser.
_TUNNEL = "tunnel.json"


def surroundings(pthData: Path) -> dict[str, str]:
    """Makes it keep its files in our folder. Otherwise it would read the settings of another tunnel of the user."""
    return {"HOME": str(pthData), "USERPROFILE": str(pthData)}


def known(strName: str) -> bool | None:
    """Says if a new name can be found already. None means that nobody could be asked.

    It asks Cloudflare and not the system, because that would remember for a while that the name was not there.
    """
    try:
        varRaw = fetch_json(
            f"https://cloudflare-dns.com/dns-query?name={strName}&type=A",
            dicHeaders={"Accept": "application/dns-json"},
            dblTimeout=10,
        )
    except DownloadError:
        return None
    return bool(varRaw.get("Answer")) if isinstance(varRaw, dict) else None


def connected(objKit: Kit) -> bool:
    """Says if this computer has a tunnel of its own at Cloudflare."""
    return bool(_number(objKit.data(CLOUDFLARED) / _TUNNEL))


def _number(pthTunnel: Path) -> str:
    """The number of our tunnel, from the file with its key."""
    varRaw = read_json(pthTunnel)
    strNumber = str(varRaw.get("TunnelID") or "") if isinstance(varRaw, dict) else ""
    return strNumber if re.fullmatch(r"[0-9a-fA-F-]{36}", strNumber) else ""


def command(objKit: Kit, dicNames: Mapping[str, int]) -> list[str]:
    """What to start so that each name leads to its port. For one without a name Cloudflare thinks of one."""
    lstStart = [str(objKit.file(CLOUDFLARED)), "tunnel", "--no-autoupdate"]
    if "" in dicNames:
        return [*lstStart, "--url", f"http://127.0.0.1:{dicNames['']}"]
    pthData = objKit.data(CLOUDFLARED)
    if not (strNumber := _number(pthData / _TUNNEL)):
        raise KitError("This computer is not connected to Cloudflare. Connect it again.")
    dicSettings = {
        "tunnel": strNumber,
        "credentials-file": str(pthData / _TUNNEL),
        "ingress": [
            *({"hostname": strName, "service": f"http://127.0.0.1:{intPort}"} for strName, intPort in dicNames.items()),
            {"service": "http_status:404"},
        ],
    }
    # Its settings are YAML, and every JSON file is that too.
    write_atomic(pthData / "settings.yml", json.dumps(dicSettings, indent=2).encode())
    return [*lstStart, "--config", str(pthData / "settings.yml"), "run"]


def connect(objKit: Kit, strName: str, objTask: Task, *, blnReplace: bool = False) -> None:
    """Lets the user choose the domain in the browser, and leads the name to this computer's tunnel.

    The tunnel is made the first time, or again when it belongs to another account than the one chosen in the browser.
    The key that Cloudflare gives for this can change every name of that domain. It is deleted as soon as this is done.
    """
    pthData = objKit.data(CLOUDFLARED)
    pthRight = pthData / ".cloudflared" / "cert.pem"
    try:
        _sign_in(objKit, pthRight, objTask)
        objTask.update("Connecting to Cloudflare", blnCanCancel=False)
        lstStart = [str(objKit.file(CLOUDFLARED)), "tunnel", "--origincert", str(pthRight)]
        pthNew = pthData / f".{_TUNNEL}"
        pthNew.unlink(missing_ok=True)
        strNumber = _number(pthData / _TUNNEL)
        if strNumber and run_long([*lstStart, "info", strNumber], objTask, dicMore=surroundings(pthData), dblLimit=90)[0]:
            strNumber = ""
        if not strNumber:
            strCalled = f"palworld-{secrets.token_hex(4)}"
            lstWords = [*lstStart, "create", "--credentials-file", str(pthNew), strCalled]
            intCode, strSaid = run_long(lstWords, objTask, dicMore=surroundings(pthData), dblLimit=90)
            if intCode or not (strNumber := _number(pthNew)):
                raise KitError(f"Cloudflare did not make a tunnel. {_reason(strSaid)}".strip())
        lstWords = [*lstStart, "route", "dns", *(["--overwrite-dns"] if blnReplace else []), strNumber, strName]
        intCode, strSaid = run_long(lstWords, objTask, dicMore=surroundings(pthData), dblLimit=90)
        if intCode and "already exists" in strSaid:
            raise NameTaken(f"{strName} leads somewhere else now.")
        if intCode:
            raise KitError(f"Cloudflare did not lead {strName} to this computer. {_reason(strSaid)}".strip())
        # With a name of another domain, it makes one like palworld.other.com.chosen.com and calls that a success.
        if not re.search(rf"(?<![\w.-]){re.escape(strName)}(?![\w-]|\.\w)", strSaid):
            raise KitError(f"{strName} does not belong to the domain you chose in the browser.")
        if pthNew.is_file():
            pthNew.replace(pthData / _TUNNEL)
    finally:
        pthRight.unlink(missing_ok=True)
        (pthData / f".{_TUNNEL}").unlink(missing_ok=True)


class NameTaken(KitError):
    """The name already leads to another place, which the user may want to keep."""


def _sign_in(objKit: Kit, pthRight: Path, objTask: Task) -> None:
    """Opens Cloudflare's page in the browser and waits until a domain was chosen there."""
    pthRight.unlink(missing_ok=True)
    pthData = objKit.data(CLOUDFLARED)

    def heard(strLine: str) -> None:
        """The page, for a browser that did not open by itself."""
        if objFound := _SIGN_IN.search(strLine):
            objTask.update(f"Choose your domain in the browser: {objFound[0]}")

    objTask.update("Choose your domain in the browser")
    objHelper = Helper("cloudflare-sign-in", heard)
    objHelper.start([str(objKit.file(CLOUDFLARED)), "tunnel", "login"], pthData, surroundings(pthData))
    try:
        for _intTurn in range(int(_LONGEST * 2)):
            if not objHelper.running:
                break
            objTask.sleep(0.5)
        else:
            raise KitError("No domain was chosen in the browser.")
    finally:
        objHelper.stop()
    if objTask.cancelled:
        raise Cancelled
    if not pthRight.is_file():
        raise KitError(f"Cloudflare did not let this app in. {_reason(chr(10).join(objHelper.objLast))}".strip())
    if not WINDOWS:
        pthRight.chmod(0o600)


def _reason(strSaid: str) -> str:
    """The last thing it complained about, in its own words."""
    lstWrong = [strLine for strLine in strSaid.splitlines() if re.search(r"\bERR\b|error|failed", strLine, re.I)]
    strLast = re.sub(r"^\S+Z ERR ", "", lstWrong[-1].strip()) if lstWrong else ""
    return f"It said: {strLast[:240]}" if strLast else ""
