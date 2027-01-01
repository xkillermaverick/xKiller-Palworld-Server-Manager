"""One file that sets up many computers the same way: for an event, a school or a company with many of them.

The window writes it from the server it looks after, and ``--setup FILE`` uses it on the other computers, where nobody
has to press anything: settings, rules of the world, the server itself, its start, and the control panel. Each computer
gets admin and control panel passwords of its own. What belongs to one server stays at home: players, worlds, bans, bots,
websites and keys.

A computer that has a server already is left alone, and the same file counts only once. So a script may use it at every
start of a computer.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .. import agreement, another, ini, ways
from ..files import write_atomic
from ..paths import AppPaths
from ..process import LaunchError
from ..settings import AppSettings, SettingsStore, from_dict, to_dict
from ..worldconfig import WorldConfig, make_password

if TYPE_CHECKING:
    from ..engine import Engine

KIND = "xkiller-outpost-setup"
_USED = "setup-used.txt"
# What each computer gets anew. The password that players type goes along, because they need it.
_HOME = frozenset({"ServerName", "AdminPassword", "PublicIP"})
_LARGEST = 4 * 1024 * 1024
_LONGEST_JOB = 4 * 3600.0
Say = Callable[[str], object]


class SetupError(RuntimeError):
    """The file cannot be used, in words the user can read."""


def written(
    objEngine: Engine, strFolder: str, strName: str, *, blnInstall: bool, blnStart: bool, blnPanel: bool
) -> dict[str, Any]:
    """Everything the file holds. Whoever writes it accepts the user agreement for the computers it is for."""
    objNow = objEngine.settings
    objNew = another.settings_for(objNow, Path("server"), objNow.objServer.objLaunch.intPort)
    objNew.objServer.strFolder, objNew.objServer.blnStartWithApp = strFolder, blnStart
    if blnPanel:
        objNew.dicFeatures["site"] = True
        objNew.objSite.strReach, objNew.objSite.intPort = "everywhere", objNow.objSite.intPort
    dicWorld = dict(objEngine.objWorld.raw()) if objEngine.objWorld else {}
    dicWorld = {strKey: strValue for strKey, strValue in dicWorld.items() if strKey not in _HOME}
    return {
        "kind": KIND,
        "version": 1,
        "agreed": agreement.version(),
        "install": blnInstall,
        "name": strName,
        "settings": to_dict(objNew),
        "world": dicWorld,
    }


def save(dicFile: Mapping[str, Any], pthFile: Path) -> None:
    """Writes it."""
    write_atomic(pthFile, json.dumps(dicFile, indent=2, ensure_ascii=False).encode("utf-8"))


def read(pthFile: Path) -> tuple[dict[str, Any], str]:
    """The file and its fingerprint. Raises SetupError when it is none."""
    try:
        if pthFile.stat().st_size > _LARGEST:
            raise SetupError("This is not a setup file of this app.")
        bytFile = pthFile.read_bytes()
        dicFile = json.loads(bytFile)
    except OSError as excError:
        raise SetupError(f"The setup file cannot be read: {excError.strerror or excError}") from excError
    except ValueError as excError:
        raise SetupError("This is not a setup file of this app.") from excError
    if not isinstance(dicFile, dict) or dicFile.get("kind") != KIND or not isinstance(dicFile.get("settings"), dict):
        raise SetupError("This is not a setup file of this app.")
    if dicFile.get("version") != 1:
        raise SetupError("This file is from a newer version of the app. Update the app first.")
    return dicFile, hashlib.sha256(bytFile).hexdigest()


def filled(strText: str, strComputer: str) -> str:
    """A text with the name of this computer in it, or the number at the end of that name."""
    mchNumber = re.search(r"\d+$", strComputer)
    return strText.replace("{computer}", strComputer).replace("{number}", mchNumber[0] if mchNumber else "1")


def use(pthFile: Path, objPaths: AppPaths, fncSay: Say = print, strComputer: str = "") -> bool:
    """Sets up this computer. Says if the app can go on. Nothing is changed when something is wrong with the file."""
    from ..engine import Engine

    dicFile, strPrint = read(pthFile)
    objPaths.ensure()
    pthUsed = objPaths.pthRoot / _USED
    if pthUsed.is_file() and pthUsed.read_text("utf-8").strip() == strPrint:
        fncSay("This file was used on this computer already.")
        return True
    objStore = SettingsStore(objPaths.settings)
    if objStore.objValue.objServer.strFolder.strip():
        raise SetupError("This computer has a server already, so nothing was changed.")
    objNew = from_dict(AppSettings, dicFile["settings"])
    strComputer = strComputer or platform.node().partition(".")[0] or "computer"
    strFolder = filled(objNew.objServer.strFolder.strip(), strComputer)
    pthServer = Path(os.path.expandvars(strFolder)).expanduser()
    if not strFolder or not pthServer.is_absolute():
        raise SetupError("The setup file names no folder for the server.")
    if dicFile.get("agreed") == agreement.version() and not agreement.accepted(objPaths):
        agreement.accept(objPaths, "setup")
    blnInstall = dicFile.get("install") is True
    objLayout = ways.layout(pthServer, objNew.objServer.objWay)
    # The app only knows the folder once there is a server in it.
    objNew.objServer.strFolder = "" if blnInstall and not objLayout.installed else str(pthServer)
    objStore.objValue = objNew
    objStore.save()
    if objNew.objServer.strFolder == "":
        fncSay("Getting the server. This takes a while.")
        objEngine = Engine(objPaths)
        try:
            objTask = objEngine.install_server(pthServer, blnTry=False)
            objTask.objFinished.wait(_LONGEST_JOB)
            if objTask.strProblem or not objLayout.installed:
                raise SetupError(objTask.strProblem or "The server did not arrive.")
        except LaunchError as excError:
            raise SetupError(str(excError)) from excError
        finally:
            objEngine.close()
    dicWorld = {str(strKey): str(strValue) for strKey, strValue in (dicFile.get("world") or {}).items()}
    strName = filled(str(dicFile.get("name") or "{computer}"), strComputer)
    dicWorld |= {"ServerName": ini.quote(strName), "AdminPassword": ini.quote(make_password())}
    WorldConfig(objLayout, objPaths.pthRoot / "waiting-settings.json").write(dicWorld)
    pthUsed.write_text(strPrint, "utf-8")
    fncSay(f"{strName} is set up.")
    return True
