"""Runs the server in a container, with Docker or Podman.

The image comes from thijsvanloef/palworld-server-docker (MIT). It has everything the server for Linux needs, and a
translator for ARM processors. Only the server's folder is shared with it, so the rest of the computer stays out of
reach. The server is started directly, without the image's own start script, because that would overwrite the settings.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path, PurePosixPath

import psutil

from .. import packages
from ..download import DownloadError, fetch_json
from ..files import write_atomic
from ..layout import LINUX, MAC, SERVER_APP, WINDOWS, ServerLayout
from ..process import ServerProcess, Usage, build_arguments
from ..programs import ProgramError, run_long
from ..settings import LaunchSettings, WaySettings
from ..steamcmd import SteamCmd, SteamError, check_space
from ..tasks import Task
from .base import WayError, arm, ask, last_line, program

IMAGE = "docker.io/thijsvanloef/palworld-server-docker:latest"
IMAGE_PAGE = "https://github.com/thijsvanloef/palworld-server-docker"
INSIDE = "/palworld"
BUILD_LIST = f"https://api.steamcmd.net/v1/info/{SERVER_APP}"
TOOLS = ("docker", "podman")
_PLACES = {
    "docker": (
        "/usr/local/bin/docker",
        "/opt/homebrew/bin/docker",
        "~/.docker/bin/docker",
        r"%ProgramFiles%\Docker\Docker\resources\bin\docker.exe",
    ),
    "podman": ("/opt/podman/bin/podman", "/opt/homebrew/bin/podman", r"%ProgramFiles%\RedHat\Podman\podman.exe"),
}
_PODMAN_HELPERS = ("/usr/libexec/podman/catatonit", "/usr/lib/podman/catatonit", "/usr/local/libexec/podman/catatonit")
_STEAM_INSIDE = "/home/steam/steamcmd"
_NAME = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,120}")
_IMAGE_NAME = re.compile(r"[a-z0-9][a-zA-Z0-9_./:@-]{0,250}")
_SIZES = {"b": 1, "kb": 1000, "mb": 1000**2, "gb": 1000**3, "kib": 1024, "mib": 1024**2, "gib": 1024**3}
# How long an answer from the tool is trusted. Asking starts a program each time, so it is not done all the time.
_FRESH = 3.0


def find_tool(strWanted: str = "") -> str:
    """The program for containers: the one the user chose, or the first one that is here."""
    for strName in (strWanted,) if strWanted in TOOLS else TOOLS:
        if strFound := program(strName, *_PLACES[strName]):
            return strFound
    return ""


def package(strTool: str) -> packages.Package:
    """How a tool is installed here."""
    return packages.PODMAN if strTool == "podman" else packages.DOCKER


class Tool:
    """Docker or Podman. Both understand the same commands."""

    def __init__(self, strProgram: str) -> None:
        """Uses this program."""
        self.strProgram = strProgram
        self.blnPodman = "podman" in Path(strProgram).stem.lower()
        self._blnOwnUser: bool | None = None

    def ask(self, *tupWords: str, dblLimit: float = 20) -> tuple[int, str]:
        """Runs one command."""
        return ask([self.strProgram, *tupWords], dblLimit=dblLimit)

    def problem(self) -> str:
        """Why no container can be started, or nothing."""
        try:
            intCode, strOutput = self.ask("info", "--format", "{{json .}}")
        except WayError as excError:
            return str(excError)
        if intCode == 0 and "Cannot connect" not in strOutput:
            return ""
        if "permission denied" in strOutput.lower():
            strUser = os.environ.get("USER", "your-name")
            return (
                "This user may not use Docker. Open a terminal, run: sudo usermod -aG docker "
                f"{strUser} and sign in to the computer again. Podman works without this."
            )
        if WINDOWS or MAC:
            strOpen = "run: podman machine start" if self.blnPodman else "open Docker Desktop and wait until it says it runs"
            return f"The program for containers is not running. To start it, {strOpen}."
        if self.blnPodman:
            return f"Podman does not work here: {last_line(strOutput)}"
        return "Docker is not running. Open a terminal and run: sudo systemctl enable --now docker"

    def wake(self, objTask: Task) -> None:
        """Starts the small Linux that containers need on Windows and on a Mac. Docker brings a program for that."""
        if self.blnPodman:
            objTask.update("Starting Podman, which takes a few minutes the first time")
            _, strMachines = self.ask("machine", "list", "--quiet")
            tupOrder = ("machine", "start") if strMachines.strip() else ("machine", "init", "--now")
            intCode, strOutput = run_long([self.strProgram, *tupOrder], objTask, dblLimit=1800)
            if intCode and "already running" not in strOutput:
                raise ProgramError(f"Podman did not start: {last_line(strOutput)}")
            return
        objTask.update("Starting Docker Desktop")
        if WINDOWS:
            strDesktop = program("Docker Desktop.exe", r"%ProgramFiles%\Docker\Docker\Docker Desktop.exe")
            if not strDesktop:
                raise ProgramError("Docker Desktop was not found. Open it from the Start menu.")
            subprocess.Popen([strDesktop], creationflags=subprocess.DETACHED_PROCESS)
        else:
            intCode, strOutput = ask(["open", "-a", "Docker"])
            if intCode:
                raise ProgramError(f"Docker Desktop did not open: {last_line(strOutput)}")
        # Its first start asks for things in a window of its own, so this waits for a while.
        for _ in range(90):
            objTask.sleep(2)
            if not self.problem():
                return
        raise ProgramError("Docker Desktop is open, but it is not ready yet. It may be asking something in its window.")

    @property
    def own_user(self) -> bool:
        """Says if the tool runs as this user instead of as the administrator. Then the users inside are translated."""
        if self._blnOwnUser is None:
            if self.blnPodman:
                self._blnOwnUser = LINUX and os.geteuid() != 0
            else:
                _, strOutput = self.ask("info", "--format", "{{json .SecurityOptions}}")
                self._blnOwnUser = "rootless" in strOutput
        return self._blnOwnUser

    def as_me(self) -> list[str]:
        """The options that make files written inside belong to the user outside."""
        if not LINUX:
            return []
        strMe = f"{os.getuid()}:{os.getgid()}"
        if not self.own_user:
            return ["--user", strMe]
        # Podman can give this user the same number inside. Docker calls the user root inside instead.
        return ["--userns=keep-id", "--user", strMe] if self.blnPodman else ["--user", "0:0"]

    def tidier(self) -> list[str]:
        """The option for a small helper that passes signals on. Some Linux systems leave Podman's helper out."""
        if self.blnPodman and LINUX and not program("catatonit", *_PODMAN_HELPERS):
            return []
        return ["--init"]

    def look(self, strName: str) -> dict[str, object]:
        """Everything the tool knows about one container, or nothing when it does not exist."""
        intCode, strOutput = self.ask("inspect", "--type", "container", strName)
        if intCode:
            return {}
        try:
            varFound = json.loads(strOutput[strOutput.index("[") :])
            return varFound[0] if isinstance(varFound[0], dict) else {}
        except (ValueError, LookupError):
            return {}

    def measure(self, strName: str) -> Usage:
        """The processor and memory use of one container, as the tool sees it."""
        _, strOutput = self.ask("stats", "--no-stream", "--format", "{{.CPUPerc}}|{{.MemUsage}}", strName)
        mchFound = re.search(r"([\d.]+)%\|\s*([\d.]+)\s*([a-zA-Z]+)", strOutput)
        if mchFound is None:
            return Usage(0.0, 0)
        dblShare = float(mchFound[1]) / (psutil.cpu_count() or 1)
        return Usage(round(dblShare, 1), int(float(mchFound[2]) * _SIZES.get(mchFound[3].lower(), 1)))


def started(dicLook: dict[str, object]) -> bool:
    """Says if a container runs, from what the tool knows about it."""
    varState = dicLook.get("State")
    return isinstance(varState, dict) and varState.get("Running") is True


def started_when(dicLook: dict[str, object]) -> float | None:
    """The moment a container started."""
    varState = dicLook.get("State")
    try:
        # Python reads at most six digits behind the second, and Docker writes nine.
        strText = re.sub(r"(\.\d{6})\d+", r"\1", str(varState["StartedAt"]))  # type: ignore[index]
        return datetime.fromisoformat(strText).timestamp()
    except (KeyError, TypeError, ValueError):
        return None


def game_inside(dicLook: dict[str, object]) -> psutil.Process | None:
    """The server's process in a container, on Linux, where it can be seen from outside."""
    varState = dicLook.get("State")
    varPid = varState.get("Pid") if isinstance(varState, dict) else None
    if not LINUX or not isinstance(varPid, int) or not varPid:
        return None
    try:
        prcFirst = psutil.Process(varPid)
        lstGames = [
            prcItem
            for prcItem in (prcFirst, *prcFirst.children(recursive=True))
            if "palserver-" in " ".join([prcItem.name(), *prcItem.cmdline()[:2]]).lower()
        ]
        return max(lstGames, key=lambda prcItem: prcItem.memory_info().rss) if lstGames else None
    except psutil.Error:
        return None


class ContainerServer(ServerProcess):
    """The server for Linux in a container of its own, which is gone again when the server stops."""

    dblPatience = 60.0

    def __init__(self, objLayout: ServerLayout, pthLogFolder: Path, objWay: WaySettings) -> None:
        """Looks after the container that belongs to one server folder."""
        super().__init__(objLayout, pthLogFolder)
        strTool = find_tool(objWay.strTool)
        self.objTool = Tool(strTool) if strTool else None
        self.strWantedTool = objWay.strTool
        self.strImage = objWay.strImage.strip() or IMAGE
        strMark = hashlib.sha256(os.path.normcase(str(objLayout.pthRoot)).encode()).hexdigest()[:10]
        self.strName = f"xkiller-palworld-{strMark}"
        # More options for the tool. The tests use this.
        self.lstMore: list[str] = []
        self._dicLook: dict[str, object] = {}
        self._dblLookedAt = 0.0
        self._objUsage: Usage | None = None

    def _look(self, *, blnNow: bool = False) -> dict[str, object]:
        """What the tool knows about the container, asked again only when the last answer is old."""
        if self.objTool is None:
            return {}
        if blnNow or time.monotonic() - self._dblLookedAt > _FRESH:
            try:
                self._dicLook = self.objTool.look(self.strName)
            except WayError:
                self._dicLook = {}
            self._dblLookedAt = time.monotonic()
        return self._dicLook

    def running(self) -> bool:
        """Says if the container runs."""
        if self._prcServer is not None and super().find() is not None:
            return True
        if self._prcChild is not None and self._prcChild.poll() is not None:
            # The tool ends together with the container, so there is nothing to ask.
            self._dicLook, self._dblLookedAt = {}, time.monotonic()
            self._prcServer = None
            return False
        return started(self._look())

    def find(self) -> psutil.Process | None:
        """The server's process, where this computer can see it."""
        if self._prcServer is not None and self._alive(self._prcServer):
            return self._prcServer
        self._prcServer = game_inside(self._look()) if started(self._look()) else None
        return self._prcServer

    @staticmethod
    def _alive(prcServer: psutil.Process) -> bool:
        """Says if a process still runs."""
        try:
            return prcServer.is_running() and prcServer.status() != psutil.STATUS_ZOMBIE
        except psutil.Error:
            return False

    def problem(self) -> str:
        """Why no container can be started, or nothing."""
        if self.objTool is None:
            strTool = self.strWantedTool.capitalize() or "Docker or Podman"
            return f"{strTool} is not on this computer yet. Server setup, How it runs can install it."
        if not _IMAGE_NAME.fullmatch(self.strImage):
            return "The name of the image has letters in it that no image has."
        if ":" in str(self.objLayout.pthRoot)[2:] or "," in str(self.objLayout.pthRoot):
            return "A folder with a colon or a comma in its name cannot be shared with a container."
        return self.objTool.problem()

    def get_ready(self, objTask: Task) -> None:
        """Downloads the image the first time."""
        assert self.objTool is not None
        if self.objTool.ask("image", "inspect", self.strImage)[0]:
            fetch_image(self.objTool, self.strImage, objTask)
        # One that was left behind, for example by a power cut, would be in the way.
        if not started(self._look(blnNow=True)):
            self.objTool.ask("rm", "--force", self.strName, dblLimit=60)

    def renew_image(self, objTask: Task) -> None:
        """Downloads the newest version of the image."""
        if self.objTool is None:
            raise WayError(self.problem())
        fetch_image(self.objTool, self.strImage, objTask)

    def install(self, objSteam: SteamCmd, objTask: Task, fncLine: Callable[[str], None]) -> None:
        """Installs the server's files. Where Valve's tool does not run by itself, the one in the image does it."""
        if isinstance(objSteam, SteamInside):
            self.get_ready(objTask)
            objSteam.objServer = self
        super().install(objSteam, objTask, fncLine)

    def close(self) -> None:
        """Asks the server in the container to close, the way Ctrl+C does."""
        if self.objTool is not None:
            self.objTool.ask("kill", "--signal", "INT", self.strName)
            self._dblLookedAt = 0.0

    def kill(self) -> None:
        """Ends the container at once."""
        if self.objTool is not None:
            self.objTool.ask("kill", self.strName, dblLimit=60)
            self.objTool.ask("rm", "--force", self.strName, dblLimit=60)
        self._prcServer = None
        self._dicLook, self._dblLookedAt = {}, time.monotonic()
        self._reap()

    def usage(self) -> Usage | None:
        """Measures the server itself on Linux, and asks the tool everywhere else."""
        if not self.running():
            self._objUsage = None
            return None
        if (objUsage := super().usage()) is not None:
            return objUsage
        if self.objTool is not None and (self._objUsage is None or time.monotonic() - self._dblMeasuredAt > 10):
            self._dblMeasuredAt = time.monotonic()
            try:
                self._objUsage = self.objTool.measure(self.strName)
            except WayError:
                self._objUsage = self._objUsage or Usage(0.0, 0)
        return self._objUsage

    _dblMeasuredAt = 0.0

    def started_at(self) -> float | None:
        """The moment the server started."""
        return super().started_at() or started_when(self._look())

    def command(self, objLaunch: LaunchSettings, *, blnMapData: bool = False) -> list[str]:
        """The full command, with everything the container may use."""
        strTool = self.objTool.strProgram if self.objTool else (self.strWantedTool or TOOLS[0])
        lstWords = build_arguments(objLaunch, blnMapData=blnMapData)
        strGame = str(PurePosixPath(INSIDE, *self.objLayout.console_binary.relative_to(self.objLayout.pthRoot).parts))
        lstStart = ["/bin/sh", "-c", _start_line(strGame), "palworld", "Pal", *lstWords]
        return [
            strTool,
            "run",
            "--rm",
            *(self.objTool.tidier() if self.objTool else ["--init"]),
            f"--name={self.strName}",
            f"--volume={self.objLayout.pthRoot}:{INSIDE}",
            f"--workdir={INSIDE}",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--log-driver=none",
            # What it says goes to this app's log file, and the clock is this computer's.
            f"--env=TZ={_clock()}",
            "--env=HOME=/tmp/home",
            *(self.objTool.as_me() if self.objTool else []),
            *self._doors(objLaunch),
            *self._cores(objLaunch),
            *self.lstMore,
            f"--entrypoint={lstStart[0]}",
            self.strImage,
            *lstStart[1:],
        ]

    def _doors(self, objLaunch: LaunchSettings) -> list[str]:
        """The way in for players. Control connections stay on this computer."""
        if LINUX:
            return ["--network=host"]
        lstInner = [f"--publish=127.0.0.1:{intPort}:{intPort}/tcp" for intPort in self.tupInnerPorts]
        return [f"--publish={objLaunch.intPort}:{objLaunch.intPort}/udp", *lstInner]

    @staticmethod
    def _cores(objLaunch: LaunchSettings) -> list[str]:
        """How much of the processor the container may use."""
        intTotal = psutil.cpu_count() or 1
        # On Linux the limit is set on the server's process, like for a server without a container.
        return [f"--cpus={objLaunch.intCores}"] if not LINUX and 0 < objLaunch.intCores < intTotal else []

    def _arrange(self, lstCommand: list[str], dicExtra: dict[str, str]) -> tuple[list[str], dict[str, str]]:
        """What the server has to be told goes into the container instead of to the tool."""
        self._dicLook, self._dblLookedAt = {}, 0.0
        strRoot = str(self.objLayout.pthRoot.resolve())
        lstMore = []
        for strName, strValue in dicExtra.items():
            strInside = strValue.replace(strRoot, INSIDE).replace("\\", "/") if strRoot in strValue else strValue
            # The word is read by the start line inside, so that the tools around the server do not load it too.
            lstMore.append(f"--env=XK_{strName}={strInside}")
        intAt = next(intAt for intAt, strWord in enumerate(lstCommand) if strWord.startswith("--entrypoint"))
        return [*lstCommand[:intAt], *lstMore, *lstCommand[intAt:]], {}


# Slower and exact, instead of fast with crashes now and then. These are the ones people with ARM servers settled on.
_TRANSLATOR = " ".join(
    f"BOX64_DYNAREC_{strName}={intValue}"
    for strName, intValue in {
        "BIGBLOCK": 0,
        "SAFEFLAGS": 2,
        "STRONGMEM": 3,
        "FASTROUND": 0,
        "FASTNAN": 0,
        "X87DOUBLE": 1,
    }.items()
)


def _start_line(strGame: str) -> str:
    """The start inside the container. On ARM processors a translator runs the server, as in the image's own script."""
    strLibrary = f"{_STEAM_INSIDE}/linux64"
    return (
        'mkdir -p "$HOME/.steam/sdk64"; '
        f'ln -sf {strLibrary}/steamclient.so "$HOME/.steam/sdk64/steamclient.so" 2>/dev/null; '
        f"export LD_LIBRARY_PATH={strLibrary}; "
        "if command -v box64 >/dev/null 2>&1; then "
        f'export {_TRANSLATOR} BOX64_LD_PRELOAD="$XK_LD_PRELOAD"; exec box64 {strGame} "$@"; fi; '
        f'if [ -n "$XK_LD_PRELOAD" ]; then export LD_PRELOAD="$XK_LD_PRELOAD"; fi; exec {strGame} "$@"'
    )


def _clock() -> str:
    """This computer's time zone in the short form every Linux understands, for example <-06>6."""
    objAway = datetime.now().astimezone().utcoffset() or timedelta()
    intMinutes = round(objAway.total_seconds() / 60)
    intHours, intRest = divmod(abs(intMinutes), 60)
    strRest = f":{intRest:02}" if intRest else ""
    # The number says how far UTC is away, so its sign is the other way round.
    strName, strSign = ("+", "-") if intMinutes > 0 else ("-", "")
    return f"<{strName}{intHours:02}{strRest[1:]}>{strSign}{intHours}{strRest}"


def fetch_image(objTool: Tool, strImage: str, objTask: Task) -> None:
    """Downloads an image, which can be stopped halfway."""
    objTask.update("Downloading the container, about 1 GB")
    try:
        intCode, strOutput = run_long([objTool.strProgram, "pull", strImage], objTask, dblLimit=7200)
    except ProgramError as excError:
        raise WayError(f"The container could not be downloaded. {excError}") from excError
    if intCode:
        raise WayError(f"The container could not be downloaded: {last_line(strOutput)}")


class SteamInside(SteamCmd):
    """The download tool from the image, for computers Valve's own does not run on: a Mac, or an ARM processor.

    On a normal processor that is SteamCMD. On ARM it is DepotDownloader, because SteamCMD stops halfway in the
    translator there. The image's own scripts do the same.
    """

    objServer: ContainerServer | None = None

    @property
    def installed(self) -> bool:
        """It is part of the image, so there is nothing to set up."""
        return True

    def ensure(self, objTask: Task) -> None:
        """Nothing to download here."""

    def _command(self, lstArguments: list[str]) -> list[str]:
        """Starts the tool with the server's folder shared."""
        strRoot = str(self._server().objLayout.pthRoot)
        intUser, intGroup = (os.getuid(), os.getgid()) if not WINDOWS else (1000, 1000)
        objTool = self._tool()
        lstMe = ["--userns=keep-id", "--user", "0:0"] if objTool.blnPodman and objTool.own_user else []
        return self._inside(
            [f"--env=PUID={intUser or 1000}", f"--env=PGID={intGroup or 1000}", *lstMe],
            [
                "/bin/sh",
                "-c",
                f'export LD_LIBRARY_PATH={_STEAM_INSIDE}/linux64; exec {_STEAM_INSIDE}/steamcmd.sh "$@"',
                "steamcmd",
                *[INSIDE if strWord == strRoot else strWord for strWord in lstArguments],
            ],
        )

    def _server(self) -> ContainerServer:
        """The server this downloads for."""
        if self.objServer is None:
            raise SteamError("The newest version can be looked up after the server is installed.")
        return self.objServer

    def _tool(self) -> Tool:
        """The program for containers."""
        objTool = self._server().objTool
        if objTool is None:
            raise SteamError(self._server().problem())
        return objTool

    def _inside(self, lstOptions: list[str], lstWords: list[str]) -> list[str]:
        """A command that runs something in the image and is gone afterwards."""
        objServer, objTool = self._server(), self._tool()
        return [
            objTool.strProgram,
            "run",
            "--rm",
            *objTool.tidier(),
            f"--name={objServer.strName}-steam",
            f"--volume={objServer.objLayout.pthRoot}:{INSIDE}",
            *lstOptions,
            objServer.strImage,
            *lstWords,
        ]

    def install(
        self, objLayout: ServerLayout, objTask: Task, fncLine: Callable[[str], None], *, blnValidate: bool = True
    ) -> None:
        """Installs or updates the server with the tool that works on this processor."""
        if not arm():
            super().install(objLayout, objTask, fncLine, blnValidate=blnValidate)
            return
        check_space(objLayout)
        strBuild = self._newest_build()

        def follow(strText: str) -> None:
            """Turns lines like "12.34% /palworld/file" into a percentage."""
            if mchFound := re.match(r"([\d.]+)%\s", strText):
                objTask.update("Downloading the server", min(float(mchFound[1]), 100.0))
            else:
                fncLine(strText)

        lstWords = ["-app", str(SERVER_APP), "-os", "linux", "-osarch", "64", "-dir", INSIDE, "-validate"]
        objTask.update("Asking Steam for the files")
        lstOptions = ["--env=HOME=/tmp", *self._tool().as_me(), "--entrypoint=DepotDownloader"]
        intCode, lstLines = self._run(lstWords, objTask, follow, lstCommand=self._inside(lstOptions, lstWords))
        if intCode or not objLayout.installed:
            raise SteamError(f"The download did not finish: {lstLines[-1] if lstLines else f'exit code {intCode}'}")
        # Steam's list of files says nothing about which of them are programs, and this tool leaves it at that.
        for pthProgram in (objLayout.console_binary, objLayout.launcher):
            pthProgram.chmod(pthProgram.stat().st_mode | 0o755)
        shutil.rmtree(objLayout.pthRoot / ".DepotDownloader", ignore_errors=True)
        _write_record(objLayout, strBuild)

    def latest_build(self, objTask: Task) -> str:
        """Asks Steam for the newest build number."""
        return self._newest_build() if arm() else super().latest_build(objTask)

    @staticmethod
    def _newest_build() -> str:
        """The newest build, from a website that passes on Steam's own answer. Nothing when it cannot be reached."""
        try:
            varAnswer = fetch_json(BUILD_LIST, dblTimeout=20)
            strBuild = str(varAnswer["data"][str(SERVER_APP)]["depots"]["branches"]["public"]["buildid"])
        except (DownloadError, LookupError, TypeError):
            return ""
        return strBuild if strBuild.isdecimal() else ""

    def _end(self, prcSteam: subprocess.Popen[bytes]) -> None:
        """Ends the container too, because it would go on without the tool that started it."""
        if self.objServer is not None and self.objServer.objTool is not None:
            self.objServer.objTool.ask("rm", "--force", f"{self.objServer.strName}-steam", dblLimit=60)
        super()._end(prcSteam)


def _write_record(objLayout: ServerLayout, strBuild: str) -> None:
    """Writes down which build is installed, where SteamCMD would. DepotDownloader does not do that."""
    pthRecord = objLayout.pthRoot / "steamapps" / f"appmanifest_{SERVER_APP}.acf"
    pthRecord.parent.mkdir(parents=True, exist_ok=True)
    dicFacts = {"appid": SERVER_APP, "name": "Palworld Dedicated Server", "StateFlags": 4, "installdir": "PalServer"}
    if strBuild:
        dicFacts["buildid"] = strBuild
    strFacts = "".join(f'\t"{strName}"\t\t"{varValue}"\n' for strName, varValue in dicFacts.items())
    write_atomic(pthRecord, f'"AppState"\n{{\n{strFacts}}}\n'.encode())


def tidy_name(strName: str) -> str:
    """The name of a container, or an error in words when no container can be called that."""
    if not _NAME.fullmatch(strName):
        raise WayError("That is not a name a container can have.")
    return strName
