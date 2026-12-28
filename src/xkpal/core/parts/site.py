"""Keeps the app's own control panel open while it is wanted, and opens it again when something about it changed."""

from __future__ import annotations

import logging
from dataclasses import asdict

from ..engine import Engine
from ..events import Kind
from ..features import BaseRuntime
from ..hosting.door import QUICK, Door
from ..hosting.kit import Kit
from ..site.host import Host
from ..site.server import Server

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
)
_TIDY = 3600.0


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
            self.objDoor.start(objOptions.strDoor, objOptions.strDoorName, self.objServer.intDoorPort)

    def _door_changed(self) -> None:
        """The address on the internet opened, closed or is another one."""
        self.objHost.strDoorName = self.objDoor.strName
        # Only one that changes at every start has to be told.
        if self.objDoor.strWay == QUICK and self.objDoor.address and self.objDoor.address != self._strTold:
            self._strTold = self.objDoor.address
            self.objEngine.announce_event(Kind.NOTE, "Your website has a new address", self._strTold)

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
