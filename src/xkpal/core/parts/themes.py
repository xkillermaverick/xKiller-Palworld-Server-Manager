"""Different world settings on chosen days, put back the day after. Takes effect at the next restart."""

from __future__ import annotations

from datetime import datetime

from .. import presets
from ..engine import PROBLEMS, Busy, Engine
from ..events import Kind
from ..features import BaseRuntime
from ..layers import THEME
from ..settings import WEEKDAYS


class Themes(BaseRuntime):
    """Uses another preset on chosen days and puts the normal settings back afterwards."""

    def __init__(self, objEngine: Engine) -> None:
        """Nothing was skipped yet."""
        super().__init__(objEngine)
        self._strMissing = ""

    def tick(self, dblNow: float) -> None:
        """Switches when the day asks for another theme."""
        if self.objEngine.objWorld is None or self.objEngine.busy:
            return
        strToday = WEEKDAYS[datetime.fromtimestamp(dblNow).weekday()]
        strWanted = self.objEngine.settings.dicThemes.get(strToday, "")
        if strWanted not in (self.objEngine.objLayers.name(THEME), self._strMissing or None):
            self._switch(strWanted)

    def _switch(self, strName: str) -> None:
        """Switches to a theme, or back to normal when there is no name."""
        objEngine = self.objEngine
        objPreset = presets.named(objEngine.objPaths.presets, strName) if strName else None
        try:
            if objPreset is not None:
                blnNow, strTitle = objEngine.objLayers.put(THEME, strName, objPreset.dicValues), f"Theme day: {strName}"
            else:
                blnWas = bool(objEngine.objLayers.name(THEME))
                blnNow, strTitle = objEngine.objLayers.take(THEME), "Theme day over" if blnWas else ""
        except (Busy, *PROBLEMS):
            return
        self._strMissing = strName if objPreset is None else ""
        if self._strMissing:
            objEngine.report_problem("Theme day skipped", f"There is no preset called {strName}.")
        if strTitle:
            objEngine.announce_event(Kind.NOTE, strTitle, "" if blnNow else "The settings change at the next restart.")

    def stop(self) -> None:
        """Goes back to normal when the feature is switched off."""
        # Turned off, not just closing the app.
        if self.objEngine.objLayers.name(THEME) and not self.objEngine.objFeatures.is_on("theme_days"):
            self._switch("")


def create(objEngine: Engine) -> Themes:
    """Makes this feature for the engine."""
    return Themes(objEngine)
