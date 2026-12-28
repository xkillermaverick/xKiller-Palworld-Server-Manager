"""World settings that are only borrowed: for a theme day, or for an event that ends by itself.

There is one place for all of them, because two can be on at the same time. The normal settings are kept once, and
whatever is borrowed lies on top of them in order. The last one wins, and when it goes, the one below shows again.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from . import catalog
from .files import from_row, read_json, to_row, write_json

if TYPE_CHECKING:
    from .engine import Engine

THEME = "theme"  # The layer of the theme days.


@dataclass(slots=True)
class Layer:
    """One set of borrowed settings, and what the user calls it."""

    strName: str = ""
    dicValues: dict[str, str] = field(default_factory=dict)


def _same(strKey: str, strLeft: str, strRight: str) -> bool:
    """Says if two values of a setting mean the same."""
    objSetting = catalog.BY_KEY.get(strKey)
    return catalog.same(objSetting, strLeft, strRight) if objSetting is not None else strLeft == strRight


class Layers:
    """Lends world settings and puts the normal ones back."""

    def __init__(self, objEngine: Engine) -> None:
        """Reads what is borrowed right now."""
        self._objEngine = objEngine
        self._pthFile = objEngine.objPaths.pthRoot / "borrowed.json"
        self._dicNormal: dict[str, str] = {}
        self._dicLayers: dict[str, Layer] = {}
        varSaved = read_json(self._pthFile)
        if isinstance(varSaved, dict):
            self._dicNormal = _texts(varSaved.get("normal"))
            for strId, varRow in dict(varSaved.get("layers") or {}).items():
                try:
                    self._dicLayers[str(strId)] = from_row(Layer, varRow)
                except TypeError:
                    continue
        self._take_over()

    def _take_over(self) -> None:
        """Before 3.2.0 only theme days borrowed settings, and they kept a file of their own."""
        pthOld = self._objEngine.objPaths.pthRoot / "theme-day.json"
        varOld = read_json(pthOld)
        if not isinstance(varOld, dict) or self._objEngine.objWorld is None:
            return
        if (strName := str(varOld.get("theme") or "")) and THEME not in self._dicLayers:
            dicBefore, dicNow = _texts(varOld.get("before")), self._objEngine.objWorld.raw()
            self._dicNormal = dicBefore | self._dicNormal
            self._dicLayers[THEME] = Layer(strName, {strKey: dicNow[strKey] for strKey in dicBefore if strKey in dicNow})
            self._save()
        pthOld.unlink(missing_ok=True)

    def name(self, strId: str) -> str:
        """What is borrowed under this ID, or nothing."""
        return self._dicLayers[strId].strName if strId in self._dicLayers else ""

    def ids(self) -> list[str]:
        """Everything that is borrowed, the oldest first."""
        return list(self._dicLayers)

    def put(self, strId: str, strName: str, dicValues: Mapping[str, str]) -> bool:
        """Lays settings on top. False means that they wait for the next start of the server.

        Raises Busy while the server starts or stops. Nothing is changed then.
        """
        dicOthers = {strOther: objLayer for strOther, objLayer in self._dicLayers.items() if strOther != strId}
        return self._change({**dicOthers, strId: Layer(strName, dict(dicValues))}, strId)

    def take(self, strId: str) -> bool:
        """Takes borrowed settings away again. The answer means the same as for put."""
        if strId not in self._dicLayers:
            return True
        return self._change({strOther: objLayer for strOther, objLayer in self._dicLayers.items() if strOther != strId})

    def _change(self, dicWanted: dict[str, Layer], strNew: str = "") -> bool:
        """Works out what has to change in the world settings, changes it, and remembers the rest."""
        objWorld = self._objEngine.need_server()[2]
        dicNow, dicLent = objWorld.raw(), _merged(self._dicLayers)
        dicNormal = dict(self._dicNormal)
        # What the user changed in the meantime is the new normal, and it stays.
        setTouched = {strKey for strKey, strValue in dicLent.items() if not _same(strKey, dicNow.get(strKey, ""), strValue)}
        for strKey in setTouched:
            dicNormal[strKey] = dicNow.get(strKey, "")
        dicLayers = {
            strId: Layer(
                objLayer.strName,
                {
                    strKey: strValue
                    for strKey, strValue in objLayer.dicValues.items()
                    if strKey in dicNow and (strId == strNew or strKey not in setTouched)
                },
            )
            for strId, objLayer in dicWanted.items()
        }
        dicMerged = _merged(dicLayers)
        for strKey in dicMerged:
            dicNormal.setdefault(strKey, dicNow[strKey])
        dicAfter = {strKey: dicMerged.get(strKey, dicNormal.get(strKey, "")) for strKey in {**dicLent, **dicMerged}}
        dicChanges = {
            strKey: strValue for strKey, strValue in dicAfter.items() if not _same(strKey, dicNow.get(strKey, ""), strValue)
        }
        blnNow = self._objEngine.change_world_settings(dicChanges) if dicChanges else True
        self._dicLayers = dicLayers
        self._dicNormal = {strKey: strValue for strKey, strValue in dicNormal.items() if strKey in dicMerged}
        self._save()
        return blnNow

    def _save(self) -> None:
        """Writes down what is borrowed. Without anything there is no file."""
        if not self._dicLayers:
            self._pthFile.unlink(missing_ok=True)
            return
        dicRows = {strId: to_row(objLayer) for strId, objLayer in self._dicLayers.items()}
        write_json(self._pthFile, {"normal": self._dicNormal, "layers": dicRows})


def _merged(dicLayers: Mapping[str, Layer]) -> dict[str, str]:
    """What all layers together say. The last one wins."""
    dicResult: dict[str, str] = {}
    for objLayer in dicLayers.values():
        dicResult |= objLayer.dicValues
    return dicResult


def _texts(varValue: Any) -> dict[str, str]:
    """A saved group of values, or an empty one when it is damaged."""
    return {str(strKey): str(varItem) for strKey, varItem in varValue.items()} if isinstance(varValue, dict) else {}
