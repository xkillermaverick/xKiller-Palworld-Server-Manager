"""Everything one control site needs, without the part that talks to browsers."""

from __future__ import annotations

import ipaddress
import logging
import socket
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .. import access, addresses
from ..access import Person
from ..events import Kind, Level
from ..settings import SiteSettings
from ..tasks import Task
from ..whom import asked_by
from .folder import SafeFolder, check_root
from .managers import Manager, Managers
from .people import Member, People, SiteError, Visit
from .plugins import Plugins
from .shield import Address, Shield

if TYPE_CHECKING:
    from ..engine import Engine

logApp = logging.getLogger(__name__)

PROVED_FOR = 600.0  # How long a password that was typed again counts.
# Every page of the site. The host can hide each of them.
PAGES = (
    ("overview", "Overview"),
    ("players", "Players"),
    ("console", "Console"),
    ("world", "World settings"),
    ("backups", "Backups"),
    ("mods", "Mods"),
    ("files", "Files"),
    ("events", "Events"),
    ("people", "People"),
)


@dataclass(frozen=True, slots=True)
class Caller:
    """Who asks, and from where."""

    objMember: Member
    objVisit: Visit
    objPerson: Person
    objAddress: Address

    @property
    def proved(self) -> bool:
        """Says if the password was typed a moment ago."""
        return time.time() - self.objVisit.dblProved < PROVED_FOR

    @property
    def linked(self) -> bool:
        """Says if another manager asks, and not a browser that signed in here."""
        return isinstance(self.objMember, Manager)


class Host:
    """One control site: its accounts, its protection, its folder and its plug-ins."""

    def __init__(self, objEngine: Engine, strFolder: str = "site") -> None:
        """Opens the accounts and the list of blocks. Nothing can be reached yet."""
        self.objEngine = objEngine
        self.pthKeep = objEngine.objPaths.pthRoot / strFolder
        self.pthArriving = self.pthKeep / "arriving"
        self.objPeople = People(self.pthKeep / "people.json")
        self.objManagers = Managers(self.pthKeep / "managers.json")
        self.objShield = Shield(self.pthKeep / "blocks.json", self.options, self._blocked)
        self.objPlugins = Plugins(self.pthKeep / "plug-ins")
        self._lckFolder = threading.Lock()
        self._objFolder: SafeFolder | None = None
        self._strFolder = ""

    @property
    def options(self) -> SiteSettings:
        """What the user chose for the site."""
        return self.objEngine.settings.objSite

    @property
    def title(self) -> str:
        """What the site is called."""
        objInfo = self.objEngine.objSnapshot.objInfo
        return self.options.strTitle.strip() or (objInfo.strName if objInfo else "") or "Palworld server"

    def _blocked(self, strAddress: str, strWhy: str) -> None:
        """Writes down that an address is kept out."""
        self.objEngine.announce_event(Kind.THREAT, f"{strAddress} is kept off the control site", strWhy, Level.WARNING)

    # Who

    def person(self, objMember: Member) -> Person:
        """What an account may do now. A change of its list counts at once, and so does keeping it out."""
        strRole = "" if objMember.blnStopped else objMember.strRole
        setRights = access.rights(strRole, self.objEngine.settings.objAccess.lstRoles)
        strWhere = "another manager" if isinstance(objMember, Manager) else "on the control site"
        return Person(f"{objMember.strName}, {strWhere}", setRights)

    def role_name(self, strRole: str) -> str:
        """The name of a permission list."""
        lstRoles = access.roles(self.objEngine.settings.objAccess.lstRoles)
        return next((objRole.strName for objRole in lstRoles if objRole.strId == strRole), "Removed list")

    def pages(self, objPerson: Person) -> list[str]:
        """The pages somebody gets to see."""
        dicNeeds = {
            "overview": "view",
            "players": "view",
            "console": "command",
            "world": "settings",
            "backups": "world",
            "mods": "mods",
            "files": "files",
            "events": "events",
            "people": "people",
        }
        blnFiles = self.options.blnLook and bool(self.options.strFolder.strip())
        return [
            strId
            for strId, _strTitle in PAGES
            if strId not in self.options.lstHidden
            and (objPerson.may(dicNeeds[strId]) or (strId == "backups" and objPerson.may("save")))
            and (strId != "files" or blnFiles)
        ]

    # Files

    def folder(self) -> SafeFolder:
        """The one folder that can be reached. Looked at again each time the user chooses another one."""
        strWanted = self.options.strFolder.strip()
        if not strWanted:
            raise SiteError("No folder was chosen for the site.")
        with self._lckFolder:
            if self._objFolder is None or self._strFolder != strWanted:
                self._objFolder = SafeFolder(self.check_folder(Path(strWanted)), self.pthKeep / "bin", self.options)
                self._strFolder = strWanted
            return self._objFolder

    def check_folder(self, pthFolder: Path) -> Path:
        """Says if a folder may be opened to the site, and gives it in full."""
        objLayout = self.objEngine.objLayout
        return check_root(pthFolder, [self.objEngine.objPaths.pthRoot], objLayout.pthRoot if objLayout else None)

    # Reaching it

    def names(self) -> list[str]:
        """What this site is called in an address: the names the user gave, and those of this computer."""
        strOwn = socket.gethostname().lower()
        lstNames = [strName.strip().lower().rstrip(".") for strName in self.options.lstNames if strName.strip()]
        lstNames += ["localhost", "127.0.0.1", "::1", strOwn, f"{strOwn}.local", addresses.home()]
        return [strName for strName in dict.fromkeys(lstNames) if strName]

    def knows(self, strName: str) -> bool:
        """Says if the site may answer to this name. A number is always fine, because only a name can be redirected."""
        strPlain = strName.strip("[]").lower().rstrip(".")
        try:
            ipaddress.ip_address(strPlain.split("%")[0])
        except ValueError:
            return strPlain in self.names()
        return True

    def address(self) -> str:
        """What to type in a browser on this network."""
        objOptions = self.options
        strWho = next((strName.strip() for strName in objOptions.lstNames if strName.strip()), "")
        if objOptions.strReach == "here":
            strWho = "localhost"
        elif not strWho:
            strWho = addresses.home() or "localhost"
        strWay = "https" if objOptions.blnSecure else "http"
        return f"{strWay}://{f'[{strWho}]' if ':' in strWho else strWho}:{objOptions.intPort}"

    # Work

    def do(self, objCaller: Caller, fncWork: Callable[[], Any]) -> Any:
        """Does something in the name of whoever asked, so that the event log can say it."""
        with asked_by(objCaller.objPerson.strName):
            varResult = fncWork()
        return {"said": f"{varResult.strName}."} if isinstance(varResult, Task) else varResult

    def note(self, objCaller: Caller, strTitle: str, strDetail: str = "", strKind: str = Kind.PERSON) -> None:
        """Writes something down with the name of whoever did it."""
        with asked_by(objCaller.objPerson.strName):
            self.objEngine.announce_event(strKind, strTitle, strDetail)

    def tidy(self) -> None:
        """Deletes uploads that never finished, and what was in the bin for long enough."""
        dblOld = time.time() - 86400
        for pthLeft in self.pthArriving.glob("*") if self.pthArriving.is_dir() else ():
            if pthLeft.stat().st_mtime < dblOld:
                pthLeft.unlink(missing_ok=True)
        if self.options.strFolder.strip():
            try:
                self.folder().tidy()
            except (SiteError, OSError):
                logApp.warning("Could not tidy the bin of the control site", exc_info=True)
