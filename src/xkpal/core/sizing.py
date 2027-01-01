"""Works out which settings suit this computer, the number of players and what the server really used.

Nobody has official numbers for this beyond the short list of Pocketpair (4 cores, 16 GB of memory, a fast disk).
The rest are rules of thumb from people who measured busy servers. As soon as somebody has played here for a
while, the server's own numbers take their place.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import psutil

from . import disks, paths, tuning
from .layout import WINDOWS
from .needs import GB, Need, NeedLog
from .text import count
from .tuning import Speed

if TYPE_CHECKING:
    from .engine import Engine

MOST_PLAYERS = 32

# What a server with a world people live in needs at busy moments, and what each player adds. In GB.
_START, _EACH = 2.4, 0.5
# A raid while everybody is in another corner of the map takes about a third more.
_BUSY = 4 / 3
# Even an empty world needs this much.
_LEAST = 0.9
# What the system itself, and a game on the same computer, have to keep.
_SYSTEM_WINDOWS, _SYSTEM_OTHER, _GAME = 3.0, 1.5, 8.0
# Pocketpair asks for this many cores.
_CORES = 4
# Pals at each base: what the game starts with, and what a strong computer handles well.
_WORKERS, _MANY_WORKERS = 15, 20
_NEAR, _FAR = 10000, 15000
# Ten minutes of play say more than a rule of thumb.
_ENOUGH = 40


@dataclass(frozen=True, slots=True)
class Computer:
    """What this computer has."""

    dblMemory: float
    intCores: int
    blnWindows: bool = True
    # None when the system does not know what kind of disk it is.
    blnSpins: bool | None = None

    def room(self, blnPlaysHere: bool, intServers: int) -> float:
        """How much memory one server can have, in GB."""
        dblKept = (_SYSTEM_WINDOWS if self.blnWindows else _SYSTEM_OTHER) + (_GAME if blnPlaysHere else 0)
        return max(self.dblMemory - dblKept, 0.0) / max(intServers, 1)


@dataclass(frozen=True, slots=True)
class Wish:
    """What the user wants from the server."""

    intPeople: int = 8
    blnPlaysHere: bool = False
    intServers: int = 1


@dataclass(frozen=True, slots=True)
class Now:
    """How the server is set up now, and what was measured on this computer."""

    intMost: int = MOST_PLAYERS
    intWorkers: int = _WORKERS
    # Bases in the world. 0 while the server does not say.
    intBases: int = 0
    dblDistance: float = _FAR
    intTickRate: int = 0
    strPriority: str = "normal"
    blnMemoryGuard: bool = False
    dblMemoryLimit: float = 12.0
    blnRestarts: bool = False
    blnSleeps: bool = False
    lstSpeeds: Sequence[Speed] = ()
    lstNeeds: Sequence[Need] = ()


@dataclass(frozen=True, slots=True)
class Advice:
    """One setting that would suit this computer better, with everything needed to change it."""

    strId: str
    strTitle: str
    strNow: str
    strBest: str
    strWhy: str
    # Something that can be lost. Such advice is never ticked for the user.
    strCare: str = ""
    dicWorld: Mapping[str, str] = field(default_factory=dict)
    dicSpeed: Mapping[str, object] = field(default_factory=dict)
    dicStart: Mapping[str, object] = field(default_factory=dict)
    dblMemoryLimit: float = 0.0
    dicFeatures: Mapping[str, bool] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Fit:
    """How well the computer and the wish go together."""

    dblRoom: float
    dblNeed: float
    dblBusy: float
    # How many people fit at the same time.
    intPeople: int
    blnMeasured: bool
    lstAdvice: list[Advice]
    # Things no setting can change, each with a title.
    lstNotes: list[tuple[str, str]]

    @property
    def state(self) -> str:
        """In one word: plenty, enough or short."""
        return "plenty" if self.dblBusy <= self.dblRoom else "enough" if self.dblNeed <= self.dblRoom else "short"


def _start_from(lstNeeds: Sequence[Need]) -> float | None:
    """What this world needs without its players, from what was measured. None when that is not enough to go by."""
    lstPlayed = [objRow for objRow in lstNeeds if objRow.intPlayers > 0]
    intReadings = sum(objRow.intReadings for objRow in lstPlayed)
    if intReadings < _ENOUGH:
        return None
    dblSum = sum((objRow.dblAverage - _EACH * objRow.intPlayers) * objRow.intReadings for objRow in lstPlayed)
    return max(dblSum / intReadings, _LEAST)


def _behind(objNow: Now) -> Speed | None:
    """The measured speed, when the server cannot keep up with the speed it is set to."""
    intRate = objNow.intTickRate or tuning.NORMAL
    objSpeed = next((objRow for objRow in objNow.lstSpeeds if objRow.intTickRate == intRate), None)
    if objSpeed is None or objSpeed.intReadings < _ENOUGH or objSpeed.dblFps >= intRate * 0.8:
        return None
    return objSpeed


def gigabytes(dblAmount: float) -> str:
    """An amount of memory in words, without a decimal that says nothing."""
    return f"{dblAmount:.0f} GB" if dblAmount >= 10 or dblAmount == round(dblAmount) else f"{dblAmount:.1f} GB"


def look(objComputer: Computer, objWish: Wish, objNow: Now) -> Fit:
    """Compares the computer with the wish and says what to change."""
    dblRoom = objComputer.room(objWish.blnPlaysHere, objWish.intServers)
    dblMeasured = _start_from(objNow.lstNeeds)
    dblStart = _START if dblMeasured is None else dblMeasured
    dblNeed = dblStart + _EACH * objWish.intPeople
    dblSeen = max(
        (objRow.dblHighest for objRow in objNow.lstNeeds if 0 < objRow.intPlayers <= objWish.intPeople), default=0.0
    )
    dblBusy = max(dblNeed * _BUSY, dblSeen)
    intFits = min(max(int((dblRoom - dblStart) / _EACH), 0), MOST_PLAYERS)
    lstAdvice = [
        objItem
        for objItem in (
            _players(objWish, objNow, intFits, dblRoom, dblNeed),
            _memory(objComputer, objNow, dblRoom, dblNeed, dblBusy),
            _restarts(objNow),
            _ticks(objComputer, objNow),
            _workers(objComputer, objNow),
            _distance(objComputer, objNow),
            _priority(objComputer, objWish, objNow),
        )
        if objItem is not None
    ]
    return Fit(dblRoom, dblNeed, dblBusy, intFits, dblMeasured is not None, lstAdvice, _notes(objComputer, objNow))


def _players(objWish: Wish, objNow: Now, intFits: int, dblRoom: float, dblNeed: float) -> Advice | None:
    """The most players at once. It is only touched when too few or too many can come in."""
    intBest = max(min(max(objNow.intMost, objWish.intPeople), intFits), 1)
    if intBest == objNow.intMost:
        return None
    if intBest > objNow.intMost:
        strWhy = f"You want {count(objWish.intPeople, 'person', 'people')} to play at once, and there is room for them."
    elif intBest < objWish.intPeople:
        strWhy = (
            f"{count(objWish.intPeople, 'person', 'people')} would need about {gigabytes(dblNeed)} of memory, and this "
            f"computer has about {gigabytes(dblRoom)} for the server."
        )
    else:
        strWhy = (
            f"The memory is enough for about {count(intFits, 'person', 'people')} at once. With more, the server can run "
            "out of it and close."
        )
    return Advice(
        "players",
        "Player limit",
        str(objNow.intMost),
        str(intBest),
        strWhy,
        dicWorld={"ServerPlayerMaxNum": str(intBest)},
    )


def _memory(objComputer: Computer, objNow: Now, dblRoom: float, dblNeed: float, dblBusy: float) -> Advice | None:
    """The amount of memory at which the server restarts. Below what it needs, it would restart all the time."""
    dblTop = max(dblRoom, min(dblNeed, objComputer.dblMemory - _SYSTEM_OTHER))
    dblBest = float(max(round(min(dblBusy * 1.25, dblTop)), 1))
    if objNow.blnMemoryGuard and (dblNeed <= objNow.dblMemoryLimit <= dblTop or objNow.dblMemoryLimit == dblBest):
        return None
    strMore = " There is no room for more, so a full server restarts often." if dblBest < dblBusy else ""
    return Advice(
        "memory",
        "Restart at a memory limit",
        gigabytes(objNow.dblMemoryLimit) if objNow.blnMemoryGuard else "Off",
        gigabytes(dblBest),
        f"The server needs about {gigabytes(dblNeed)} and at busy moments up to {gigabytes(dblBusy)}. Above the limit it "
        f"warns the players, saves and restarts before the computer runs out of memory.{strMore}",
        dblMemoryLimit=dblBest,
        dicFeatures={"memory_guard": True},
    )


def _restarts(objNow: Now) -> Advice | None:
    """One restart a day. A server that sleeps when it is empty does not need it."""
    if objNow.blnRestarts or objNow.blnSleeps:
        return None
    return Advice(
        "restarts",
        "Restart at set times",
        "Off",
        "On",
        "Memory creeps up while people play, and only a restart gives it back. Pocketpair names no number, but most hosts "
        "restart once a day at a quiet hour. You choose the time under Automation.",
        dicFeatures={"scheduled_restart": True},
    )


def _ticks(objComputer: Computer, objNow: Now) -> Advice | None:
    """The speed of the server. 60 is its own, and what it was made for."""
    intRate = objNow.intTickRate or tuning.NORMAL
    objSlow = _behind(objNow)
    if intRate == tuning.NORMAL:
        return None
    if intRate < tuning.NORMAL:
        strWhy = "A lower number holds the server back, and players notice it as lag. 60 is what it runs at by itself."
    elif objSlow is not None:
        strWhy = (
            f"It only reached {objSlow.dblFps:.0f} while people played, so the higher number costs power and brings nothing."
        )
    elif objComputer.intCores < _CORES:
        strWhy = "Above 60 the server needs much more processor time, and this computer has few cores."
    else:
        return None
    return Advice("ticks", "Ticks each second", str(intRate), str(tuning.NORMAL), strWhy, dicSpeed={"intTickRate": 0})


def _strained(objComputer: Computer, objNow: Now) -> str:
    """Why the server should get less to do. Empty when it has no trouble."""
    objSlow = _behind(objNow)
    if objSlow is not None:
        return f"The server reached {objSlow.dblFps:.0f} of {objSlow.intTickRate} ticks each second while people played."
    if objComputer.intCores < _CORES:
        return f"This computer has {count(objComputer.intCores, 'core')}, and Pocketpair asks for {_CORES}."
    return ""


def _workers(objComputer: Computer, objNow: Now) -> Advice | None:
    """Pals at work are what loads the processor most. Lowering their number is the one thing here that can lose Pals."""
    strReason = _strained(objComputer, objNow)
    intBest = _WORKERS if strReason else _MANY_WORKERS
    if objNow.intWorkers <= intBest or not (strReason or objNow.intBases * objNow.intWorkers >= 100 * objComputer.intCores):
        return None
    strBases = (
        f" With {count(objNow.intBases, 'base')} that is up to {objNow.intBases * objNow.intWorkers} Pals."
        if (objNow.intBases)
        else ""
    )
    return Advice(
        "workers",
        "Pals at work in each base",
        str(objNow.intWorkers),
        str(intBest),
        f"{strReason} Every 100 Pals at work take a quarter to half a core, also when nobody is near.{strBases}".strip(),
        "The game deletes every Pal above the new number. Everybody has to move the extra ones into the Palbox first.",
        dicWorld={"BaseCampWorkerMaxNum": str(intBest)},
    )


def _distance(objComputer: Computer, objNow: Now) -> Advice | None:
    """How far away Pals are still sent to a player."""
    strReason = _strained(objComputer, objNow)
    if not strReason or objNow.dblDistance <= _NEAR:
        return None
    return Advice(
        "distance",
        "Pal sync distance",
        f"{objNow.dblDistance / 100:.0f} m",
        f"{_NEAR // 100} m",
        f"{strReason} Players then see Pals a little later, and the server has less to send.",
        dicWorld={"ServerReplicatePawnCullDistance": f"{_NEAR}.000000"},
    )


def _priority(objComputer: Computer, objWish: Wish, objNow: Now) -> Advice | None:
    """A game on the same computer should not have to wait for the server."""
    if not (objComputer.blnWindows and objWish.blnPlaysHere) or objNow.strPriority == "normal":
        return None
    return Advice(
        "priority",
        "Priority",
        {"above": "Above normal", "high": "High"}.get(objNow.strPriority, objNow.strPriority),
        "Normal",
        "You play on this computer too. With a higher priority the server can make your own game stutter.",
        dicStart={"strPriority": "normal"},
    )


def _notes(objComputer: Computer, objNow: Now) -> list[tuple[str, str]]:
    """What only another part in the computer can change."""
    lstNotes = []
    if objComputer.blnSpins:
        lstNotes.append(
            (
                "The disk",
                "The server is on a hard disk with spinning plates. Pocketpair warns that slow disks can damage a world, "
                "so move the server to an SSD if you can.",
            )
        )
    if objComputer.intCores < _CORES:
        lstNotes.append(("The processor", f"It has {count(objComputer.intCores, 'core')}. Pocketpair asks for {_CORES}."))
    # A computer with 16 GB says a little less, because some of it belongs to the hardware.
    if objComputer.dblMemory < 15:
        lstNotes.append(
            (
                "The memory",
                f"There are {gigabytes(objComputer.dblMemory)} in this computer. Pocketpair asks for 16 GB, and says that "
                "with 8 GB the server starts but can run out of it.",
            )
        )
    return lstNotes


# With a real server


def this_computer(objEngine: Engine) -> Computer:
    """What is in this computer, and what kind of disk the server is on."""
    objLayout = objEngine.objLayout
    return Computer(
        dblMemory=psutil.virtual_memory().total / GB,
        intCores=psutil.cpu_count(logical=False) or psutil.cpu_count() or 1,
        blnWindows=WINDOWS,
        blnSpins=disks.spins(objLayout.pthRoot) if objLayout is not None else None,
    )


def wish(objEngine: Engine) -> Wish:
    """What the user wants. Servers on this computer are counted when nobody typed a number."""
    objSize = objEngine.settings.objSize
    return Wish(objSize.intPeople, objSize.blnPlaysHere, objSize.intServers or 1 + len(paths.profiles()))


def now(objEngine: Engine) -> Now:
    """How the server is set up, with changes that wait for the next start counted as made."""
    objSettings, objWorld, objTuning = objEngine.settings, objEngine.objWorld, objEngine.objTuning
    dicWorld = objWorld.raw() if objWorld is not None else {}
    objMetrics = objEngine.objSnapshot.objMetrics

    def number(strKey: str, dblElse: float) -> float:
        """One number from the world settings, or what the game takes when it cannot be read."""
        try:
            return float(dicWorld.get(strKey, dblElse))
        except ValueError:
            return dblElse

    return Now(
        intMost=int(number("ServerPlayerMaxNum", MOST_PLAYERS)),
        intWorkers=int(number("BaseCampWorkerMaxNum", _WORKERS)),
        intBases=objMetrics.intBases if objMetrics is not None else 0,
        dblDistance=number("ServerReplicatePawnCullDistance", _FAR),
        intTickRate=objTuning.wanted().intTickRate if objTuning is not None else 0,
        strPriority=objSettings.objServer.objLaunch.strPriority,
        blnMemoryGuard=objEngine.objFeatures.is_on("memory_guard"),
        dblMemoryLimit=objSettings.objMemory.dblLimitGb,
        blnRestarts=objEngine.objFeatures.is_on("scheduled_restart"),
        blnSleeps=objEngine.objFeatures.is_on("sleep"),
        lstSpeeds=objEngine.objSpeeds.rows(),
        lstNeeds=objEngine.objNeeds.rows(),
    )


def size_up(objEngine: Engine) -> Fit:
    """Looks at this computer and this server."""
    return look(this_computer(objEngine), wish(objEngine), now(objEngine))


def room_left(objEngine: Engine) -> int:
    """How many more servers like this one fit into the memory of this computer while all of them are busy."""
    from .another import servers

    objComputer, objFit = this_computer(objEngine), size_up(objEngine)
    dblFree = objComputer.room(objEngine.settings.objSize.blnPlaysHere, 1)
    for objSettings, pthRoot in servers():
        if objSettings.objServer.strFolder:
            objThere = Now(lstNeeds=NeedLog(pthRoot / "needs.json").rows())
            dblFree -= look(objComputer, Wish(objSettings.objSize.intPeople), objThere).dblBusy
    return max(0, int(dblFree / objFit.dblBusy))


def use(objEngine: Engine, lstAdvice: Sequence[Advice]) -> tuple[bool, Advice]:
    """Changes what the advice says.

    Returns whether that is in place already, because a running server takes some of it at its next start, and an
    advice that puts everything back the way it was.
    """
    objSettings = objEngine.settings
    objLaunch = objSettings.objServer.objLaunch
    dicWorld = {strKey: strValue for objItem in lstAdvice for strKey, strValue in objItem.dicWorld.items()}
    dicSpeed = {strKey: varValue for objItem in lstAdvice for strKey, varValue in objItem.dicSpeed.items()}
    dicStart = {strKey: varValue for objItem in lstAdvice for strKey, varValue in objItem.dicStart.items()}
    dicFeatures = {strId: blnOn for objItem in lstAdvice for strId, blnOn in objItem.dicFeatures.items()}
    dblLimit = max((objItem.dblMemoryLimit for objItem in lstAdvice), default=0.0)
    dicRaw = objEngine.objWorld.raw() if objEngine.objWorld is not None else {}
    objTuning = objEngine.objTuning
    objBefore = Advice(
        "before",
        "",
        "",
        "",
        "",
        dicWorld={strKey: dicRaw[strKey] for strKey in dicWorld if strKey in dicRaw},
        dicSpeed={"intTickRate": objTuning.wanted().intTickRate} if dicSpeed and objTuning is not None else {},
        dicStart={strKey: getattr(objLaunch, strKey) for strKey in dicStart},
        dblMemoryLimit=objSettings.objMemory.dblLimitGb if dblLimit else 0.0,
        dicFeatures={strId: bool(objSettings.dicFeatures.get(strId)) for strId in dicFeatures},
    )
    # The files come first: when the server is busy they refuse, and then nothing at all has changed.
    blnNow = objEngine.change_world_settings(dicWorld) if dicWorld else True
    blnNow = (objEngine.change_tuning(dicSpeed) if dicSpeed else True) and blnNow
    for strKey, varValue in dicStart.items():
        setattr(objLaunch, strKey, varValue)
        blnNow = blnNow and not objEngine.objSnapshot.running
    if dblLimit:
        objSettings.objMemory.dblLimitGb = dblLimit
    objSettings.dicFeatures.update(dicFeatures)
    objEngine.save_settings()
    return blnNow, objBefore
