"""A computer without a screen: choices from the environment, and the first account for the control panel.

Hosting companies and containers give a program its choices as words in its environment. They count at every start, so
what stands there is the last word, and everything else is changed in the control panel as usual.
"""

from __future__ import annotations

import ipaddress
import logging
import time
from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING

from .. import agreement
from ..hosting.front import clean_name
from ..identity import in_container
from ..paths import AppPaths
from ..settings import AppSettings, SettingsStore

if TYPE_CHECKING:
    from ..engine import Engine

logApp = logging.getLogger(__name__)

_START = "XKPAL_"
_YES = ("1", "yes", "true", "on")
# Names with the same beginning that mean something elsewhere in the app.
_OTHERS = ("XKPAL_DATA", "XKPAL_FILE")
_WAIT = 30.0


def _port(strWord: str) -> int:
    """A port, or a ValueError."""
    if not strWord.isdecimal() or not 0 < int(strWord) < 65536:
        raise ValueError(strWord)
    return int(strWord)


def _panel(objSettings: AppSettings, strWord: str) -> None:
    """The control panel, open for everybody who has an account. Nobody sits in front of this computer."""
    objSettings.dicFeatures["site"] = strWord.lower() in _YES
    objSettings.objSite.strReach = "everywhere"


def _panel_port(objSettings: AppSettings, strWord: str) -> None:
    """The port of the control panel."""
    objSettings.objSite.intPort = _port(strWord)


def _panel_name(objSettings: AppSettings, strWord: str) -> None:
    """The name people type to get to it."""
    if strWord != "localhost" and not clean_name(strWord):
        ipaddress.ip_address(strWord)
    if strWord not in objSettings.objSite.lstNames:
        objSettings.objSite.lstNames.insert(0, strWord)


def _server_folder(objSettings: AppSettings, strWord: str) -> None:
    """Where the server is, or where it will be."""
    objSettings.objServer.strFolder = strWord


def _server_port(objSettings: AppSettings, strWord: str) -> None:
    """The port of the game."""
    objSettings.objServer.objLaunch.intPort = _port(strWord)


CHOICES: dict[str, Callable[[AppSettings, str], None]] = {
    "XKPAL_PANEL": _panel,
    "XKPAL_PANEL_PORT": _panel_port,
    "XKPAL_PANEL_NAME": _panel_name,
    "XKPAL_SERVER_FOLDER": _server_folder,
    "XKPAL_SERVER_PORT": _server_port,
}
ACCEPT = "XKPAL_ACCEPT_AGREEMENT"


def take(objPaths: AppPaths, dicEnvironment: Mapping[str, str]) -> list[str]:
    """Puts the choices into the settings. Returns what could not be used, in words."""
    lstWrong = []
    if dicEnvironment.get(ACCEPT, "").lower() in _YES and not agreement.accepted(objPaths):
        agreement.accept(objPaths, "environment")
    dicWords = {strName: strWord.strip() for strName, strWord in dicEnvironment.items() if strName.startswith(_START)}
    lstWrong += [f"{strName} is not known." for strName in dicWords if strName not in (*CHOICES, *_OTHERS, ACCEPT)]
    dicWords = {strName: strWord for strName, strWord in dicWords.items() if strName in CHOICES and strWord}
    if dicWords:
        objStore = SettingsStore(objPaths.settings)
        for strName, strWord in dicWords.items():
            try:
                CHOICES[strName](objStore.objValue, strWord)
            except ValueError:
                lstWrong.append(f"{strName} cannot be {strWord}.")
        objStore.save()
    return lstWrong


def tell(objEngine: Engine, fncEnds: Callable[[], bool]) -> None:
    """Shows in the terminal where the control panel is. While nobody has an account, the link there makes the first one."""
    dblEnd = time.monotonic() + _WAIT
    while (objSite := objEngine.objFeatures.get("site")) is None or objSite.objServer is None or not objSite.objServer.open:
        if fncEnds() or not objEngine.settings.dicFeatures.get("site") or time.monotonic() > dblEnd:
            if objSite is not None and objSite.strProblem:
                print(objSite.strProblem, flush=True)
            return
        time.sleep(0.2)
    objHost, strAddress = objSite.objHost, objSite.objDoor.address or objSite.objHost.address()
    if in_container() and not objHost.options.lstNames:
        # The address inside is of no use. The port leads to the computer around it.
        strAddress = f"https://localhost:{objHost.options.intPort}"
    strAddress = f"{strAddress}/control"
    lstOwners = [objOne for objOne in objHost.objPeople.everyone() if objOne.strRole == "owner"]
    if any(objOne.strProof for objOne in lstOwners):
        print(f"Control panel: {strAddress}", flush=True)
        return
    # The link of the last start may be lost, so a new one comes until somebody used it.
    strInvite = (
        objHost.objPeople.invite_again(lstOwners[0].strId) if lstOwners else objHost.objPeople.add("Founder", "owner")[1]
    )
    print(f"Control panel: {strAddress}#invite={strInvite}", flush=True)
    print("Open this link and choose a password. It works once.", flush=True)
