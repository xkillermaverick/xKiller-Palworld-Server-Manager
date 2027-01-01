"""Reads the settings from their file, forgives mistakes in it, and writes them back."""

from __future__ import annotations

import logging
import shutil
import types
import typing
from dataclasses import fields, is_dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Union, get_args, get_origin, get_type_hints

from .. import installed, settingnames
from ..files import plain_name, read_json, write_json
from .app import SETTINGS_VERSION, AppSettings
from .limits import CHOICES, LIMITS

logApp = logging.getLogger(__name__)

_TRUE = {"true", "1", "yes", "on"}
_FALSE = {"false", "0", "no", "off", ""}


def to_bool(varValue: Any) -> bool:
    """Understand saved switches written as text, so 'off' really means off."""
    if isinstance(varValue, str):
        strText = varValue.strip().lower()
        if strText in _TRUE:
            return True
        if strText in _FALSE:
            return False
        raise ValueError(f"{varValue!r} is not on or off")
    return bool(varValue)


def _coerce(varKind: Any, varValue: Any) -> Any:
    """Turns a value from the file into the kind this setting needs, or refuses it."""
    varOrigin = get_origin(varKind)
    if varOrigin in (Union, types.UnionType):
        for varOption in get_args(varKind):
            if varOption is not type(None):
                return None if varValue is None else _coerce(varOption, varValue)
    if varOrigin is list:
        if not isinstance(varValue, list):
            raise ValueError("expected a list")
        (varInner,) = get_args(varKind)
        return [_coerce(varInner, varItem) for varItem in varValue]
    if varOrigin is dict:
        if not isinstance(varValue, dict):
            raise ValueError("expected a group of values")
        _, varInner = get_args(varKind)
        return {str(strKey): _coerce(varInner, varItem) for strKey, varItem in varValue.items()}
    if is_dataclass(varKind):
        if not isinstance(varValue, dict):
            raise ValueError("expected a group of values")
        return from_dict(typing.cast(type, varKind), varValue)
    if varKind is bool:
        return to_bool(varValue)
    if varKind in (int, float):
        if isinstance(varValue, bool):
            raise ValueError("expected a number")
        dblNumber = float(varValue)
        if dblNumber != dblNumber or dblNumber in (float("inf"), float("-inf")):
            raise ValueError("expected a real number")
        return int(dblNumber) if varKind is int else dblNumber
    if varKind is str:
        if not isinstance(varValue, (str, int, float)):
            raise ValueError("expected text")
        return str(varValue)
    return varValue


def from_dict[T](cls: type[T], varRaw: Any) -> T:
    """Build settings from saved data, keeping the default for anything unusable."""
    objResult = cls()
    if not isinstance(varRaw, dict):
        return objResult
    dicHints = get_type_hints(cls)
    for objItem in fields(typing.cast(Any, cls)):
        strSaved = plain_name(objItem.name)
        if strSaved not in varRaw:
            continue
        varKind = dicHints[objItem.name]
        if is_dataclass(varKind):
            setattr(objResult, objItem.name, from_dict(typing.cast(type, varKind), varRaw[strSaved]))
            continue
        try:
            varValue = _coerce(varKind, varRaw[strSaved])
        except (TypeError, ValueError, OverflowError):
            logApp.warning("Ignored an unusable saved value for %s.%s", cls.__name__, objItem.name)
            continue
        tupLimits = LIMITS.get((cls, objItem.name))
        if tupLimits:
            varValue = varKind(min(max(varValue, tupLimits[0]), tupLimits[1]))
        tupChoices = CHOICES.get((cls, objItem.name))
        if tupChoices and varValue not in tupChoices:
            continue
        setattr(objResult, objItem.name, varValue)
    return objResult


def to_dict(varValue: Any) -> Any:
    """Turn settings into plain values to save, under names without the prefix."""
    if is_dataclass(varValue) and not isinstance(varValue, type):
        return {plain_name(objItem.name): to_dict(getattr(varValue, objItem.name)) for objItem in fields(varValue)}
    if isinstance(varValue, list):
        return [to_dict(varItem) for varItem in varValue]
    if isinstance(varValue, dict):
        return {strKey: to_dict(varItem) for strKey, varItem in varValue.items()}
    return varValue


class SettingsStore:
    """Loads once, saves on request, and keeps the last good copy."""

    def __init__(self, pthLocation: Path) -> None:
        """Reads the settings, or starts with the usual ones."""
        self.pthLocation = pthLocation
        self.blnFirstRun = False
        self.blnRecovered = False
        self.objValue = self._load()
        self._dicSaved = to_dict(self.objValue)

    @property
    def _spare(self) -> Path:
        """The copy of the settings from one change earlier."""
        return self.pthLocation.with_suffix(".previous.json")

    def _load(self) -> AppSettings:
        """Reads the file. A damaged one is set aside and the earlier copy is used."""
        varRaw = read_json(self.pthLocation)
        if varRaw is None:
            if self.pthLocation.exists():
                self.blnRecovered = True
                strStamp = datetime.now().strftime("%Y%m%d-%H%M%S")
                try:
                    shutil.copy2(self.pthLocation, self.pthLocation.with_name(f"settings.damaged-{strStamp}.json"))
                except OSError:
                    logApp.warning("Could not set the damaged settings file aside", exc_info=True)
            varRaw = read_json(self._spare)
            if varRaw is None:
                self.blnFirstRun = not self.blnRecovered
                return from_dict(AppSettings, installed.defaults())
            self.blnRecovered = True
        objSettings = from_dict(AppSettings, varRaw)
        objSettings.intVersion = SETTINGS_VERSION
        # Before 2.9.0 the address led to the control panel. Whoever used it that way finds it as it was.
        if objSettings.dicFeatures.get("site") and "website" not in varRaw.get("site", {}):
            objSettings.objSite.blnWebsite = False
        return objSettings

    def save(self) -> None:
        """Writes the settings and keeps the earlier copy."""
        if self.pthLocation.exists() and read_json(self.pthLocation) is not None:
            try:
                shutil.copy2(self.pthLocation, self._spare)
            except OSError:
                logApp.warning("Could not keep the previous settings", exc_info=True)
        self._dicSaved = to_dict(self.objValue)
        write_json(self.pthLocation, self._dicSaved)

    def changes(self) -> list[tuple[str, str]]:
        """What is different from the last time it was saved, in words for the event log."""
        return _differences("", self._dicSaved, to_dict(self.objValue))


# Kept by the app for itself, so a change there was not made by anybody.
_OWN = (
    *("version", "access.", "remote.", "use.", "interface.read_at", "timed_bans", "bot.panel"),
    # The list of people writes its own events, with names in them.
    *("bot.role", "telegram.people", "telegram.names", "chat.people", "chat.names"),
)


def _differences(strPath: str, varOld: Any, varNew: Any) -> list[tuple[str, str]]:
    """Goes through two sets of saved values side by side."""
    if strPath.startswith(_OWN) or varOld == varNew:
        return []
    if isinstance(varNew, dict) and isinstance(varOld, dict):
        return [
            tupItem
            for strKey in {**varOld, **varNew}
            for tupItem in _differences(f"{strPath}.{strKey}" if strPath else strKey, varOld.get(strKey), varNew.get(strKey))
        ]
    strOld, strNew = (settingnames.value_of(strPath, varOne) for varOne in (varOld, varNew))
    return [(_name_of(strPath), f"{strOld} → {strNew}"[:300])]


def _name_of(strPath: str) -> str:
    """A setting the way the event log names it. A feature has a name that people know."""
    from ..features import BY_ID

    strGroup, _, strId = strPath.partition(".")
    if strGroup == "features" and strId in BY_ID:
        return f"Feature: {BY_ID[strId].strTitle}"
    return settingnames.name_of(strPath)
