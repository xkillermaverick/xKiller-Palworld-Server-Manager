"""Keeps a small record of who has played, and announces joins and leaves."""

from __future__ import annotations

import time
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .. import busyhours, chat, text
from ..engine import Engine, Link
from ..events import Kind
from ..features import BaseRuntime
from ..files import from_row, read_json, to_row, write_json
from ..rest import Player
from ..sheet import moment, write_sheet

LIMIT = 5000
SAVE_EVERY = 300
# What is worth telling the others: every tenth level, and so many hours on this server.
LEVEL_STEP = 10
HOURS = (10, 50, 100, 250, 500, 1000, 2500, 5000)


@dataclass(slots=True)
class Visitor:
    """One player and everything remembered about them."""

    strUserId: str
    strName: str
    dblFirstSeen: float
    dblLastSeen: float
    dblSeconds: float = 0.0
    intLevel: int = 0
    intVisits: int = 1
    # The ID of the player's file in the world.
    strPlayerId: str = ""


def save_as(lstVisitors: Iterable[Visitor], pthTarget: Path) -> None:
    """Writes the players as a table that a spreadsheet can open."""
    tupHeads = ("Name", "Player ID", "Level", "Hours played", "Visits", "First seen", "Last seen")
    lstRows = [
        (
            objOne.strName,
            objOne.strUserId,
            objOne.intLevel,
            round(objOne.dblSeconds / 3600, 2),
            objOne.intVisits,
            moment(objOne.dblFirstSeen),
            moment(objOne.dblLastSeen),
        )
        for objOne in lstVisitors
    ]
    write_sheet(pthTarget, tupHeads, lstRows)


class PlayerLog(BaseRuntime):
    """Remembers who played, when and for how long."""

    def __init__(self, objEngine: Engine) -> None:
        """Starts with an empty list."""
        super().__init__(objEngine)
        self.dicVisitors: dict[str, Visitor] = {}
        self.dicOnline: dict[str, float] = {}
        self.objHours = busyhours.BusyHours()
        self._objEar = chat.Ear(objEngine)
        self._blnFirstLook = True
        self._dblSavedAt = time.time()
        self._blnChanged = False

    def start(self) -> None:
        """Reads the earlier players and asks for the player list."""
        varStored = read_json(self.objEngine.objPaths.players)
        for dicRow in varStored if isinstance(varStored, list) else []:
            try:
                objVisitor = from_row(Visitor, dicRow)
                self.dicVisitors[objVisitor.strUserId] = objVisitor
            except TypeError:
                continue
        self.objHours = busyhours.read(self.objEngine.objPaths.busy_hours)
        self.objEngine.watch_players("history", True)

    def forget_levels(self) -> None:
        """Everybody begins again in a new world. How long they played stays."""
        for objVisitor in self.dicVisitors.values():
            objVisitor.intLevel = 0
        self._blnChanged = True
        self._save()

    def stop(self) -> None:
        """Writes the list and lets go of the player list."""
        self.objEngine.watch_players("history", False)
        self._blnChanged = self._blnChanged or bool(self.objHours.dblLast)
        self._save()

    def tick(self, dblNow: float) -> None:
        """Compares who is here now with the last look."""
        objSnapshot = self.objEngine.objSnapshot
        if objSnapshot.dblStartedAt is None:
            for strUserId in list(self.dicOnline):
                self._left(strUserId, dblNow, blnAnnounce=False)
            self._blnFirstLook = True
            return
        if objSnapshot.enmLink is not Link.READY or objSnapshot.tupPlayers is None:
            return
        dicPresent = {
            objPlayer.strUserId: objPlayer
            for objPlayer in objSnapshot.tupPlayers
            if objPlayer.strUserId and objPlayer.intLevel
        }
        for strUserId, objPlayer in dicPresent.items():
            if strUserId in self.dicOnline:
                objVisitor = self.dicVisitors[strUserId]
                intLevel, dblSeconds = objVisitor.intLevel, objVisitor.dblSeconds
                objVisitor.dblSeconds += max(0.0, min(dblNow - objVisitor.dblLastSeen, 60.0))
                objVisitor.dblLastSeen, objVisitor.intLevel = dblNow, objPlayer.intLevel
                objVisitor.strName, objVisitor.strPlayerId = objPlayer.strName, objPlayer.strPlayerId
                self._milestones(objVisitor, intLevel, dblSeconds)
                self._blnChanged = True
            else:
                self._joined(objPlayer, dblNow)
        for strUserId in [strKnown for strKnown in self.dicOnline if strKnown not in dicPresent]:
            self._left(strUserId, dblNow)
        self._blnFirstLook = False
        self.objHours.note(dblNow, len(dicPresent))
        dblMidnight = datetime.fromtimestamp(dblNow).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        lstToday = [objItem for objItem in self.dicVisitors.values() if objItem.dblLastSeen >= dblMidnight]
        intNew = sum(objItem.dblFirstSeen >= dblMidnight for objItem in lstToday)
        self.objHours.note_day(dblNow, len(lstToday), intNew, len(self._objEar.heard()))
        if dblNow - self._dblSavedAt > SAVE_EVERY:
            # The hours count also while nobody is here.
            self._blnChanged = True
            self._save()

    def _milestones(self, objVisitor: Visitor, intLevel: int, dblSeconds: float) -> None:
        """Announces a round level and a round number of hours, each at the moment it is passed."""
        intRound = objVisitor.intLevel // LEVEL_STEP * LEVEL_STEP
        if intLevel < intRound:
            self.objEngine.announce_event(Kind.PLAYER_MILESTONE, f"{objVisitor.strName} reached level {intRound}")
        for intHours in HOURS:
            if dblSeconds < intHours * 3600 <= objVisitor.dblSeconds:
                strWhat = f"{objVisitor.strName} has played on this server for {intHours} hours"
                self.objEngine.announce_event(Kind.PLAYER_MILESTONE, strWhat)

    def _joined(self, objPlayer: Player, dblNow: float) -> None:
        """Someone joined."""
        self.dicOnline[objPlayer.strUserId] = dblNow
        objVisitor = self.dicVisitors.get(objPlayer.strUserId)
        if objVisitor is None:
            self.dicVisitors[objPlayer.strUserId] = Visitor(
                objPlayer.strUserId,
                objPlayer.strName,
                dblNow,
                dblNow,
                intLevel=objPlayer.intLevel,
                strPlayerId=objPlayer.strPlayerId,
            )
        else:
            objVisitor.dblLastSeen, objVisitor.intLevel, objVisitor.strName = dblNow, objPlayer.intLevel, objPlayer.strName
            objVisitor.intVisits += 1
        self._blnChanged = True
        # Players already on when the app opens did not just join.
        if not self._blnFirstLook:
            strWhat = f"{objPlayer.strName} joined"
            if objVisitor is None:
                strWhat = f"{objPlayer.strName} joined for the first time"
            self.objEngine.announce_event(Kind.PLAYER_JOINED, strWhat, f"Level {objPlayer.intLevel}")

    def _left(self, strUserId: str, dblNow: float, *, blnAnnounce: bool = True) -> None:
        """Someone left. Their time is added to the total."""
        dblSince = self.dicOnline.pop(strUserId)
        if blnAnnounce:
            strName = self.dicVisitors[strUserId].strName
            self.objEngine.announce_event(
                Kind.PLAYER_LEFT, f"{strName} left", f"Played for {text.duration(dblNow - dblSince)}"
            )
        self._save()

    def _save(self) -> None:
        """Writes the newest players to the file, if anything changed."""
        if not self._blnChanged:
            return
        lstNewest = sorted(self.dicVisitors.values(), key=lambda objItem: objItem.dblLastSeen, reverse=True)[:LIMIT]
        self.dicVisitors = {objItem.strUserId: objItem for objItem in lstNewest} | {
            strKey: self.dicVisitors[strKey] for strKey in self.dicOnline if strKey in self.dicVisitors
        }
        self.objHours.save(self.objEngine.objPaths.busy_hours)
        write_json(self.objEngine.objPaths.players, [to_row(objItem) for objItem in lstNewest])
        self._blnChanged = False
        self._dblSavedAt = time.time()


def create(objEngine: Engine) -> PlayerLog:
    """Makes this feature for the engine."""
    return PlayerLog(objEngine)
