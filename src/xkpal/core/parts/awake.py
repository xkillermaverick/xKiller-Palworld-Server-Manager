"""Keeps this computer from going to sleep while there is a server to look after."""

from __future__ import annotations

from ..engine import Engine, Link
from ..features import BaseRuntime
from ..power import Awake


class StayAwake(BaseRuntime):
    """Asks the system to stay awake, but only as long as it matters."""

    def __init__(self, objEngine: Engine) -> None:
        """Starts without asking for anything."""
        super().__init__(objEngine)
        self.objAwake = Awake("Looks after a Palworld server")
        self._blnRefused = False

    @property
    def needed(self) -> bool:
        """A server runs here, waits for players to wake it, or is looked after on another computer."""
        objSnapshot = self.objEngine.objSnapshot
        objSleep = self.objEngine.objFeatures.get("sleep")
        blnWaiting = objSleep is not None and objSleep.blnAsleep
        blnElsewhere = self.objEngine.distant and objSnapshot.enmLink is Link.READY
        return blnWaiting or blnElsewhere or objSnapshot.dblStartedAt is not None

    def tick(self, dblNow: float) -> None:
        """Begins or ends when the server does."""
        if not self.needed:
            self.objAwake.let_go()
        elif not self.objAwake.held and not self._blnRefused and not self.objAwake.hold():
            self._blnRefused = True
            self.objEngine.report_problem(
                "This computer may go to sleep", "The system did not let the app keep it awake. Change its sleep settings."
            )

    def stop(self) -> None:
        """Lets the computer sleep again."""
        self.objAwake.let_go()


create = StayAwake
