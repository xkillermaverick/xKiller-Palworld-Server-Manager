"""Players who play with more than one account, for example at home from Steam and elsewhere from an Xbox.

The game gives each account a character of its own, and it has no way to share one. So this app remembers which accounts
belong to one person. When the other account joined last, the character is handed to it before the server starts again.
"""

from __future__ import annotations

import contextlib
import logging
from dataclasses import asdict, dataclass, field
from typing import TYPE_CHECKING, Any

from xkpal.core import saves
from xkpal.core.events import Kind, Level
from xkpal.core.files import read_json, write_json
from xkpal.core.worlds import sources
from xkpal.core.worlds.people import player_files
from xkpal.core.worlds.savefile import SaveError
from xkpal.core.worlds.sources import Place
from xkpal.core.worlds.steamid import player_id, steam_id

if TYPE_CHECKING:
    from xkpal.core.engine import Engine
    from xkpal.core.tasks import Task

logApp = logging.getLogger(__name__)

_WATCHER = "linked players"


@dataclass(slots=True)
class Account:
    """One account of a player."""

    strId: str
    strName: str


@dataclass(slots=True)
class LinkedPlayer:
    """One person with several accounts."""

    strName: str
    lstAccounts: list[Account] = field(default_factory=list)
    # The account that has the character now, and the one that should have it after the next start.
    strHolder: str = ""
    strNext: str = ""

    @property
    def strId(self) -> str:
        """What tells one person from another."""
        return self.lstAccounts[0].strId

    def account(self, strId: str) -> Account | None:
        """One of the accounts."""
        return next((objOne for objOne in self.lstAccounts if objOne.strId == strId), None)


def known_accounts(objEngine: Engine) -> list[Account]:
    """Everybody who joined this server while the app watched, the last one first."""
    varStored = read_json(objEngine.objPaths.players)
    lstFound: list[tuple[float, Account]] = []
    for dicRow in varStored if isinstance(varStored, list) else []:
        with contextlib.suppress(TypeError, ValueError, AttributeError):
            strId = _clean(str(dicRow.get("strPlayerId", "")))
            if not saves.valid_id(strId) and (strSteam := steam_id(str(dicRow.get("strUserId", "")))):
                strId = player_id(strSteam)
            if saves.valid_id(strId):
                lstFound.append((float(dicRow.get("dblLastSeen", 0)), Account(strId, str(dicRow.get("strName", "")))))
    return [objOne for _dblSeen, objOne in sorted(lstFound, key=lambda tupOne: -tupOne[0])]


def _clean(strId: str) -> str:
    """An ID the way this app writes it."""
    return strId.replace("-", "").strip().upper()


class Links:
    """Remembers who belongs together, and hands characters over."""

    def __init__(self, objEngine: Engine) -> None:
        """Reads what is known."""
        self._objEngine = objEngine
        self._pthFile = objEngine.objPaths.linked_players
        varRaw = read_json(self._pthFile)
        dicRaw: dict[str, Any] = varRaw if isinstance(varRaw, dict) else {}
        # Hands characters over by itself, to the account that joined last.
        self.blnFollow = bool(dicRaw.get("follow", True))
        self.lstPlayers = [objOne for dicOne in dicRaw.get("players", []) if (objOne := _read(dicOne))]
        self._fncStop: Any = None
        self.watch()

    def _save(self) -> None:
        """Writes everything down, and forgets the file when there is nobody."""
        if not self.lstPlayers:
            self._pthFile.unlink(missing_ok=True)
        else:
            write_json(self._pthFile, {"follow": self.blnFollow, "players": [asdict(objOne) for objOne in self.lstPlayers]})
        self.watch()

    def add(self, strName: str, objHolder: Account, objOther: Account) -> None:
        """Links two accounts. The first one has the character now."""
        lstIds = [_clean(objHolder.strId), _clean(objOther.strId)]
        if not all(saves.valid_id(strId) for strId in lstIds) or lstIds[0] == lstIds[1]:
            raise ValueError("Choose two different accounts.")
        if any(objOne.account(strId) for objOne in self.lstPlayers for strId in lstIds):
            raise ValueError("One of these accounts is already linked.")
        lstAccounts = [Account(lstIds[0], objHolder.strName), Account(lstIds[1], objOther.strName)]
        self.lstPlayers.append(LinkedPlayer(strName, lstAccounts, lstIds[0]))
        self._save()

    def remove(self, objPlayer: LinkedPlayer) -> None:
        """Forgets that accounts belong together. The character stays where it is."""
        self.lstPlayers = [objOne for objOne in self.lstPlayers if objOne.strId != objPlayer.strId]
        self._save()

    def follow(self, blnOn: bool) -> None:
        """Switches handing over by itself on or off."""
        self.blnFollow = blnOn
        self._save()

    def plan(self, objPlayer: LinkedPlayer, strId: str) -> None:
        """Hands the character to this account at the next start."""
        if objPlayer.account(strId) is None:
            raise ValueError("This account is not linked.")
        objPlayer.strNext = "" if strId == objPlayer.strHolder else strId
        self._save()

    # Watching who joins

    def watch(self) -> None:
        """Looks at the player list only while there is somebody to look for."""
        blnWanted = bool(self.lstPlayers) and self.blnFollow
        self._objEngine.watch_players(_WATCHER, blnWanted)
        if blnWanted and self._fncStop is None:
            self._fncStop = self._objEngine.objBus.subscribe(self._heard)
        elif not blnWanted and self._fncStop is not None:
            self._fncStop()
            self._fncStop = None

    def _heard(self, varMessage: object) -> None:
        """Notes when a linked player is here with the account that does not have the character."""
        tupOnline = getattr(varMessage, "tupPlayers", None)
        if not tupOnline:
            return
        setOnline = {_clean(objOne.strPlayerId) for objOne in tupOnline}
        blnNew = False
        for objPlayer in self.lstPlayers:
            lstHere = [objOne for objOne in objPlayer.lstAccounts if objOne.strId in setOnline]
            if len(lstHere) != 1:
                continue
            strNext = "" if lstHere[0].strId == objPlayer.strHolder else lstHere[0].strId
            if strNext != objPlayer.strNext:
                objPlayer.strNext, blnNew = strNext, True
                if strNext:
                    strDetail = f"The character of {objPlayer.strName} goes to {lstHere[0].strName} at the next restart."
                    self._objEngine.announce_event(Kind.NOTE, f"{objPlayer.strName} joined with another account", strDetail)
        if blnNew:
            self._save()

    # Handing over

    def before_start(self, objTask: Task) -> None:
        """Hands characters over while the server is off. A problem is reported and never keeps the server off."""
        lstDue = [objOne for objOne in self.lstPlayers if objOne.strNext and objOne.strNext != objOne.strHolder]
        objLayout = self._objEngine.objLayout
        if not lstDue or objLayout is None:
            return
        try:
            pthWorld = objLayout.worlds / saves.active_world(objLayout)
            setThere = set(player_files(pthWorld))
            lstDue = [objOne for objOne in lstDue if objOne.strHolder in setThere]
            if not lstDue:
                return
            objFound = sources.describe(pthWorld, Place.SERVER, blnActive=True)
            dicMoves = {objOne.strHolder: objOne.strNext for objOne in lstDue}
            self._objEngine.objWorlds.change_people(objTask, objFound, dicMoves)
        except (SaveError, OSError, ValueError, RuntimeError) as excWhy:
            logApp.warning("Linked players could not be handed over", exc_info=True)
            strTitle = "A linked player's character was not transferred"
            self._objEngine.announce_event(Kind.TASK_FAILED, strTitle, str(excWhy), Level.WARNING)
            return
        for objOne in lstDue:
            objOne.strHolder, objOne.strNext = objOne.strNext, ""
        self._save()
        strNames = ", ".join(objOne.strName for objOne in lstDue)
        self._objEngine.announce_event(Kind.NOTE, "Linked characters were transferred", strNames, Level.GOOD)


def _read(varOne: object) -> LinkedPlayer | None:
    """One person from the file, or nothing when it is damaged."""
    try:
        assert isinstance(varOne, dict)
        lstAccounts = [Account(_clean(str(dicOne["strId"])), str(dicOne["strName"])) for dicOne in varOne["lstAccounts"]]
        if len(lstAccounts) < 2:
            return None
        return LinkedPlayer(str(varOne["strName"]), lstAccounts, str(varOne["strHolder"]), str(varOne.get("strNext", "")))
    except (AssertionError, KeyError, TypeError, ValueError):
        return None
