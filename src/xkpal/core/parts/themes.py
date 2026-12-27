"""Different world settings on chosen days, put back the day after. Takes effect at the next restart."""

from __future__ import annotations

from datetime import datetime

from .. import catalog, presets
from ..engine import PROBLEMS, Busy, Engine
from ..events import Kind
from ..features import BaseRuntime
from ..files import read_json, write_json
from ..settings import WEEKDAYS


class Themes(BaseRuntime):
    """Uses another preset on chosen days and puts the normal settings back afterwards."""

    def __init__(self, objEngine: Engine) -> None:
        """Reads which theme is on and what was there before it."""
        super().__init__(objEngine)
        self._pthFile = objEngine.objPaths.pthRoot / "theme-day.json"
        dicSaved = read_json(self._pthFile)
        dicSaved = dicSaved if isinstance(dicSaved, dict) else {}
        self.strCurrent = str(dicSaved.get("theme") or "")
        self._dicBefore: dict[str, str] = dict(dicSaved.get("before") or {})

    def tick(self, dblNow: float) -> None:
        """Switches when the day asks for another theme."""
        if self.objEngine.objWorld is None or self.objEngine.busy:
            return
        strToday = WEEKDAYS[datetime.fromtimestamp(dblNow).weekday()]
        strWanted = self.objEngine.settings.dicThemes.get(strToday, "")
        if strWanted != self.strCurrent:
            self._switch(strWanted)

    def _switch(self, strName: str) -> None:
        """Switches to a theme, or back to normal when there is no name."""
        objEngine = self.objEngine
        assert objEngine.objWorld is not None
        dicValues: dict[str, str] = {}
        if strName:
            lstFound = [
                objItem
                for objItem in (*presets.BUILT_IN, *presets.saved(objEngine.objPaths.presets))
                if objItem.strName == strName
            ]
            if not lstFound:
                objEngine.report_problem("Theme day skipped", f"There is no preset called {strName}.")
            else:
                dicValues = dict(lstFound[0].dicValues)
        dicNormal = {**objEngine.objWorld.raw(), **self._dicBefore}
        dicBefore = {
            strKey: dicNormal[strKey]
            for strKey, strValue in dicValues.items()
            if strKey in dicNormal and not catalog.same(catalog.BY_KEY[strKey], dicNormal[strKey], strValue)
        }
        try:
            dicChanges = {**self._dicBefore, **{strKey: dicValues[strKey] for strKey in dicBefore}}
            blnNow = objEngine.change_world_settings(dicChanges) if dicChanges else True
        except (Busy, *PROBLEMS):
            return
        self.strCurrent, self._dicBefore = strName, dicBefore
        write_json(self._pthFile, {"theme": strName, "before": dicBefore})
        if dicChanges:
            strTitle = f"Theme day: {strName}" if strName else "Theme day over"
            objEngine.announce_event(Kind.NOTE, strTitle, "" if blnNow else "The settings change at the next restart.")

    def stop(self) -> None:
        """Goes back to normal when the feature is switched off."""
        # Turned off, not just closing the app.
        if self.strCurrent and not self.objEngine.settings.dicFeatures.get("theme_days"):
            self._switch("")


def create(objEngine: Engine) -> Themes:
    """Makes this feature for the engine."""
    return Themes(objEngine)
