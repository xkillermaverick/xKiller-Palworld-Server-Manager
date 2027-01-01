"""Works together with PalDefender, an anti-cheat that runs inside the Palworld server.

PalDefender is a program of its own, by Zvendson. This file reads and writes its settings,
and opens a private line to it. Who does which job is decided in duties.py.
Everything here also works on Linux, for which PalDefender has its own version since 1.9.4.
"""

from __future__ import annotations

import contextlib
import http.client
import json
import re
import secrets
import string
from collections.abc import Iterable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any
from urllib.parse import quote

from . import catalog, guardlist
from .catalog import Setting, Type
from .files import read_json, write_atomic, write_json
from .layout import ServerLayout

PORT = 17993
FAILED = "PalDefender failed to run"
# How much of the end of the server's log is worth reading.
LOG_END = 64 * 1024
TOKEN_NAME = "xKiller-Server-Manager.json"  # noqa: S105
# Only what this app uses. Deleting bases and reading players' bags is not among it.
PERMISSIONS = (
    "REST.Version.Read",
    "REST.Reload.Config",
    "REST.Players.Read",
    "REST.Banlist.Read",
    "REST.Items.Give",
    "REST.Pals.Give",
    "REST.PalEggs.Give",
    "REST.Progression.Give",
    "REST.Techs.Learn",
    "REST.Punishments.Kick",
    "REST.Punishments.Ban",
    "REST.Punishments.Unban",
    "REST.Messages.Alert",
    "REST.Messages.Broadcast",
    "REST.Messages.Send.PlayerChat",
    "REST.Messages.Send.Log.Normal",
    "REST.Messages.Send.Log.Important",
)


class GuardError(ValueError):
    """PalDefender could not do something, in words the user can read."""


def lenient(strText: str) -> dict[str, Any]:
    """Reads JSON that a person edited: comments and a comma too many are forgiven.

    PalDefender itself refuses such a file and quietly goes on with its old settings.
    """
    strPattern = r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/'

    def without_comment(mchFound: re.Match[str]) -> str:
        """Keeps texts as they are and drops comments."""
        return mchFound[0] if mchFound[0].startswith('"') else ""

    strClean = re.sub(strPattern, without_comment, strText, flags=re.DOTALL)

    def without_comma(mchFound: re.Match[str]) -> str:
        """Keeps texts as they are and drops a comma before a closing bracket."""
        return mchFound[0] if mchFound[0].startswith('"') else mchFound[1]

    strClean = re.sub(r'"(?:\\.|[^"\\])*"|,\s*([}\]])', without_comma, strClean, flags=re.DOTALL)
    varValue = json.loads(strClean)
    if not isinstance(varValue, dict):
        raise ValueError("expected a group of settings")  # noqa: TRY004
    return varValue


def _flat(dicFile: Mapping[str, Any]) -> Iterator[tuple[str, Any]]:
    """Every setting with its full name. The Discord addresses are one level deeper."""
    for strKey, varValue in dicFile.items():
        if isinstance(varValue, dict):
            for strInner, varItem in varValue.items():
                yield f"{strKey}.{strInner}", varItem
        else:
            yield strKey, varValue


class Guard:
    """PalDefender in one server folder: is it there, how is it set, and what changes are waiting."""

    def __init__(self, objLayout: ServerLayout, pthWaitingFile: Path) -> None:
        """Looks after PalDefender's Config.json and the changes that wait for the server to stop."""
        self.objLayout = objLayout
        self._pthWaitingFile = pthWaitingFile
        self.dicWaiting: dict[str, str] = {}
        self._dicBefore: dict[str, str] = {}
        varStored = read_json(pthWaitingFile)
        if isinstance(varStored, dict) and varStored.get("server") == str(objLayout.pthRoot):
            varChanges = varStored.get("changes")
            if isinstance(varChanges, dict):
                self.dicWaiting = {str(strKey): str(strRaw) for strKey, strRaw in varChanges.items()}

    # Where things are

    @property
    def program(self) -> Path:
        """PalDefender itself."""
        return self.objLayout.binaries / ("PalDefender.dll" if self.objLayout.blnWindows else "PalDefender.so")

    @property
    def folder(self) -> Path:
        """The folder in which PalDefender keeps its settings and logs."""
        return self.objLayout.binaries / "PalDefender"

    @property
    def config(self) -> Path:
        """The file with its settings."""
        return self.folder / "Config.json"

    @property
    def line_config(self) -> Path:
        """The file that opens its private line."""
        return self.folder / "RESTAPI" / "RESTConfig.json"

    @property
    def token_file(self) -> Path:
        """This app's own key to that line."""
        return self.folder / "RESTAPI" / "Tokens" / TOKEN_NAME

    @property
    def installed(self) -> bool:
        """Says if PalDefender is in the server folder."""
        return self.program.is_file()

    def environment(self) -> dict[str, str]:
        """What the server needs to be told to load PalDefender. On Windows that happens by itself."""
        if self.objLayout.blnWindows or not self.installed:
            return {}
        strPath = str(self.program.resolve())
        if re.search(r"[\s:]", strPath):
            raise GuardError(
                "PalDefender cannot load from a folder with a space or a colon in its name. "
                "Move the server to another folder, or remove PalDefender."
            )
        return {"LD_PRELOAD": strPath}

    def newest_log(self) -> Path | None:
        """The log PalDefender is writing now."""
        lstLogs: list[tuple[float, Path]] = []
        for pthLog in (self.folder / "Logs").glob("*.log"):
            with contextlib.suppress(OSError):
                lstLogs.append((pthLog.stat().st_mtime, pthLog))
        return max(lstLogs)[1] if lstLogs else None

    def refused(self, pthServerLog: Path | None) -> bool:
        """Says if this PalDefender wrote in the server's own log that it cannot run."""
        if pthServerLog is None or not self.installed:
            return False
        try:
            if pthServerLog.stat().st_mtime < self.program.stat().st_mtime:
                return False
            with pthServerLog.open("rb") as filLog:
                filLog.seek(max(0, pthServerLog.stat().st_size - LOG_END))
                strEnd = filLog.read().decode("utf-8", "replace")
        except OSError:
            return False
        return bool(self.value("exitServerOnStartupFailure")) and FAILED in strEnd

    def awake(self, dblStarted: float | None) -> bool:
        """Says if the server that started then has loaded PalDefender. It writes its log from the first second."""
        if dblStarted is None or not self.installed:
            return False
        pthLog = self.newest_log()
        try:
            return pthLog is not None and pthLog.stat().st_mtime >= dblStarted - 2
        except OSError:
            return False

    # Settings

    def file(self) -> dict[str, Any]:
        """Everything in Config.json, or nothing when PalDefender has not made it yet."""
        try:
            strText = self.config.read_text(encoding="utf-8-sig")
        except FileNotFoundError:
            return {}
        try:
            return lenient(strText)
        except ValueError as excError:
            raise GuardError("PalDefender's Config.json is damaged, and could not be read.") from excError

    def damaged(self) -> bool:
        """Says if PalDefender cannot read its own settings file."""
        try:
            json.loads(self.config.read_text(encoding="utf-8-sig"))
        except FileNotFoundError:
            return False
        except (OSError, ValueError):
            return True
        return False

    def settings(self) -> list[Setting]:
        """The settings this app knows, and any that a newer PalDefender added."""
        lstNew = []
        for strKey, varValue in _flat(self.file()):
            if strKey not in guardlist.BY_KEY and strKey not in guardlist.IDLE:
                objSetting = guardlist.guess(strKey, varValue)
                if objSetting is not None:
                    lstNew.append(objSetting)
        return [*guardlist.SETTINGS, *lstNew]

    def raw(self, *, blnIncludeWaiting: bool = True) -> dict[str, str]:
        """Current values, as text. Settings the file leaves out use PalDefender's own defaults."""
        dicValues = {objSetting.strKey: objSetting.strDefault for objSetting in guardlist.SETTINGS}
        dicFile = dict(_flat(self.file()))
        for objSetting in self.settings():
            if objSetting.strKey in dicFile:
                with contextlib.suppress(ValueError, TypeError):
                    dicValues[objSetting.strKey] = _to_text(objSetting, dicFile[objSetting.strKey])
        return dicValues | self.dicWaiting if blnIncludeWaiting else dicValues

    def value(self, strKey: str) -> Any:
        """One setting as PalDefender uses it now."""
        with contextlib.suppress(GuardError):
            return catalog.to_python(guardlist.BY_KEY[strKey], self.raw(blnIncludeWaiting=False)[strKey])
        return catalog.to_python(guardlist.BY_KEY[strKey], guardlist.BY_KEY[strKey].strDefault)

    def write(self, dicChanges: Mapping[str, str]) -> None:
        """Changes these settings and leaves everything else in the file as it is."""
        dicFile = self.file()
        dicByKey = {objSetting.strKey: objSetting for objSetting in self.settings()}
        for strKey, strRaw in {**self.dicWaiting, **dicChanges}.items():
            objSetting = dicByKey.get(strKey)
            if objSetting is None:
                continue
            strOuter, _, strInner = strKey.rpartition(".")
            dicTarget = dicFile.setdefault(strOuter, {}) if strOuter else dicFile
            dicTarget[strInner] = catalog.to_python(objSetting, strRaw)
        if self.config.is_file():
            for strEnding in (".previous", *([".before-repair"] if self.damaged() else [])):
                with contextlib.suppress(OSError):
                    self.config.with_name(self.config.name + strEnding).write_bytes(self.config.read_bytes())
        write_atomic(self.config, json.dumps(dicFile, indent=4, ensure_ascii=False).encode("utf-8"))
        if self._dicBefore:
            # The user changed something while the server was starting. That counts, not the older value.
            self._dicBefore |= dicChanges
        self.dicWaiting = {}
        self._store_waiting()

    def hold(self, dicChanges: Mapping[str, str]) -> None:
        """Keeps changes for the next start."""
        dicOnDisk = self.raw(blnIncludeWaiting=False)
        self.dicWaiting = {
            strKey: strRaw for strKey, strRaw in {**self.dicWaiting, **dicChanges}.items() if dicOnDisk.get(strKey) != strRaw
        }
        self._store_waiting()

    def apply_waiting(self) -> bool:
        """Writes the changes that were waiting. Says if there were any."""
        if not self.dicWaiting:
            return False
        self.write({})
        return True

    def discard_waiting(self) -> None:
        """Forgets the changes that were waiting."""
        self.dicWaiting = {}
        self._store_waiting()

    def remember(self) -> None:
        """Notes how every setting is just before the server starts."""
        self._dicBefore = {}
        with contextlib.suppress(GuardError):
            setInFile = {strKey for strKey, _ in _flat(self.file())}
            self._dicBefore = {
                strKey: strRaw for strKey, strRaw in self.raw(blnIncludeWaiting=False).items() if strKey in setInFile
            }

    def put_back(self) -> list[str]:
        """Gives the user's settings back when PalDefender set them to its own as it started.

        It does that with some settings after an update, and with a file it did not write itself.
        The answer is the names of the settings that were put back.
        """
        dicBefore, self._dicBefore = self._dicBefore, {}
        dicNow = self.raw(blnIncludeWaiting=False)
        dicLost = {
            strKey: strRaw
            for strKey, strRaw in dicBefore.items()
            if strKey in dicNow
            and strKey in guardlist.BY_KEY
            and not catalog.same(guardlist.BY_KEY[strKey], dicNow[strKey], strRaw)
        }
        if dicLost:
            self.write(dicLost)
        return [guardlist.BY_KEY[strKey].strLabel for strKey in dicLost]

    @property
    def remembers(self) -> bool:
        """Says if there is something to compare with after the start."""
        return bool(self._dicBefore)

    def _store_waiting(self) -> None:
        """Keeps the waiting changes in a file, so that closing the app does not lose them."""
        if self.dicWaiting:
            write_json(
                self._pthWaitingFile, {"server": str(self.objLayout.pthRoot), "changes": self.dicWaiting}, blnPrivate=True
            )
        else:
            with contextlib.suppress(OSError):
                self._pthWaitingFile.unlink()

    # Invited players

    @property
    def guest_file(self) -> Path:
        """The file with the players who may join when only invited players may."""
        return self.folder / "WhiteList.json"

    def guests(self) -> list[str]:
        """Everyone on PalDefender's list: player IDs, and addresses when someone put those in."""
        varFound = read_json(self.guest_file)
        lstFound = varFound if isinstance(varFound, list) else []
        return [strEntry.strip() for strEntry in lstFound if isinstance(strEntry, str) and strEntry.strip()]

    def set_guests(self, setAdd: Iterable[str], setDrop: Iterable[str] = ()) -> bool:
        """Adds and removes players, and leaves every other entry alone. Says if anything changed."""
        lstBefore = self.guests()
        setLeaving = set(setDrop)
        lstAfter = [strEntry for strEntry in dict.fromkeys([*lstBefore, *setAdd]) if strEntry not in setLeaving]
        if lstAfter == lstBefore:
            return False
        write_json(self.guest_file, lstAfter)
        return True

    # The private line

    def open_line(self) -> None:
        """Lets this app talk to PalDefender. It works after the next start of the server."""
        varFound = read_json(self.line_config)
        dicLine = varFound if isinstance(varFound, dict) else {}
        if dicLine.get("Enabled") is not True:
            write_json(self.line_config, {**dicLine, "Enabled": True, "Port": self.line_port()})
        if not self._token():
            strLetters = string.ascii_letters + string.digits
            strToken = "".join(secrets.choice(strLetters) for _ in range(64))
            dicToken = {"Name": "xKiller Server Manager", "Token": strToken, "Permissions": list(PERMISSIONS)}
            write_json(self.token_file, dicToken, blnPrivate=True)

    def close_line(self) -> None:
        """Takes this app's key away again. Other programs keep theirs."""
        self.token_file.unlink(missing_ok=True)

    def move_line(self, intPort: int) -> None:
        """Gives the line another port, for a copy of the server that runs beside the real one."""
        varFound = read_json(self.line_config)
        if isinstance(varFound, dict):
            write_json(self.line_config, {**varFound, "Port": intPort})

    def line_port(self) -> int:
        """The port of the private line."""
        varFound = read_json(self.line_config)
        varPort = varFound.get("Port") if isinstance(varFound, dict) else None
        return varPort if isinstance(varPort, int) and 0 < varPort < 65536 else PORT

    def line_open(self) -> bool:
        """Says if the line is set up. It may still wait for a restart."""
        varFound = read_json(self.line_config)
        return isinstance(varFound, dict) and varFound.get("Enabled") is True and bool(self._token())

    def _token(self) -> str:
        """This app's key, straight from its file, so that there is never a second copy."""
        varFound = read_json(self.token_file)
        return str(varFound.get("Token") or "") if isinstance(varFound, dict) else ""

    def client(self) -> GuardClient:
        """The line to PalDefender."""
        if not self.line_open():
            raise GuardError("This app cannot talk to PalDefender yet. Turn that on at the PalDefender page.")
        return GuardClient(self.line_port(), self._token())


def _to_text(objSetting: Setting, varValue: Any) -> str:
    """A value from Config.json as the text the settings pages work with, without judging it."""
    if objSetting.enmType is Type.BOOL and isinstance(varValue, bool):
        return str(varValue)
    if objSetting.enmType in (Type.INT, Type.RATE) and isinstance(varValue, (int, float)) and not isinstance(varValue, bool):
        return str(varValue)
    if objSetting.enmType in (Type.WORDS, Type.LINES) and isinstance(varValue, (str, list)):
        return json.dumps(varValue, ensure_ascii=False)
    if isinstance(varValue, str):
        return catalog.to_raw(objSetting, varValue)
    raise ValueError("another kind of value than expected")


class GuardClient:
    """Talks to PalDefender on this computer."""

    def __init__(self, intPort: int, strToken: str, *, dblTimeout: float = 8.0) -> None:
        """Remembers how to reach PalDefender."""
        self._intPort, self._strToken, self._dblTimeout = intPort, strToken, dblTimeout

    def _ask(self, strMethod: str, strPath: str, dicBody: Mapping[str, Any] | None = None) -> dict[str, Any]:
        """Sends one request and turns every failure into plain words."""
        objConnection = http.client.HTTPConnection("127.0.0.1", self._intPort, timeout=self._dblTimeout)
        dicHeaders = {"Authorization": f"Bearer {self._strToken}", "Accept": "application/json"}
        bytBody = b""
        if strMethod == "POST":
            bytBody = json.dumps(dicBody or {}, ensure_ascii=False).encode("utf-8")
            dicHeaders["Content-Type"] = "application/json"
        try:
            objConnection.request(strMethod, f"/v1/pdapi/{strPath}", body=bytBody or None, headers=dicHeaders)
            objResponse = objConnection.getresponse()
            bytData, intStatus = objResponse.read(4 * 1024 * 1024), objResponse.status
        except (OSError, http.client.HTTPException) as excError:
            raise GuardError("PalDefender does not answer. It does once the server has restarted.") from excError
        finally:
            objConnection.close()
        try:
            varValue = json.loads(bytData.decode("utf-8", errors="replace") or "{}")
        except ValueError:
            varValue = {}
        dicAnswer = varValue if isinstance(varValue, dict) else {}
        if intStatus != 200:
            varError = dicAnswer.get("Error")
            strWhy = str(varError.get("Message") or "") if isinstance(varError, dict) else ""
            if not strWhy and isinstance(varError, dict):
                # What could not be given is listed by its kind, with a few words for each.
                lstWhy = [str(varOne) for varPart in varError.values() if isinstance(varPart, list) for varOne in varPart]
                strWhy = " ".join(lstWhy[:3])[:300]
            raise GuardError(f"PalDefender refused that ({intStatus}). {strWhy}".strip())
        return dicAnswer

    def version(self) -> str:
        """The version that is running."""
        varFound = self._ask("GET", "version").get("Version")
        return str(varFound.get("Version") or "") if isinstance(varFound, dict) else ""

    def reload(self) -> None:
        """Lets PalDefender read its settings again."""
        self._ask("POST", "ReloadConfig")

    def whisper(self, strUserId: str, strMessage: str) -> None:
        """Says something to one player only."""
        self._ask("POST", "SendPlayerMessage", {"SendType": "PlayerChat", "UserID": strUserId, "Message": strMessage})

    def alert(self, strMessage: str) -> None:
        """Shows a message to everyone, large on the screen."""
        self._ask("POST", "Alert", {"Message": strMessage})

    def give_items(self, strUserId: str, dicItems: Mapping[str, int]) -> None:
        """Puts items in a player's bag."""
        lstItems = [{"ItemID": strItem, "Count": intCount} for strItem, intCount in dicItems.items()]
        self._ask("POST", f"give/items/{quote(strUserId, safe='')}", {"Items": lstItems})

    def give_pals(self, strUserId: str, lstPals: Sequence[tuple[str, int]]) -> None:
        """Puts Pals in a player's team or Palbox, each with its level."""
        lstBody = [{"PalID": strPal, "Level": intLevel} for strPal, intLevel in lstPals]
        self._ask("POST", f"give/pals/{quote(strUserId, safe='')}", {"Pals": lstBody})

    def give_progress(self, strUserId: str, dicAmounts: Mapping[str, int]) -> None:
        """Gives experience or technology points."""
        self._ask("POST", f"give/progression/{quote(strUserId, safe='')}", dict(dicAmounts))

    def unban(self, strUserId: str) -> None:
        """Takes a player off PalDefender's own ban list."""
        self._ask("POST", f"unban/{quote(strUserId, safe='')}")
