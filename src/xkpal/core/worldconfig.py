"""The server's world settings, including changes waiting for the next start."""

from __future__ import annotations

import contextlib
import secrets
import string
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from . import catalog, ini
from .files import read_json, write_json
from .layout import ServerLayout


@dataclass(frozen=True, slots=True)
class Connection:
    """What is needed to talk to the server."""

    blnEnabled: bool
    intPort: int
    strPassword: str

    @property
    def usable(self) -> bool:
        """Says if the server can be talked to at all."""
        return self.blnEnabled and bool(self.strPassword)


def make_password(intLength: int = 20) -> str:
    """Makes a password that cannot be guessed."""
    strLetters = string.ascii_letters + string.digits
    return "".join(secrets.choice(strLetters) for _ in range(intLength))


def _held(strKey: str, strValue: str) -> str:
    """A text in its quotation marks. Without them, the game ignores every setting in the file after the first space."""
    objSetting = catalog.BY_KEY.get(strKey)
    if (
        objSetting is None
        or objSetting.enmType not in (catalog.Type.TEXT, catalog.Type.SECRET)
        or strValue.strip().startswith('"')
    ):
        return strValue
    return ini.quote(strValue)


class WorldConfig:
    """The server reads this file once at start and writes its old values back when it closes.

    Changes made while it runs would be lost, so they are kept aside and applied while it is down.
    """

    def __init__(self, objLayout: ServerLayout, pthWaitingFile: Path) -> None:
        """Looks after PalWorldSettings.ini and the changes that wait for the server to stop."""
        self.objLayout = objLayout
        self._pthWaitingFile = pthWaitingFile
        varStored = read_json(pthWaitingFile)
        self.dicWaiting: dict[str, str] = {}
        # Set when the waiting values are the whole file, because the one on disk is damaged or has wrong names.
        self.blnWhole = False
        if isinstance(varStored, dict) and varStored.get("server") == str(objLayout.pthRoot):
            varChanges = varStored.get("changes")
            if isinstance(varChanges, dict):
                self.dicWaiting = {str(strKey): str(varValue) for strKey, varValue in varChanges.items()}
                self.blnWhole = varStored.get("whole") is True
        self._tupCache: tuple[tuple[int, int], Connection] | None = None
        # Hears of every change that is made here, for a program that has settings of its own.
        self.fncChanged: Callable[[Mapping[str, str]], None] = lambda _dicChanges: None

    def raw(self, *, blnIncludeWaiting: bool = True) -> dict[str, str]:
        """Current values. Settings the file leaves out use the server's own defaults."""
        dicValues = {objSetting.strKey: objSetting.strDefault for objSetting in catalog.SETTINGS}
        dicValues |= self.defaults()
        if blnIncludeWaiting and self.blnWhole:
            return dicValues | self.dicWaiting
        dicValues |= self.found().dicValues
        return dicValues | self.dicWaiting if blnIncludeWaiting else dicValues

    def defaults(self) -> dict[str, str]:
        """What the installed version of the server ships with. Newer settings appear here first."""
        try:
            return ini.load(self.objLayout.default_world_settings)
        except (ini.IniError, OSError):
            return {}

    def settings(self) -> list[catalog.Setting]:
        """What the installed version of the server understands, and what it has that this app does not know yet.

        An older version has no use for a newer setting. What stands in the file is always shown, whoever wrote it.
        """
        dicUsual = self.defaults()
        setThere = {*dicUsual, *self.found().dicValues, *self.dicWaiting}
        # An example file that lists only a few settings is not a list of all of them.
        blnWhole = len(dicUsual) >= len(catalog.SETTINGS) // 2
        lstKnown = [objOne for objOne in catalog.SETTINGS if not blnWhole or objOne.strKey in setThere]
        return [*lstKnown, *catalog.unknown(self.raw())]

    def found(self) -> ini.Rescue:
        """What the file itself says, even when the server would not be able to read it."""
        try:
            strText, _ = ini.read_text(self.objLayout.world_settings)
        except FileNotFoundError:
            return ini.Rescue()
        return ini.understand(strText, {*catalog.BY_KEY, *self.defaults()})

    def replace_all(self, dicValues: Mapping[str, str], *, blnNow: bool) -> None:
        """Make the file hold exactly these values. The old file is kept beside it."""
        self.dicWaiting, self.blnWhole = dict(dicValues), True
        if blnNow:
            self.write({})
        else:
            self._store_waiting()

    def connection(self) -> Connection:
        """How to reach the server. The file is only read again when it changed."""
        pthLocation = self.objLayout.world_settings
        try:
            objDetails = pthLocation.stat()
        except OSError:
            return Connection(False, 8212, "")
        tupStamp = (objDetails.st_mtime_ns, objDetails.st_size)
        if self._tupCache is None or self._tupCache[0] != tupStamp:
            # Read as the server reads it: a damaged file means the server runs without a connection.
            try:
                dicValues = ini.load(pthLocation)
            except (ini.IniError, OSError):
                dicValues = {}
            dicByKey = catalog.BY_KEY
            varPort = catalog.to_python(dicByKey["RESTAPIPort"], dicValues.get("RESTAPIPort", "8212"))
            self._tupCache = (
                tupStamp,
                Connection(
                    dicValues.get("RESTAPIEnabled", "").strip().lower() == "true",
                    int(varPort),  # type: ignore[arg-type]
                    ini.unquote(dicValues.get("AdminPassword", "")),
                ),
            )
        return self._tupCache[1]

    def connection_changes(self) -> dict[str, str]:
        """What must change so the app can talk to the server."""
        dicValues = self.raw()
        dicChanges: dict[str, str] = {}
        if dicValues.get("RESTAPIEnabled", "").strip().lower() != "true":
            dicChanges["RESTAPIEnabled"] = "True"
        if not ini.unquote(dicValues.get("AdminPassword", "")):
            dicChanges["AdminPassword"] = ini.quote(make_password())
        return dicChanges

    def hold(self, dicChanges: Mapping[str, str]) -> None:
        """Keep changes for the next start."""
        self.fncChanged(dicChanges)
        self.dicWaiting.update(dicChanges)
        if self.blnWhole:
            self._store_waiting()
            return
        dicOnDisk = self.raw(blnIncludeWaiting=False)
        self.dicWaiting = {
            strKey: strValue for strKey, strValue in self.dicWaiting.items() if dicOnDisk.get(strKey) != strValue
        }
        self._store_waiting()

    def write(self, dicChanges: Mapping[str, str]) -> None:
        """Write now. Only call this while the server is stopped."""
        self.fncChanged(dicChanges)
        pthLocation = self.objLayout.world_settings
        objFound = self.found()
        dicCurrent = {} if self.blnWhole else objFound.dicValues or self.defaults()
        dicMerged = {
            strKey: _held(strKey, strValue) for strKey, strValue in {**dicCurrent, **self.dicWaiting, **dicChanges}.items()
        }
        if pthLocation.is_file():
            for strEnding in (".previous", *([".before-repair"] if objFound.lstDamage or self.blnWhole else [])):
                with contextlib.suppress(OSError):
                    pthLocation.with_name(pthLocation.name + strEnding).write_bytes(pthLocation.read_bytes())
        ini.save(pthLocation, dicMerged)
        self.dicWaiting, self.blnWhole = {}, False
        self._store_waiting()

    def pending(self) -> list[str]:
        """The settings that will be different after the next start."""
        if not self.blnWhole:
            return list(self.dicWaiting)
        dicNow = self.found().dicValues
        lstChanged = [
            strKey for strKey in {**dicNow, **self.dicWaiting} if dicNow.get(strKey) != self.dicWaiting.get(strKey)
        ]
        return lstChanged or ["The settings file"]

    def apply_waiting(self) -> bool:
        """Writes the changes that were waiting. Says if there were any."""
        if not self.dicWaiting:
            return False
        self.write({})
        return True

    def discard_waiting(self) -> None:
        """Forgets the changes that were waiting."""
        self.dicWaiting, self.blnWhole = {}, False
        self._store_waiting()

    def _store_waiting(self) -> None:
        """Keeps the waiting changes in a file, so that closing the app does not lose them."""
        if self.dicWaiting:
            dicStored = {"server": str(self.objLayout.pthRoot), "changes": self.dicWaiting, "whole": self.blnWhole}
            write_json(self._pthWaitingFile, dicStored, blnPrivate=True)
        else:
            with contextlib.suppress(OSError):
                self._pthWaitingFile.unlink()

    def world_overrides(self, pthWorld: Path) -> bool:
        """Worlds moved from co-op can carry their own settings, which win over this file."""
        return (pthWorld / "WorldOption.sav").is_file()
