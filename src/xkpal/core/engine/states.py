"""What the engine tells about the server and about its work."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from ..airlock import AirlockError
from ..backup import BackupError
from ..download import DownloadError
from ..ini import IniError
from ..process import LaunchError
from ..rcon import RconError
from ..rest import Metrics, Player, RestError, ServerInfo
from ..rightsfix import RightsError
from ..steamcmd import SteamError
from ..themefile import ThemeError
from ..versions import VersionError
from ..worlds.savefile import SaveError

if TYPE_CHECKING:
    pass


PROBLEMS = (
    LaunchError,
    RestError,
    RconError,
    SteamError,
    ThemeError,
    AirlockError,
    VersionError,
    BackupError,
    DownloadError,
    IniError,
    RightsError,
    SaveError,
    OSError,
    ValueError,
)


class State(StrEnum):
    """What the server is doing right now."""

    NO_SERVER = "no_server"
    STOPPED = "stopped"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    INSTALLING = "installing"
    AWAY = "away"


class Link(StrEnum):
    """How well the app can talk to the running server."""

    OFF = "off"
    WAITING = "waiting"
    READY = "ready"
    REFUSED = "refused"


class Busy(RuntimeError):
    """Another job is still running."""


class Held(Busy):
    """The owner paused the server. Everything that starts it by itself waits, as it does for a job."""


@dataclass(frozen=True, slots=True)
class TaskView:
    """The running job, in the form the window shows."""

    strName: str
    strDetail: str
    dblPercent: float | None
    blnCanCancel: bool


@dataclass(frozen=True, slots=True)
class Ended:
    """The last job that ended, and what went wrong with it."""

    intNumber: int = 0
    strName: str = ""
    strProblem: str = ""


@dataclass(frozen=True, slots=True)
class Snapshot:
    """Everything known about the server at one moment. A new one is made every few seconds."""

    enmState: State = State.NO_SERVER
    enmLink: Link = Link.OFF
    dblStartedAt: float | None = None
    dblSilentSince: float = 0.0  # Since when a running server has not answered. 0 while it does.
    dblCpu: float = 0.0
    intMemory: int = 0
    objInfo: ServerInfo | None = None
    objMetrics: Metrics | None = None
    tupPlayers: tuple[Player, ...] | None = None
    objTask: TaskView | None = None
    dblRestartAt: float | None = None
    dblBackupAt: float | None = None
    intSettingsWaiting: int = 0
    blnAsleep: bool = False
    # What the timetable does next: when, what, and in words.
    tupPlans: tuple[tuple[float, str, str], ...] = ()

    @property
    def running(self) -> bool:
        """Says if the server is running."""
        return self.dblStartedAt is not None

    @property
    def here(self) -> int:
        """How many players are on the server. Their names are only read while something needs them, so they don't count."""
        return self.objMetrics.intPlayers if self.objMetrics else len(self.tupPlayers or ())


@dataclass(frozen=True, slots=True)
class SettingsChanged:
    """Sent after any choice in the app is saved."""


@dataclass(frozen=True, slots=True)
class LogLine:
    """One line for the console page."""

    strText: str
