"""Players collect points for their time online, and get things for them with a command in the chat.

PalDefender hands the things over. Without it, players still collect points, and the shop says why it is closed.
"""

from __future__ import annotations

import secrets
import threading
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime

from .. import chat, giving, text
from ..engine import PROBLEMS, Engine, Link
from ..features import BaseRuntime
from ..files import from_row, read_json, to_row, write_json
from ..guard import GuardError
from ..rest import MESSAGE_LIMIT, Player
from ..settings import Pack

SAVE_EVERY = 300
PAUSE = 3.0  # Seconds between two commands of one player.
MOST_PACKS = 50
MOST_PRICE = 1_000_000
MOST_WAIT = 24 * 365
COMMANDS = ("points", "shop", "buy")


@dataclass(slots=True)
class Purse:
    """What one player has, and when they got which pack."""

    strUserId: str
    strName: str = ""
    dblPoints: float = 0.0
    # The day of their last daily points.
    strDay: str = ""
    dicTaken: dict[str, float] = field(default_factory=dict)


def gift(objPack: Pack) -> giving.Gift:
    """What is in a pack, ready to be given."""
    return giving.Gift(
        dict(objPack.dicItems), list(objPack.dicPals.items()), objPack.intExp, objPack.intPoints, objPack.intAncient
    )


def check(objPack: Pack, lstAll: Sequence[Pack]) -> None:
    """Refuses a pack that cannot be sold. Raises ValueError with words for people."""
    strName = objPack.strName.strip()
    if not strName or len(strName) > 40 or not strName.isprintable():
        raise ValueError("The pack needs a name with up to 40 letters.")
    if any(objOne.strId != objPack.strId and objOne.strName.casefold() == strName.casefold() for objOne in lstAll):
        raise ValueError("Another pack has this name already.")
    if not 0 <= objPack.intPrice <= MOST_PRICE or not 0 <= objPack.intWait <= MOST_WAIT:
        raise ValueError("The number is too large.")
    gift(objPack).check()


class Rewards(BaseRuntime):
    """Counts the points and runs the shop."""

    def __init__(self, objEngine: Engine) -> None:
        """Starts without having read anything."""
        super().__init__(objEngine)
        self.dicPurses: dict[str, Purse] = {}
        self._objEar = chat.Ear(objEngine)
        self._lckPurses = threading.RLock()
        self._dicSeen: dict[str, float] = {}
        self._dicLast: dict[str, float] = {}
        self._dblSavedAt = 0.0

    def start(self) -> None:
        """Reads what everybody has, and asks for the player list."""
        varStored = read_json(self.objEngine.objPaths.rewards)
        for dicRow in varStored if isinstance(varStored, list) else []:
            try:
                objPurse = from_row(Purse, dicRow)
                self.dicPurses[objPurse.strUserId] = objPurse
            except TypeError:
                continue
        self.objEngine.watch_players("rewards", True)

    def stop(self) -> None:
        """Writes everything down and lets go of the player list."""
        self.objEngine.watch_players("rewards", False)
        self._save()

    def _save(self) -> None:
        """Writes down what everybody has."""
        with self._lckPurses:
            write_json(self.objEngine.objPaths.rewards, [to_row(objPurse) for objPurse in self.dicPurses.values()])

    def new_world(self) -> None:
        """Everybody may take every pack again. The points stay."""
        with self._lckPurses:
            for objPurse in self.dicPurses.values():
                objPurse.dicTaken.clear()
            self._save()

    # Collecting

    def tick(self, dblNow: float) -> None:
        """Adds the time since the last look, and reads the chat."""
        objSnapshot, objOptions = self.objEngine.objSnapshot, self.objEngine.settings.objRewards
        if objSnapshot.enmLink is not Link.READY or objSnapshot.tupPlayers is None:
            self._dicSeen.clear()
            return
        # Somebody who still chooses a character has no level yet.
        dicHere = {objOne.strUserId: objOne for objOne in objSnapshot.tupPlayers if objOne.strUserId and objOne.intLevel}
        strDay = f"{datetime.fromtimestamp(dblNow):%Y-%m-%d}"
        with self._lckPurses:
            for strUserId, objPlayer in dicHere.items():
                objPurse = self.purse(strUserId, objPlayer.strName)
                dblSince = max(0.0, min(dblNow - self._dicSeen.get(strUserId, dblNow), 60.0))
                objPurse.dblPoints = min(objPurse.dblPoints + objOptions.intHour * dblSince / 3600, MOST_PRICE)
                if objOptions.intDay and objPurse.strDay != strDay:
                    objPurse.strDay = strDay
                    objPurse.dblPoints = min(objPurse.dblPoints + objOptions.intDay, MOST_PRICE)
            self._dicSeen = dict.fromkeys(dicHere, dblNow)
        for objSaid in self._objEar.heard():
            self._heard(objSaid.objPlayer, objSaid.strText, dblNow)
        if dblNow - self._dblSavedAt > SAVE_EVERY:
            self._dblSavedAt = dblNow
            self._save()

    def purse(self, strUserId: str, strName: str = "") -> Purse:
        """What a player has. A new one starts with nothing."""
        objPurse = self.dicPurses.setdefault(strUserId, Purse(strUserId))
        objPurse.strName = strName or objPurse.strName
        return objPurse

    def set_points(self, strUserId: str, intPoints: int) -> None:
        """Gives a player exactly so many points."""
        if not 0 <= intPoints <= MOST_PRICE:
            raise ValueError("The number is too large.")
        with self._lckPurses:
            self.purse(strUserId).dblPoints = intPoints
            self._save()

    def add_points(self, strUserId: str, strName: str, intMore: int) -> int:
        """Gives a player more points. Says how many they have now."""
        with self._lckPurses:
            objPurse = self.purse(strUserId, strName)
            self.set_points(strUserId, min(int(objPurse.dblPoints) + intMore, MOST_PRICE))
            return int(objPurse.dblPoints)

    # The shop

    def _heard(self, objPlayer: Player, strText: str, dblNow: float) -> None:
        """Answers the three commands of the shop. Everything else belongs to somebody else."""
        strMark = self.objEngine.settings.objChat.strMark or "!"
        strWord, _, strRest = strText.removeprefix(strMark).strip().partition(" ")
        if not strText.startswith(strMark) or strWord.casefold() not in COMMANDS:
            return
        if dblNow - self._dicLast.get(objPlayer.strUserId, 0) < PAUSE:
            return
        self._dicLast[objPlayer.strUserId] = dblNow

        def run() -> None:
            """The work with its answer, which only this player gets to see when PalDefender is there."""
            try:
                match strWord.casefold():
                    case "buy":
                        strAnswer = self.buy(objPlayer, strRest)
                    case "shop":
                        strAnswer = self.offers(objPlayer.strUserId)
                    case _:
                        strAnswer = self._balance(objPlayer.strUserId)
            except (*PROBLEMS, RuntimeError) as excError:
                strAnswer = str(excError)
            try:
                self.objEngine.tell(objPlayer, self.objEngine.told(strAnswer))
            except PROBLEMS:
                return  # They left, or the server closed.

        self.objEngine.background(run, "shop")

    def _balance(self, strUserId: str) -> str:
        """How many points somebody has."""
        return f"You have {text.count(int(self.purse(strUserId).dblPoints), 'point')}."

    def offers(self, strUserId: str) -> str:
        """Everything in the shop, short enough for the chat."""
        lstPacks = self.objEngine.settings.objRewards.lstPacks
        if not lstPacks:
            return "The shop is empty."
        strMark = self.objEngine.settings.objChat.strMark or "!"
        lstLines, strLine = [self._balance(strUserId), f"Type {strMark}buy and a name."], ""
        for objPack in lstPacks:
            strOne = f"{objPack.strName} ({objPack.intPrice:,})"
            if strLine and len(strLine) + len(strOne) + 2 > MESSAGE_LIMIT:
                lstLines.append(strLine)
                strLine = ""
            strLine = f"{strLine}, {strOne}" if strLine else strOne
        return "\n".join([*lstLines, strLine])

    def find(self, strTyped: str) -> Pack:
        """The one pack with this name, or with a name that begins like it."""
        strWanted, lstPacks = strTyped.strip().casefold(), self.objEngine.settings.objRewards.lstPacks
        for objPack in lstPacks:
            if objPack.strName.casefold() == strWanted:
                return objPack
        lstFound = [objPack for objPack in lstPacks if strWanted and objPack.strName.casefold().startswith(strWanted)]
        if len(lstFound) != 1:
            raise ValueError("The shop has nothing with that name.")
        return lstFound[0]

    def buy(self, objPlayer: Player, strTyped: str) -> str:
        """Takes the points and hands the pack over. When nothing could be given, the points come back."""
        objPack, dblNow = self.find(strTyped), datetime.now().timestamp()
        if not giving.ready(self.objEngine):
            raise ValueError("The shop is closed right now.")
        with self._lckPurses:
            objPurse = self.purse(objPlayer.strUserId, objPlayer.strName)
            dblTaken = objPurse.dicTaken.get(objPack.strId)
            if dblTaken is not None and objPack.blnOnce:
                raise ValueError("You got that one already.")
            dblWait = (dblTaken or 0) + objPack.intWait * 3600 - dblNow
            if dblTaken is not None and dblWait > 0:
                raise ValueError(f"You can get that one again in {text.duration(dblWait)}.")
            if int(objPurse.dblPoints) < objPack.intPrice:
                raise ValueError(f"That costs {text.count(objPack.intPrice, 'point')}. {self._balance(objPurse.strUserId)}")
            # Paid and written down first, so that nobody gets it twice by asking twice.
            objPurse.dblPoints -= objPack.intPrice
            objPurse.dicTaken[objPack.strId] = dblNow
            self._save()
        try:
            giving.give(self.objEngine, [(objPlayer.strUserId, objPlayer.strName)], gift(objPack))
        except giving.Partly:
            raise
        except (GuardError, ValueError):
            with self._lckPurses:
                objPurse.dblPoints += objPack.intPrice
                if dblTaken is None:
                    objPurse.dicTaken.pop(objPack.strId, None)
                else:
                    objPurse.dicTaken[objPack.strId] = dblTaken
                self._save()
            raise
        return f"Here you are: {objPack.strName}. {self._balance(objPurse.strUserId)}"


def put(objEngine: Engine, objPack: Pack) -> Pack:
    """Adds a pack to the shop, or changes the one with its ID."""
    lstPacks = objEngine.settings.objRewards.lstPacks
    check(objPack, lstPacks)
    objPack.strName = objPack.strName.strip()
    objPack.strId = objPack.strId or secrets.token_hex(4)
    for intPlace, objOne in enumerate(lstPacks):
        if objOne.strId == objPack.strId:
            lstPacks[intPlace] = objPack
            break
    else:
        if len(lstPacks) >= MOST_PACKS:
            raise ValueError(f"At most {MOST_PACKS} packs.")
        lstPacks.append(objPack)
    objEngine.objStore.save()
    return objPack


def take_away(objEngine: Engine, strId: str) -> None:
    """Takes a pack out of the shop."""
    objOptions = objEngine.settings.objRewards
    objOptions.lstPacks = [objPack for objPack in objOptions.lstPacks if objPack.strId != strId]
    objEngine.objStore.save()


def create(objEngine: Engine) -> Rewards:
    """Makes this feature for the engine."""
    return Rewards(objEngine)
