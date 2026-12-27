"""Keeps the server to invited players by removing anyone else who joins."""

from __future__ import annotations

from ..engine import Engine, Link
from ..events import Kind
from ..features import BaseRuntime
from ..rest import RestError

AGAIN = 20


class Guests(BaseRuntime):
    """Lets only the players on the list stay."""

    def __init__(self, objEngine: Engine) -> None:
        """Starts without anyone removed."""
        super().__init__(objEngine)
        self._dicRemoved: dict[str, float] = {}
        self._setAnnounced: set[str] = set()

    def start(self) -> None:
        """Asks the engine to keep the player list up to date."""
        self.objEngine.watch_players("guests", True)

    def stop(self) -> None:
        """The player list is no longer needed for this."""
        self.objEngine.watch_players("guests", False)

    def tick(self, dblNow: float) -> None:
        """Removes players who are not on the list."""
        objSnapshot = self.objEngine.objSnapshot
        objOptions = self.objEngine.settings.objGuests
        # An empty list would remove everyone, including the owner, so it does nothing.
        if objSnapshot.enmLink is not Link.READY or not objSnapshot.tupPlayers or not objOptions.dicAllowed:
            return
        for objPlayer in objSnapshot.tupPlayers:
            if not objPlayer.strUserId or objPlayer.strUserId in objOptions.dicAllowed:
                continue
            if dblNow - self._dicRemoved.get(objPlayer.strUserId, 0) < AGAIN:
                continue
            try:
                self.objEngine.client().kick(objPlayer.strUserId, objOptions.strMessage)
            except RestError:
                continue
            if len(self._dicRemoved) > 500:
                self._dicRemoved.clear()
            self._dicRemoved[objPlayer.strUserId] = dblNow
            if objPlayer.strUserId not in self._setAnnounced and len(self._setAnnounced) < 500:
                self._setAnnounced.add(objPlayer.strUserId)
                self.objEngine.announce_event(
                    Kind.PLAYER_MODERATED, f"{objPlayer.strName} is not on your list", objPlayer.strUserId
                )


def create(objEngine: Engine) -> Guests:
    """Makes this feature for the engine."""
    return Guests(objEngine)
