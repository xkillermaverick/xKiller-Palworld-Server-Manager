"""Makes a zip that helps someone else find a problem, without passwords, addresses or player IDs."""

from __future__ import annotations

import json
import platform
import re
import zipfile
from datetime import datetime
from pathlib import Path

from .. import __version__
from . import catalog, text
from .detective import Case
from .engine import Engine
from .layout import COPY_FOLDER

_HIDE = (
    (re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b"), "[address]"),
    (re.compile(r"\b(?:[0-9a-f]{1,4}:){3,7}[0-9a-f]{1,4}\b", re.IGNORECASE), "[address]"),
    (re.compile(r"\b(steam|gdk|psn|xbox|mac)_\w+", re.IGNORECASE), r"\1_[id]"),
    (re.compile(r"\b7656\d{13}\b"), "[id]"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), "[email]"),
    (re.compile(r"https?://\S*(?:webhook|token|key)\S*", re.IGNORECASE), "[address]"),
    (re.compile(r"(?i)(password\W{1,3})\S+"), r"\1[hidden]"),
    (re.compile(r"(?i)([a-z]:\\users\\)[^\\\s\"]+"), r"\1[name]"),
    (re.compile(r"(/home/|/Users/)[^/\s\"]+"), r"\1[name]"),
)
_KEEP = (
    "features",
    "restart",
    "crash",
    "backup",
    "save_watch",
    "memory",
    "sleep",
    "server_update",
    "themes",
)


def clean(strText: str) -> str:
    """Takes addresses, IDs and names of folders out of a text."""
    for rgxPattern, strReplacement in _HIDE:
        strText = rgxPattern.sub(strReplacement, strText)
    return strText


def _tail(pthLocation: Path | None, intSize: int = 512 * 1024) -> str:
    """The last part of a log."""
    if pthLocation is None:
        return ""
    try:
        with pthLocation.open("rb") as filStream:
            filStream.seek(max(0, pthLocation.stat().st_size - intSize))
            return filStream.read(intSize).decode("utf-8", errors="replace")
    except OSError:
        return ""


def crash_words(objEngine: Engine, objCase: Case) -> str:
    """One crash with everything that is known about it, to be pasted where people help each other."""
    strBuild = objEngine.objLayout.installed_build() if objEngine.objLayout else ""
    lstWords = [
        objCase.strTitle,
        objCase.strWhy,
        "",
        f"When: {datetime.fromtimestamp(objCase.dblAt):%Y-%m-%d %H:%M}",
        f"Ran for: {text.duration(objCase.dblRan) if objCase.dblRan else 'not known'}",
        f"Palworld build: {strBuild or 'not known'}, on {platform.platform()}",
        *(f"{strWhere}: {strWords}" for strWhere, strWords in objCase.lstClues),
        *(
            ["Changed since it last ran well:", *(f"- {strChange}" for strChange in objCase.lstChanges)]
            * bool(objCase.lstChanges)
        ),
        *(["", "Last lines:", *objCase.lstLog[-30:]] if objCase.lstLog else ()),
    ]
    strAll = "\n".join(lstWords)
    if objEngine.objWorld is not None and (strSecret := objEngine.objWorld.connection().strPassword):
        strAll = strAll.replace(strSecret, "[hidden]")
    return clean(strAll)


def save(objEngine: Engine, pthTarget: Path) -> Path:
    """Writes a report the user can share, without passwords, names or addresses."""
    from .settings import to_dict

    objNow = objEngine.objSnapshot
    dicChoices = {strName: varValue for strName, varValue in to_dict(objEngine.settings).items() if strName in _KEEP}
    if "backup" in dicChoices:
        dicChoices["backup"].pop("folder", None)
        dicChoices["backup"].pop("copy_to", None)
        dicChoices["backup"].pop("away_address", None)
        dicChoices["backup"].pop("away_user", None)
    dicWorld = {}
    if objEngine.objWorld is not None:
        setSecret = {*catalog.SECRET_KEYS, "ServerName", "ServerDescription", "PublicIP"}
        dicWorld = {strKey: strValue for strKey, strValue in objEngine.objWorld.raw().items() if strKey not in setSecret}
    dicAbout = {
        "app": __version__,
        "windows": platform.platform(),
        "server_build": objEngine.objLayout.installed_build() if objEngine.objLayout else "",
        "server_version": objNow.objInfo.strVersion if objNow.objInfo else "",
        "state": objNow.enmState,
        "connection": objNow.enmLink,
        "made": datetime.now().isoformat(timespec="seconds"),
    }
    lstSecrets = [objEngine.objWorld.connection().strPassword] if objEngine.objWorld else []
    dicParts = {
        "about.json": json.dumps(dicAbout, indent=2),
        "choices.json": json.dumps(dicChoices, indent=2),
        "world-settings.json": json.dumps(dicWorld, indent=2),
        "app.log": _tail(objEngine.objPaths.logs / "app.log"),
        "server.log": _tail(objEngine.objProcess.pthLogFile if objEngine.objProcess else None),
    }
    # What the copy said when an update was tried last. It is in no folder of the server any more.
    if lstTests := sorted((objEngine.objPaths.logs / COPY_FOLDER).glob("server-*.log")):
        dicParts["update-test.log"] = _tail(lstTests[-1])
    if (objDetective := objEngine.objFeatures.get("crash_detective")) is not None:
        dicParts["crashes.txt"] = "\n\n----\n\n".join(
            crash_words(objEngine, objCase) for objCase in objDetective.cases()[:5]
        )
    with zipfile.ZipFile(pthTarget, "w", zipfile.ZIP_DEFLATED) as filArchive:
        for strName, strText in dicParts.items():
            for strSecret in filter(None, lstSecrets):
                strText = strText.replace(strSecret, "[hidden]")
            filArchive.writestr(strName, clean(strText))
    return pthTarget
