"""Keeps a name leading to this connection, also when the internet provider gives it another address."""

from __future__ import annotations

import logging
import threading

from .. import addresses
from ..download import DownloadError
from ..engine import Engine
from ..events import Kind
from ..features import BaseRuntime
from ..files import read_json, write_json
from ..hosting import front
from ..hosting.namehosts import BY_ID, Later, NameHost, Refused, Wish

logApp = logging.getLogger(__name__)

SECRET = "home_name_key"  # noqa: S105 - the name of the secret, not the secret
_LOOK = 300.0  # Seconds between two looks at the address.
_REST = 1800.0  # Seconds to leave a service alone that has a problem.


class HomeName(BaseRuntime):
    """Looks at the address every few minutes, and tells the service only when it is another one."""

    def __init__(self, objEngine: Engine) -> None:
        """Remembers what the service was told the last time."""
        super().__init__(objEngine)
        self._pthTold = objEngine.objPaths.pthRoot / "home-name.json"
        self._lckWork = threading.Lock()
        self._dblNext = 0.0
        self._tupDeep: tuple[str, ...] = ()
        self.strProblem = ""
        # A no stays a no until the user changes something.
        self._blnRefused = False

    @property
    def host(self) -> NameHost | None:
        """The service the user chose."""
        return BY_ID.get(self.objEngine.settings.objHomeName.strService)

    @property
    def missing(self) -> str:
        """What still has to be typed in, or nothing."""
        objOptions, objHost = self.objEngine.settings.objHomeName, self.host
        if objHost is None:
            return "Choose a service."
        if not front.clean_name(objOptions.strName):
            return "Type in the name."
        if objHost.strUser and not objOptions.strUser:
            return f"Type in: {objHost.strUser}."
        if not objHost.strServer and objHost.strId == "other" and not objOptions.strServer:
            return "Type in the address of the service."
        return "" if self.objEngine.objSecrets.has(SECRET) else f"Type in: {objHost.strKey}."

    def _marks(self) -> tuple[str, ...]:
        """The choices. The service is told again when one of them changes."""
        objOptions = self.objEngine.settings.objHomeName
        return (objOptions.strService, objOptions.strName, objOptions.strUser, objOptions.strServer)

    def told(self) -> str:
        """The address the service has for this name, or nothing."""
        varRaw = read_json(self._pthTold)
        blnSame = isinstance(varRaw, dict) and varRaw.get("name") == list(self._marks())
        return str(varRaw.get("address") or "") if blnSame else ""

    def start(self) -> None:
        """Takes the choices."""
        self._tupDeep = self._marks()

    def reload(self) -> None:
        """Begins again when something about it changed."""
        if self._marks() != self._tupDeep:
            self._tupDeep = self._marks()
            self.again()

    def again(self) -> None:
        """Looks at the next tick, also when the service said no before."""
        self._blnRefused, self.strProblem, self._dblNext = False, "", 0.0

    def tick(self, dblNow: float) -> None:
        """Looks when it is time."""
        if dblNow >= self._dblNext and not self._blnRefused and not self.missing:
            self._dblNext = dblNow + _LOOK
            self.objEngine.background(self.look, "home-name")

    def look(self, *, blnAnyway: bool = False) -> None:
        """Finds out the address, and tells the service when it has another one. ``blnAnyway`` tells it in any case."""
        with self._lckWork:
            objOptions, objHost, tupMarks = self.objEngine.settings.objHomeName, self.host, self._marks()
            if objHost is None or self.missing:
                return
            try:
                strAddress, strBefore = addresses.internet(), self.told()
                if strAddress == strBefore and not blnAnyway:
                    self.strProblem = ""
                    return
                strKey = self.objEngine.objSecrets.get(SECRET)
                strName = front.clean_name(objOptions.strName)
                objHost.fncTell(objHost, Wish(strName, objOptions.strUser, strKey, objOptions.strServer, strAddress))
            except Refused as excError:
                self._blnRefused = True
                self._say(objHost, str(excError))
            except Later as excError:
                self._dblNext += _REST
                self._say(objHost, str(excError))
            except (DownloadError, OSError, ValueError) as excError:
                # No connection is nothing to tell anybody about. It looks again in a few minutes.
                self.strProblem = (
                    str(excError) if isinstance(excError, DownloadError) else "The address could not be found out."
                )
            else:
                write_json(self._pthTold, {"name": list(tupMarks), "address": strAddress})
                self.strProblem = ""
                if strBefore:
                    self.objEngine.announce_event(
                        Kind.NOTE, "Your internet address changed", f"{strName} leads to it again."
                    )

    def _say(self, objHost: NameHost, strProblem: str) -> None:
        """Tells it once."""
        if strProblem == self.strProblem:
            return
        self.strProblem = strProblem
        logApp.warning("%s did not take the address: %s", objHost.strName, strProblem)
        if self.told():
            self.objEngine.report_problem(f"{objHost.strName} did not take your new address", strProblem)


def create(objEngine: Engine) -> HomeName:
    """Makes the feature."""
    return HomeName(objEngine)
