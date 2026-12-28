"""Keeps the app's own control panel open while it is wanted, and opens it again when something about it changed."""

from __future__ import annotations

import logging
from dataclasses import asdict

from .. import administrator, firewall, runtimes
from ..download import DownloadError
from ..engine import Engine
from ..events import Kind
from ..features import BaseRuntime
from ..hosting import front, tunnel
from ..hosting.door import DIRECT, QUICK, TUNNEL, Door, program_for
from ..hosting.kit import Kit, KitError
from ..hosting.makers import DOORS, Program
from ..layout import LINUX, WINDOWS
from ..site.host import Host
from ..site.server import Server
from ..tasks import Task

logApp = logging.getLogger(__name__)

# A change of any of these needs the port to be opened again. Everything else counts at once.
_DEEP = (
    "intPort",
    "strReach",
    "blnSecure",
    "strCertificate",
    "strCertificateKey",
    "lstNames",
    "lstProxies",
    "strDoor",
    "strDoorName",
    "strWebServer",
)
_TIDY = 3600.0


def _old_visual() -> bool:
    """Says if Windows lacks the newest Visual C++, which programs made with it want."""
    return WINDOWS and runtimes.version_here() < runtimes.newest()


def _needs_somebody(objProgram: Program) -> bool:
    """Says if installing a program brings up a question, which has to wait until somebody is there."""
    if objProgram in front.SERVERS and front.needs_rights():
        return True
    return objProgram.blnVisual and not administrator.all_rights() and _old_visual()


class Site(BaseRuntime):
    """Opens and closes the site."""

    def __init__(self, objEngine: Engine) -> None:
        """Nothing is open yet."""
        super().__init__(objEngine)
        self.objHost = Host(objEngine)
        self.objServer: Server | None = None
        self.objDoor = Door(Kit(objEngine.objPaths.programs), self._door_changed)
        self._strTold = ""
        self._tupDeep: tuple[object, ...] = ()
        self._dblTidyAt = 0.0
        self._dblAgainAt = 0.0

    @property
    def strProblem(self) -> str:
        """Why nobody can reach it, or nothing."""
        return self.objServer.strProblem if self.objServer is not None else ""

    def _deep(self) -> tuple[object, ...]:
        """The choices the open port was made with."""
        dicOptions = asdict(self.objHost.options)
        return tuple(str(dicOptions[strName]) for strName in _DEEP)

    def start(self) -> None:
        """Opens the site."""
        self._tupDeep = self._deep()
        self.objServer = Server(self.objHost)
        self.objServer.start()
        objOptions = self.objHost.options
        if objOptions.strDoor and self.objServer.intDoorPort:
            self.objHost.strDoorName = objOptions.strDoorName if objOptions.strDoor != QUICK else ""
            if not self.objDoor.objKit.version(program_for(objOptions.strDoor, objOptions.strWebServer)):
                self.objEngine.background(self._bring_back, "door-program")
            self.objDoor.start(
                objOptions.strDoor, objOptions.strDoorName, self.objServer.intDoorPort, objOptions.strWebServer
            )

    def _door_changed(self) -> None:
        """The address on the internet opened, closed or is another one."""
        self.objHost.strDoorName = self.objDoor.strName
        # Only one that changes at every start has to be told.
        if self.objDoor.strWay == QUICK and self.objDoor.address and self.objDoor.address != self._strTold:
            self._strTold = self.objDoor.address
            self.objEngine.announce_event(Kind.NOTE, "Your website has a new address", self._strTold)

    def set_address(
        self,
        strWay: str,
        strName: str,
        objTask: Task,
        *,
        strServer: str = "",
        strLine: str | None = None,
        blnReplace: bool = False,
    ) -> None:
        """Gets what one kind of address needs, and uses it from now on. Without one, visitors need another way in.

        ``strLine`` is the version somebody chose. Without it, what was chosen before still counts.
        """
        objOptions, objKit = self.objHost.options, self.objDoor.objKit
        objProgram = program_for(strWay, strServer or objOptions.strWebServer)
        if strWay and strLine is not None and objKit.version(objProgram) and strLine != objKit.line(objProgram):
            self.update_program(objProgram, objTask, strLine)
        elif strWay and not objKit.version(objProgram):
            self.install_program(objProgram, objTask, strLine)
        if strWay == TUNNEL:
            tunnel.connect(objKit, strName, objTask, blnReplace=blnReplace)
        elif strWay == DIRECT:
            front.give_rights(objKit, objProgram, objTask)
            for intPort in front.PORTS if LINUX else ():
                firewall.allow(intPort, "tcp")
        objTask.check()
        objOptions.strDoor, objOptions.strDoorName = strWay, strName or objOptions.strDoorName
        if strWay == DIRECT:
            objOptions.strWebServer = objProgram.strId
        self.objEngine.save_settings()

    def _bring_back(self) -> None:
        """Gets the program again when it is gone, for example after the settings moved to another computer."""
        objOptions = self.objHost.options
        try:
            self.install_program(program_for(objOptions.strDoor, objOptions.strWebServer), Task("Opening the address"))
        except (KitError, DownloadError, runtimes.RuntimeProblem) as excError:
            self.objEngine.report_problem("The address on the internet does not work", str(excError))

    def install_program(self, objProgram: Program, objTask: Task, strLine: str | None = None) -> str:
        """Gets a program, and before that what it needs from Windows."""
        if objProgram.blnVisual and _old_visual():
            runtimes.add(runtimes.VISUAL, None, self.objEngine.objPaths.downloads, objTask)
        return self.objDoor.objKit.install(objProgram, objTask, strLine)

    def update_program(self, objProgram: Program, objTask: Task, strLine: str | None = None) -> str:
        """Gets the newest version of one of the programs. The one in use starts again with it."""
        if self.objDoor.strWay and self.objDoor.objProgram is objProgram:
            return self.objDoor.update(objTask, strLine)
        return self.install_program(objProgram, objTask, strLine)

    def look_for_programs(self, *, blnInstall: bool) -> None:
        """Looks for newer versions, and gets them when the user wants that and nobody has to type a password."""
        objKit = self.objDoor.objKit
        objKit.look()
        for objProgram in DOORS if blnInstall else ():
            if objKit.newer(objProgram) and not _needs_somebody(objProgram):
                self.update_program(objProgram, Task("Updating"))

    def reload(self) -> None:
        """Takes over what changed."""
        self.objHost.objShield.use(self.objHost.options)
        if self._deep() != self._tupDeep:
            self.stop()
            self.start()

    def tick(self, dblNow: float) -> None:
        """Clears up once an hour, and tries again after a while when the port was taken."""
        if dblNow - self._dblTidyAt > _TIDY:
            self._dblTidyAt = dblNow
            self.objEngine.background(self.objHost.tidy, "site-tidy")
        if self.objServer is not None:
            self.objServer.objHome.objValues.rest()
        self.objDoor.tick()
        if self.objServer is not None and not self.objServer.open and dblNow - self._dblAgainAt > 60:
            self._dblAgainAt = dblNow
            self.stop()
            self.start()

    def stop(self) -> None:
        """Closes the site."""
        self.objDoor.stop()
        self.objHost.strDoorName = ""
        if self.objServer is not None:
            self.objServer.stop()
            self.objServer = None


def create(objEngine: Engine) -> Site:
    """Makes the feature."""
    return Site(objEngine)
