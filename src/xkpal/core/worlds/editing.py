"""The save editor as the window and the control panel use it: a world is opened, changed as often as wished, and saved.

While somebody chooses changes, the server goes on and nobody notices anything. The editor works on its own copy. Saving
is a job of the world tools: the server stops, the world is backed up, all changes are made again on the world as it is
then, the result is proven, and the server starts again.
"""

from __future__ import annotations

import contextlib
import shutil
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from xkpal.core import text
from xkpal.core.worlds import beings, goods, recall, sources
from xkpal.core.worlds.edit import Being, Change, Folk, WorldEdit
from xkpal.core.worlds.game import objGame
from xkpal.core.worlds.goods import Store
from xkpal.core.worlds.guilds import Guild
from xkpal.core.worlds.people import PLAYERS, player_files
from xkpal.core.worlds.savefile import SaveError

if TYPE_CHECKING:
    from xkpal.core.engine import Engine
    from xkpal.core.tasks import Task
    from xkpal.core.worlds.check import Copy
    from xkpal.core.worlds.sources import Found

# An editor nobody uses gives its memory back. A large world takes a few hundred megabytes.
IDLE = 30 * 60
# After this long an open world without changes is read again, because people went on playing in it.
FRESH = 5 * 60


@dataclass(frozen=True, slots=True)
class Place:
    """Somewhere Pals live: a player's team, a player's Palbox, or a base."""

    strId: str
    # "team", "palbox" or "base".
    strKind: str
    strName: str
    intPals: int
    intSize: int
    # The player it belongs to. A base belongs to a guild.
    strPlayer: str = ""


@dataclass(slots=True)
class Session:
    """A world somebody is changing."""

    objFound: Found
    objEdit: WorldEdit
    # The copy the editor works on. It is removed when the editor closes.
    pthCopy: Path
    dblUsedAt: float = field(default_factory=time.monotonic)
    dblOpenedAt: float = field(default_factory=time.monotonic)
    # Counts every change and every step back, so that a page can tell if somebody else changed something.
    intTurn: int = 0
    # The window and the control panel can ask for something in the same moment.
    objLock: threading.RLock = field(default_factory=threading.RLock)

    def touch(self) -> None:
        """Somebody is looking at the world, so it stays open."""
        self.dblUsedAt = time.monotonic()

    # What is there

    def players(self) -> list[Folk]:
        """Everybody with a file of their own, by name."""
        lstFolks = [objOne for objOne in self.objEdit.objNow.dicFolks.values() if self.name_of(objOne.strId)]
        return sorted(lstFolks, key=lambda objOne: self.name_of(objOne.strId).lower())

    def name_of(self, strPlayer: str) -> str:
        """A player's name, or nothing for somebody without a character."""
        try:
            return str(self.objEdit.body(strPlayer).dicShown["name"]) or "Player"
        except SaveError:
            return ""

    def places(self) -> list[Place]:
        """Everywhere Pals live."""
        dicBoxes, lstPlaces = self.objEdit.objNow.dicBoxes, []
        for objFolk in self.players():
            for strBox, strKind in ((objFolk.strTeam, "team"), (objFolk.strPalbox, "palbox")):
                if objBox := dicBoxes.get(strBox):
                    strName = self.name_of(objFolk.strId)
                    lstPlaces.append(Place(strBox, strKind, strName, len(objBox.dicPlaces), objBox.intSize, objFolk.strId))
        for intBase, objBase in enumerate(self.objEdit.lstBases, 1):
            if objBox := dicBoxes.get(objBase.strBox):
                strName = f"Base {intBase}"
                lstPlaces.append(Place(objBox.strId, "base", strName, len(objBox.dicPlaces), objBox.intSize))
        return lstPlaces

    def bags(self, strPlayer: str) -> list[tuple[str, Store]]:
        """A player's own bags."""
        dicStores, objFolk = self.objEdit.objNow.dicStores, self.objEdit.objNow.dicFolks[strPlayer]
        return [(strName, dicStores[strId]) for strName, strId in objFolk.dicBags.items() if strId in dicStores]

    def kinds_of(self, strPlayer: str = "") -> set[str]:
        """Which kinds of Pals a player has, or everybody together with the bases."""
        return {
            objPal.dicShown["kind"]
            for objPlace in self.places()
            if not strPlayer or objPlace.strPlayer == strPlayer
            for objPal in self.objEdit.pals_in(objPlace.strId)
        }

    def guild_of(self, strWho: str) -> Guild | None:
        """The guild of a player or of a base. Somebody who is alone has none."""
        strGroup = next((objOne.strGroup for objOne in self.objEdit.lstBases if objOne.strBox == strWho), "")
        if not strGroup:
            with contextlib.suppress(SaveError):
                strGroup = self.objEdit.body(strWho).strGroup
        return self.objEdit.objNow.dicGuilds.get(strGroup)

    def chests(self, strBox: str) -> list[tuple[str, Store]]:
        """Everything at a base that holds items, by its name, and the chest its guild shares. Two of a kind get a number."""
        dicStores = self.objEdit.objNow.dicStores
        objBase = next((objOne for objOne in self.objEdit.lstBases if objOne.strBox == strBox), None)
        if objBase is None:
            return []
        lstHere = [
            (objGame.building(objOne.strKind), dicStores[objOne.strStore])
            for objOne in self.objEdit.lstChests
            if objOne.strWhere in {objBase.strId, objBase.strGroup} and objOne.strStore in dicStores
        ]
        lstNames = [strName for strName, _objStore in lstHere]
        return [
            (f"{strName} {lstNames[: intAt + 1].count(strName)}" if lstNames.count(strName) > 1 else strName, objStore)
            for intAt, (strName, objStore) in enumerate(lstHere)
        ]

    def wear(self, strThing: str, strItem: str) -> float | None:
        """How good a weapon or an armor still is, from 0 to 1. Nothing for what does not wear out."""
        objThing = self.objEdit.objNow.dicThings.get(strThing)
        dblNew = float(goods.item_of(strItem).get("lasts", 0))
        return min(1.0, objThing.dblWear / dblNew) if objThing and objThing.strForm != "egg" and dblNew else None

    def odd(self) -> list[tuple[Being, str]]:
        """Pals that cannot exist without cheating, and why."""
        lstPals = [objOne for objOne in self.objEdit.objNow.dicBeings.values() if not objOne.blnPerson]
        return [(objPal, strWhy) for objPal in lstPals if (strWhy := beings.odd(objPal.dicShown))]

    # Changing

    def change(self, dicChange: Change) -> Change:
        """One change. It says why when it is not possible."""
        self.touch()
        with self.objLock:
            dicDone = self.objEdit.apply(dicChange)
            self.intTurn += 1
            return dicDone

    def take_back(self) -> None:
        """Takes the last change back."""
        self.touch()
        with self.objLock:
            self.objEdit.take_back()
            self.intTurn += 1

    @property
    def intChanges(self) -> int:
        """How many changes wait to be saved."""
        return len(self.objEdit.lstChanges)

    def close(self) -> None:
        """Forgets the world."""
        shutil.rmtree(self.pthCopy, ignore_errors=True)


class Editing:
    """The one editor of a server. The window and the control panel share it, so they never work against each other."""

    def __init__(self, objEngine: Engine) -> None:
        """Starts without a world."""
        self._objEngine = objEngine
        self._objLock = threading.RLock()
        # Two people who open the editor in the same moment get the same world.
        self._objOpening = threading.Lock()
        self.objSession: Session | None = None
        # The job that writes the changes into the world.
        self._objSaving: Task | None = None
        # What came of saving the last time, in sentences.
        self.lstTold: list[str] = []
        self._intOpened = 0

    @property
    def saving(self) -> bool:
        """Says if the changes are on their way into the world. Another one would be lost now."""
        return self._objSaving is not None and not self._objSaving.objFinished.is_set()

    @property
    def mark(self) -> str:
        """Something that is different after every change, and with every world."""
        objSession = self.objSession
        return f"{self._intOpened}-{objSession.intTurn}" if objSession else ""

    def join(self) -> Session:
        """Goes on with the world that is open, or opens the one the server loads."""
        with self._objOpening:
            objSession = self.objSession
            if objSession is None:
                return self.open(self.own_world())
            blnOld = time.monotonic() - objSession.dblOpenedAt > FRESH
            return self.open(objSession.objFound) if blnOld and not objSession.intChanges else objSession

    def open(self, objFound: Found) -> Session:
        """Reads a world. Takes a second or two for a large one, so not in the window's own thread."""
        objSession = self._read(objFound)
        with self._objLock:
            self.close()
            self.objSession = objSession
            self._intOpened += 1
        return objSession

    def _read(self, objFound: Found) -> Session:
        """A world to look at, which nobody else sees yet."""
        pthCopy = Path(tempfile.mkdtemp(prefix="xkpal-edit-"))
        try:
            self._objEngine.objWorlds.copy_to(objFound, pthCopy)
            return Session(objFound, WorldEdit(pthCopy), pthCopy)
        except BaseException:
            shutil.rmtree(pthCopy, ignore_errors=True)
            raise

    def own_world(self) -> Found:
        """The world the server loads."""
        for objFound in self._objEngine.objWorlds.find():
            if objFound.enmPlace is sources.Place.SERVER and objFound.blnActive:
                return objFound
        raise SaveError("There is no world yet. Start the server once first.")

    def close(self) -> None:
        """Lets go of the world. Changes that were not saved are gone."""
        with self._objLock:
            if self.objSession is not None:
                self.objSession.close()
                self.objSession = None

    def close_idle(self) -> None:
        """Lets go of a world without changes that nobody looked at for a while."""
        objSession = self.objSession
        if objSession and not objSession.intChanges and time.monotonic() - objSession.dblUsedAt > IDLE:
            self.close()

    def _with_file(self, strPlayer: str) -> tuple[Session, str]:
        """The open world, and the name of a player's own file."""
        objSession = self.objSession
        if objSession is None or strPlayer not in objSession.objEdit.dicFiles:
            raise SaveError("This player has no file of their own.")
        return objSession, objSession.objEdit.dicFiles[strPlayer].name

    def copies_of(self, strPlayer: str) -> list[Copy]:
        """The older copies of the world that this player is in, the newest first. Opens each, so not in the window's thread."""
        objSession, strFile = self._with_file(strPlayer)
        return self._copies(objSession.objFound, strFile)

    def _copies(self, objFound: Found, strFile: str) -> list[Copy]:
        """The older copies of a world with this player's file in them."""
        lstAll = [objOne.objCopy for objOne in self._objEngine.objWorlds.older(objFound)]
        return [objCopy for objCopy in lstAll if f"{PLAYERS}/{strFile}" in objCopy.players()]

    def recall(self, objCopy: Copy, strPlayer: str, setParts: set[str]) -> str:
        """Brings a player back as an older copy has them. Says what came of it.

        Reads that copy, so not in the window's own thread.
        """
        objSession, strFile = self._with_file(strPlayer)
        intLeft = objSession.change(_taken(objCopy, strFile, strPlayer, setParts))["left"]
        if intLeft:
            return f"Brought back. No room was left for {text.count(intLeft, 'thing')}."
        return "Brought back. It counts when you save."

    # One player at once, for people who do not use the editor. Changes somebody has open there are left alone.

    def everybody(self) -> list[tuple[str, str, int]]:
        """The ID, the name and the level of everybody in the world the server loads."""
        objSession = self._read(self.own_world())
        try:
            return [
                (objFolk.strId, objSession.name_of(objFolk.strId), objSession.objEdit.body(objFolk.strId).dicShown["level"])
                for objFolk in objSession.players()
            ]
        finally:
            objSession.close()

    def _own_file(self, strPlayer: str) -> tuple[Found, str]:
        """The world the server loads, and the name of a player's file in it."""
        objFound = self.own_world()
        pthFile = player_files(objFound.pthFrom).get(strPlayer)
        if pthFile is None:
            raise SaveError("This player has no file of their own.")
        return objFound, pthFile.name

    def own_copies(self, strPlayer: str) -> list[Copy]:
        """The older copies of the world the server loads that this player is in."""
        return self._copies(*self._own_file(strPlayer))

    def recall_now(self, strCopy: str, strPlayer: str, setParts: set[str]) -> Task:
        """Brings a player back in the world itself: the server stops, the world is backed up and changed, and it starts again."""
        objFound, strFile = self._own_file(strPlayer)
        for objCopy in self._copies(objFound, strFile):
            if objCopy.pthFrom.name == strCopy:
                dicChange = _taken(objCopy, strFile, strPlayer, setParts)
                return self._objEngine.objWorlds.edit(objFound, [dicChange], self._close_unchanged)
        raise SaveError("That is not there any more.")

    def _close_unchanged(self) -> None:
        """Lets go of an open world that is older than the real one now. With changes it stays: they are made again when saved."""
        if self.objSession is not None and not self.objSession.intChanges:
            self.close()

    def save(self) -> Task:
        """Writes all changes into the world."""
        objSession = self.objSession
        if objSession is None or not objSession.intChanges:
            raise SaveError("Nothing was changed.")
        lstChanges = list(objSession.objEdit.lstChanges)

        def saved() -> None:
            """The copy is older than the world now, so the editor has to open the world again."""
            if self.objSession is objSession:
                self.close()

        self._objSaving = self._objEngine.objWorlds.edit(objSession.objFound, lstChanges, saved)
        return self._objSaving


def _taken(objCopy: Copy, strFile: str, strPlayer: str, setParts: set[str]) -> Change:
    """The change that brings a player back, out of an older copy."""
    with tempfile.TemporaryDirectory(prefix="xkpal-recall-", ignore_cleanup_errors=True) as strFolder:
        recall.take_out(objCopy, strFile, Path(strFolder))
        return recall.wanted(WorldEdit(Path(strFolder)), strPlayer, setParts)


def redo(pthWorld: Path, lstChanges: list[Change]) -> tuple[WorldEdit, list[str]]:
    """Makes all changes again on the newest world. Says what was not possible any more, such as a Pal that was sold."""
    objEdit, lstLeft = WorldEdit(pthWorld), []
    for dicOne in lstChanges:
        try:
            objEdit.apply(dicOne)
        except SaveError as excWhy:
            lstLeft.append(str(excWhy))
    return objEdit, lstLeft


def told(intDone: int, lstLeft: list[str]) -> list[str]:
    """What came of it, in sentences."""
    lstText = [f"{text.count(intDone, 'change')} saved."]
    if lstLeft:
        strWhy = " ".join(dict.fromkeys(lstLeft))
        lstText.append(f"{text.count(len(lstLeft), 'change')} not possible any more: {strWhy}")
    return lstText
