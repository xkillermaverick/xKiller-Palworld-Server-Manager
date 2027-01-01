"""Everything one control panel needs, without the part that talks to browsers."""

from __future__ import annotations

import ipaddress
import logging
import shutil
import socket
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .. import access, account, addresses, brand, colors, free, skin, themefile
from ..access import Person
from ..business.customers import SWITCH
from ..business.desk import Desk
from ..business.shop import Heard
from ..colors import Palette
from ..events import Kind, Level
from ..helpdesk import HelpBook
from ..modstore.goods import Found
from ..settings import SiteSettings
from ..tasks import Task
from ..whom import asked_by
from .acting import Acting
from .company import Company
from .design.kept import Kept
from .folder import SafeFolder, check_root
from .here import ID, Here
from .managers import Manager, Managers
from .people import Member, People, SiteError, Visit
from .plugins import Plugins
from .second import Second
from .shares import Shares
from .shield import Address, Shield

if TYPE_CHECKING:
    from ..business.customers import Customers
    from ..engine import Engine
    from .design.values import Values

logApp = logging.getLogger(__name__)

PROVED_FOR = 600.0  # How long a password that was typed again counts.
# Every page of the site. The host can hide each of them.
PAGES = (
    ("overview", "Overview"),
    ("players", "Players"),
    ("console", "Console"),
    ("world", "World settings"),
    ("backups", "Backups"),
    ("timetable", "Timetable"),
    ("worldtools", "Save editor"),
    ("mods", "Mods"),
    ("files", "Files"),
    ("events", "Events"),
    ("report", "Report"),
    ("help", "Help"),
    ("website", "Website"),
    ("games", "Other games"),
    ("websites", "Other websites"),
    ("people", "People"),
    ("customers", "Customers"),
)


@dataclass(frozen=True, slots=True)
class Caller:
    """Who asks, and from where."""

    objMember: Member
    objVisit: Visit
    objPerson: Person
    objAddress: Address

    @property
    def looking(self) -> bool:
        """Says if somebody of the owner's people only looks at the site the way a customer sees it."""
        return bool(self.objVisit.strAs)

    @property
    def proved(self) -> bool:
        """Says if the password was typed a moment ago."""
        return time.time() - self.objVisit.dblProved < PROVED_FOR

    @property
    def linked(self) -> bool:
        """Says if another manager asks, and not a browser that signed in here."""
        return isinstance(self.objMember, Manager)

    @property
    def here(self) -> bool:
        """Says if the app on this computer opened the browser."""
        return self.objMember.strId == ID


class Host:
    """One control panel: its accounts, its protection, its folder and its plug-ins."""

    def __init__(self, objEngine: Engine, strFolder: str = "site") -> None:
        """Opens the accounts and the list of blocks. Nothing can be reached yet."""
        self.objEngine = objEngine
        self.pthKeep = objEngine.objPaths.pthRoot / strFolder
        self.pthArriving = self.pthKeep / "arriving"
        self.objPeople = People(self.pthKeep / "people.json")
        self.objManagers = Managers(self.pthKeep / "managers.json")
        self.objShares = Shares(self)
        self.objHere = Here()
        self.objCompany = Company(self)
        self.objSecond = Second(self)
        self.objHelp = HelpBook(objEngine.objPaths.questions)
        self.objShield = Shield(self.pthKeep / "blocks.json", self.options, self._blocked)
        self.objPlugins = Plugins(self.pthKeep / "plug-ins")
        self.objDesign = Kept(self.pthKeep / "website", lambda: objEngine.settings.objScanner.blnRedraw)
        # The live values of the website, while the site is open.
        self.objValues: Values | None = None
        # The last message of each kind of shop.
        self.dicHeard: dict[str, Heard] = {}
        # What somebody found on the websites with mods, to open and to get it.
        self.dicFoundMods: dict[tuple[str, str], Found] = {}
        self.dicModPictures: OrderedDict[str, str] = OrderedDict()
        self._lckFolder = threading.Lock()
        self._objFolder: SafeFolder | None = None
        self._strFolder = ""
        # The name of the address on the internet that the app looks after, while there is one.
        self.strDoorName = ""

    @property
    def options(self) -> SiteSettings:
        """What the user chose for the site."""
        return self.objEngine.settings.objSite

    @property
    def title(self) -> str:
        """What the site is called."""
        objInfo = self.objEngine.objSnapshot.objInfo
        return self.options.strTitle.strip() or (objInfo.strName if objInfo else "") or "Palworld server"

    @property
    def sign(self) -> str:
        """What stands beside the logo: the name somebody gave it, or else the name of the site."""
        return brand.panel_name(self.objEngine) or self.title

    def colors(self, dicLook: Mapping[str, Any] | None = None) -> tuple[Palette, Palette, str]:
        """The colors for a device in light and in dark, and "light" or "dark" when the theme has only that one.

        Without `dicLook` they are for the control panel. The website can have a theme and an accent color of its own.
        """
        objOptions, objApp = self.options, self.objEngine.settings.objInterface
        strOwnFile, strOwnAccent = objOptions.strThemeFile, objOptions.strAccent
        if dicLook is not None:
            strOwnFile, strOwnAccent = (
                dicLook["theme"] or strOwnFile,
                dicLook["accent"] or ("" if dicLook["theme"] else strOwnAccent),
            )
        objFile = themefile.find(strOwnFile or objApp.strThemeFile, self.objEngine.objPaths.themes)
        # A theme of its own brings its own color. Otherwise the site is as colorful as the app.
        strAccent = strOwnAccent or (colors.THEME if strOwnFile else objApp.strAccent)
        dicMixed = {} if strOwnFile or strOwnAccent else objApp.dicColors
        # The light of the landscape is only right where the landscape can be seen.
        blnSeen = dicLook is None or dicLook.get("back") == "landscape"
        strScene = str(self.scenery()["landscape"]) if blnSeen else ""
        objLight, objDark = (colors.look(blnDark, strAccent, objFile, dicMixed, strScene) for blnDark in (False, True))
        return objLight, objDark, objFile.only if objFile is not None else ""

    def _dressed(self) -> tuple[Mapping[str, Any], Mapping[str, Any]]:
        """What the theme file says about shapes and the background, and what the user changed by hand on top of it."""
        strOwnFile, objApp = self.options.strThemeFile, self.objEngine.settings.objInterface
        objFile = themefile.find(strOwnFile or objApp.strThemeFile, self.objEngine.objPaths.themes)
        # With a theme of its own, the control panel does not follow what was changed in the app.
        return objFile.dicSkin if objFile is not None else {}, {} if strOwnFile else skin.checked(objApp.dicLook)

    def style_sheet(self) -> str:
        """The colors and shapes of the control panel, for a browser. Every system gets the corners it is known for."""
        return themefile.style_sheet(*self.colors()) + skin.style_sheet(*self._dressed())

    def scenery(self) -> dict[str, Any]:
        """What a page has to know about the landscape behind it.

        A picture of the user's own stays in the app. Whoever opens the site sees the usual landscape instead.
        """
        objApp = self.objEngine.settings.objInterface
        objSkin = skin.dressed(skin.here(), *self._dressed())
        blnOurs = objApp.strLandscape in skin.SCENES
        return {
            "landscape": objApp.strLandscape if blnOurs else objSkin.strScene,
            "whole": objSkin.whole,
            "moves": objSkin.blnMotion,
            "dim": objSkin.intDim,
        }

    def _blocked(self, strAddress: str, strWhy: str) -> None:
        """Writes down that an address is kept out."""
        self.objEngine.announce_event(Kind.WATCH, f"{strAddress} is blocked from the control panel", strWhy, Level.WARNING)

    # Who

    def person(self, objMember: Member) -> Person:
        """What an account may do now. A change of its list counts at once, and so does keeping it out."""
        if isinstance(objMember, Acting):
            objBehind = self.person(objMember.objBehind)
            return Person(objMember.strName, objBehind.setRights & objMember.setOnly, objMember.intPlayers)
        if isinstance(objMember, Manager):
            return Person(f"{objMember.strName}, another manager", self.objShares.main(objMember).setRights)
        objShare = self.objShares.on(objMember, self.objShares.strOwn)
        return Person(self.who(objMember), objShare.setRights, objShare.intPlayers)

    @staticmethod
    def who(objMember: Member) -> str:
        """What the event log calls somebody who signed in here."""
        return f"{objMember.strName}, on the control panel"

    @property
    def objDesk(self) -> Desk:
        """Everything that is done with customers, for the page, the shop and the app."""
        return Desk(self)

    @property
    def objCustomers(self) -> Customers | None:
        """The book of customers. None while that part is off, and then no customer gets in."""
        objRenting = self.objEngine.objFeatures.get(SWITCH)
        return objRenting.objBook if objRenting is not None else None

    def role_name(self, strRole: str) -> str:
        """The name of a role."""
        lstRoles = access.roles(self.objEngine.settings.objAccess.lstRoles)
        return next((objRole.strName for objRole in lstRoles if objRole.strId == strRole), "Deleted role")

    def pages(self, objPerson: Person) -> list[str]:
        """The pages somebody gets to see."""
        dicNeeds = {
            "overview": "view",
            "players": "view",
            "console": "command",
            "world": "settings",
            "backups": "world",
            "timetable": "power",
            "worldtools": "edit",
            "mods": "mods",
            "files": "files",
            "events": "events",
            "report": "view",
            "help": "view",
            "website": "design",
            "games": "games",
            "websites": "sites",
            "people": "people",
            "customers": "people",
        }
        blnFiles = self.options.blnLook and bool(self.options.strFolder.strip())
        return [
            strId
            for strId, _strTitle in PAGES
            if strId not in self.options.lstHidden
            and (objPerson.may(dicNeeds[strId]) or (strId == "backups" and objPerson.may("save")))
            and (strId != "files" or blnFiles)
            and (strId != "customers" or self.objCustomers is not None)
            and (strId not in ("websites", "games") or self.objEngine.objFeatures.get(strId) is not None)
            # A server on another computer has a timetable of its own there.
            and (strId != "timetable" or not self.objEngine.distant)
        ]

    def closed(self) -> dict[str, dict[str, str]]:
        """The pages that do not work now. What to say about each, and what to say first to who has not read it yet."""
        dicClosed = {}
        for strPage in (*free.closed_pages(self.objEngine), *free.PARTS):
            strSwitch = free.switch_of(strPage)
            if account.works(self.objEngine, strSwitch):
                continue
            strWhy = account.refusal(self.objEngine, strSwitch)
            blnMoved = account.just_moved(self.objEngine, strSwitch)
            dicClosed[strPage] = {"now": account.NOT_FREE if blnMoved else strWhy, "first": strWhy if blnMoved else ""}
        return dicClosed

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
        lstNames += ["localhost", "127.0.0.1", "::1", strOwn, f"{strOwn}.local", addresses.home_lately()]
        return [strName for strName in dict.fromkeys(lstNames) if strName]

    def knows(self, strName: str) -> bool:
        """Says if the site may answer to this name. A number is always fine, because only a name can be redirected."""
        strPlain = strName.strip("[]").lower().rstrip(".")
        try:
            ipaddress.ip_address(strPlain.split("%")[0])
        except ValueError:
            return strPlain in self.names() or (bool(self.strDoorName) and strPlain == self.strDoorName)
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

    @property
    def outside(self) -> str:
        """The address for somebody who is not on this network, when there is one."""
        return f"https://{self.strDoorName}" if self.strDoorName else self.address()

    def own_address(self, strPage: str) -> str:
        """The control panel for a browser on this computer, with a key that signs it in once."""
        strWay = "https" if self.options.blnSecure else "http"
        return f"{strWay}://localhost:{self.options.intPort}/control#here={self.objHere.key()}/{strPage}"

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
                # A mod waits in a folder of its own.
                if pthLeft.is_dir():
                    shutil.rmtree(pthLeft, ignore_errors=True)
                else:
                    pthLeft.unlink(missing_ok=True)
        if self.options.strFolder.strip():
            try:
                self.folder().tidy()
            except (SiteError, OSError):
                logApp.warning("Could not tidy the bin of the control panel", exc_info=True)
