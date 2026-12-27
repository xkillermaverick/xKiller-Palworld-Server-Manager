"""How fast the server runs, through the game engine's own settings file, and what each speed did on this PC."""

from __future__ import annotations

import contextlib
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from . import ini
from .files import plain_name, read_json, write_atomic, write_json
from .layout import ServerLayout

NET = "/Script/OnlineSubsystemUtils.IpNetDriver"
_EPIC = "/Script/SocketSubsystemEpic.EpicNetDriver"
_PLAYER = "/Script/Engine.Player"
TICK_NAMES = ("NetServerMaxTickRate", "LanServerMaxTickRate")

NORMAL = 60
RATES = (30, 45, 60, 75, 90, 120)
LOWEST, HIGHEST = 10, 240

# The block that hosting companies hand out against rubber-banding, without the parts that only draw pictures.
_RAISED = "104857600"
_NETWORK = (
    (NET, ("MaxClientRate", "MaxInternetClientRate")),
    (_EPIC, ("MaxClientRate", "MaxInternetClientRate")),
    (_PLAYER, ("ConfiguredInternetSpeed", "ConfiguredLanSpeed")),
)


def _whole(strRaw: str | None) -> int:
    """Reads a whole number and takes 0 for anything else."""
    try:
        return int(float(strRaw or 0))
    except (ValueError, OverflowError):
        return 0


@dataclass(frozen=True, slots=True)
class Tuning:
    """The two speed settings of Engine.ini."""

    # 0 leaves the server at its own 60.
    intTickRate: int = 0
    blnRaisedData: bool = False


def read(strText: str) -> Tuning:
    """Reads the speed settings from the text of the file."""
    dicNames = {strName.lower(): strValue for strName, strValue in ini.section_values(strText, NET).items()}
    intData = max(
        _whole(strValue)
        for strSection, tupKeys in _NETWORK
        for strValue in ("0", *(ini.section_values(strText, strSection).get(strKey) for strKey in tupKeys))
    )
    return Tuning(_whole(dicNames.get(TICK_NAMES[0].lower())), intData > 1_000_000)


def change(strText: str, dicChanges: Mapping[str, object]) -> str:
    """Changes the speed settings in the text and leaves the rest alone."""
    if "intTickRate" in dicChanges:
        intRate = int(dicChanges["intTickRate"])  # type: ignore[call-overload]
        if intRate and not LOWEST <= intRate <= HIGHEST:
            raise ValueError(f"The server speed must be between {LOWEST} and {HIGHEST}.")
        strText = ini.change_section(strText, NET, dict.fromkeys(TICK_NAMES, str(intRate) if intRate else None))
    if "blnRaisedData" in dicChanges:
        strValue = _RAISED if dicChanges["blnRaisedData"] else None
        for strSection, tupKeys in _NETWORK:
            strText = ini.change_section(strText, strSection, dict.fromkeys(tupKeys, strValue))
    return strText


def misplaced(strText: str) -> int:
    """A tick rate that was pasted under the wrong heading, where the engine never looks. 0 when there is none."""
    strSection, intFound = "", 0
    for strLine in strText.splitlines():
        strLine = strLine.strip()
        if strLine.startswith("[") and strLine.endswith("]"):
            strSection = strLine[1:-1].strip().lower()
        elif strLine.lower().startswith(TICK_NAMES[0].lower() + "=") and strSection not in (NET.lower(), _EPIC.lower()):
            intFound = _whole(strLine.partition("=")[2].partition(";")[0])
    return intFound


def put_right(strText: str) -> str:
    """Move a misplaced tick rate to where the engine reads it."""
    intRate = misplaced(strText)
    lstKept, strSection = [], ""
    for strLine in strText.splitlines():
        strBare = strLine.strip()
        if strBare.startswith("[") and strBare.endswith("]"):
            strSection = strBare[1:-1].strip().lower()
        strName = strBare.partition("=")[0].strip().lower()
        if strName in {strItem.lower() for strItem in TICK_NAMES} and strSection not in (NET.lower(), _EPIC.lower()):
            continue
        lstKept.append(strLine)
    strText = "\n".join(lstKept) + "\n"
    if read(strText).intTickRate or not LOWEST <= intRate <= HIGHEST:
        return strText
    return change(strText, {"intTickRate": intRate})


class EngineConfig:
    """Engine.ini. Changes made while the server runs are kept aside, like those to the world settings."""

    def __init__(self, objLayout: ServerLayout, pthWaitingFile: Path) -> None:
        """Looks after Engine.ini and the changes that wait for the server to stop."""
        self.pthLocation = objLayout.config / "Engine.ini"
        self._strServer = str(objLayout.pthRoot)
        self._pthWaitingFile = pthWaitingFile
        self.dicWaiting: dict[str, object] = {}
        varStored = read_json(pthWaitingFile)
        if (
            isinstance(varStored, dict)
            and varStored.get("server") == self._strServer
            and isinstance(varStored.get("changes"), dict)
        ):
            dicSaved = varStored["changes"]
            self.dicWaiting = {
                strName: dicSaved[plain_name(strName)] for strName in Tuning.__slots__ if plain_name(strName) in dicSaved
            }

    def text(self) -> str:
        """The text of the file, or nothing when there is none."""
        try:
            return ini.read_text(self.pthLocation)[0]
        except OSError:
            return ""

    def now(self) -> Tuning:
        """What the file says, which is what the next start would use without the waiting changes."""
        return read(self.text())

    def wanted(self) -> Tuning:
        """The settings as they will be once the waiting changes are written."""
        objNow = self.now()
        return Tuning(
            int(self.dicWaiting.get("intTickRate", objNow.intTickRate)),  # type: ignore[call-overload]
            bool(self.dicWaiting.get("blnRaisedData", objNow.blnRaisedData)),
        )

    def hold(self, dicChanges: Mapping[str, object]) -> None:
        """Keeps changes for the next time the server stops."""
        objNow = self.now()
        self.dicWaiting = {
            strKey: varValue
            for strKey, varValue in {**self.dicWaiting, **dicChanges}.items()
            if getattr(objNow, strKey) != varValue
        }
        self._store()

    def write(self, dicChanges: Mapping[str, object]) -> None:
        """Write now. Only call this while the server is stopped."""
        try:
            strText, strEncoding = ini.read_text(self.pthLocation)
        except FileNotFoundError:
            strText, strEncoding = "", "utf-8"
        else:
            with contextlib.suppress(OSError):
                self.pthLocation.with_name("Engine.ini.previous").write_bytes(self.pthLocation.read_bytes())
        strNewline = "\r\n" if "\r\n" in strText else "\n"
        strNew = change(put_right(strText) if misplaced(strText) else strText, {**self.dicWaiting, **dicChanges})
        self.pthLocation.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(self.pthLocation, strNew.replace("\n", strNewline).encode(strEncoding))
        self.dicWaiting = {}
        self._store()

    def apply_waiting(self) -> None:
        """Writes the changes that were waiting."""
        if self.dicWaiting:
            self.write({})

    def discard_waiting(self) -> None:
        """Forgets the changes that were waiting."""
        self.dicWaiting = {}
        self._store()

    def _store(self) -> None:
        """Keeps the waiting changes in a file, so that closing the app does not lose them."""
        if self.dicWaiting:
            dicSaved = {plain_name(strName): varValue for strName, varValue in self.dicWaiting.items()}
            write_json(self._pthWaitingFile, {"server": self._strServer, "changes": dicSaved})
        else:
            with contextlib.suppress(OSError):
                self._pthWaitingFile.unlink()


@dataclass(slots=True)
class Speed:
    """Averages for one tick rate."""

    intTickRate: int
    intReadings: int = 0
    dblFps: float = 0.0
    dblCpu: float = 0.0
    dblPlayers: float = 0.0

    @property
    def hours(self) -> float:
        """How many hours were measured at this speed."""
        return self.intReadings * SpeedLog.STEP / 3600


class SpeedLog:
    """Whether 120 beats 60 depends on the PC and the world, so this keeps what really happened at each."""

    STEP = 15.0
    SETTLE = 180.0
    KEEP_EVERY = 300.0

    def __init__(self, pthLocation: Path) -> None:
        """Reads what was measured before."""
        self._pthLocation = pthLocation
        self._dicRows: dict[int, Speed] = {}
        self._dblLast = self._dblKept = 0.0
        varStored = read_json(pthLocation)
        for varRaw in varStored if isinstance(varStored, list) else ():
            with contextlib.suppress(TypeError, ValueError):
                objRow = Speed(
                    int(varRaw["rate"]),
                    int(varRaw["readings"]),
                    *(float(varRaw[strKey]) for strKey in ("fps", "cpu", "players")),
                )
                if objRow.intReadings > 0:
                    self._dicRows[objRow.intTickRate] = objRow

    def note(
        self, dblStarted: float, intRate: int, dblFps: float, dblCpu: float, intPlayers: int, dblAt: float | None = None
    ) -> None:
        """The first minutes after a start are left out, because loading the world is not normal play."""
        dblAt = time.time() if dblAt is None else dblAt
        if dblAt - dblStarted < self.SETTLE or 0 <= dblAt - self._dblLast < self.STEP - 0.5 or dblFps <= 0:
            return
        self._dblLast = dblAt
        objRow = self._dicRows.setdefault(intRate, Speed(intRate))
        objRow.intReadings += 1
        objRow.dblFps += (dblFps - objRow.dblFps) / objRow.intReadings
        objRow.dblCpu += (dblCpu - objRow.dblCpu) / objRow.intReadings
        objRow.dblPlayers += (intPlayers - objRow.dblPlayers) / objRow.intReadings
        if not 0 <= dblAt - self._dblKept < self.KEEP_EVERY:
            self._dblKept = dblAt
            self.keep()

    def rows(self) -> list[Speed]:
        """One row for every speed that was used, slowest first."""
        return [self._dicRows[intRate] for intRate in sorted(self._dicRows)]

    def keep(self) -> None:
        """Writes what was measured."""
        with contextlib.suppress(OSError):
            write_json(
                self._pthLocation,
                [
                    {
                        "rate": objRow.intTickRate,
                        "readings": objRow.intReadings,
                        "fps": round(objRow.dblFps, 2),
                        "cpu": round(objRow.dblCpu, 2),
                        "players": round(objRow.dblPlayers, 2),
                    }
                    for objRow in self.rows()
                ],
            )

    def clear(self) -> None:
        """Forgets everything that was measured."""
        self._dicRows.clear()
        with contextlib.suppress(OSError):
            self._pthLocation.unlink()
