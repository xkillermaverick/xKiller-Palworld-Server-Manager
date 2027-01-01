"""The user's own websites beside the control panel: keeps them running, and leads their names to them."""

from __future__ import annotations

import contextlib
import logging
import threading
import time
from collections.abc import Callable
from pathlib import Path

from .. import firewall, programs, runtimes
from ..download import DownloadError
from ..engine import Engine
from ..events import Kind, Level
from ..features import BaseRuntime
from ..files import remove_tree
from ..hosting import backends, front, getting, tunnel
from ..hosting.door import DIRECT, OWN, TUNNEL, Door, program_for
from ..hosting.kit import Kit, KitError
from ..hosting.makers import Program
from ..language import current
from ..layout import LINUX, WINDOWS
from ..settings import WebsiteSettings, WebsitesSettings
from ..tasks import Task
from ..text import when
from ..websites import care, copies, database, house, kinds, ports, wordpress
from ..websites.theirs import TheirDatabase

logApp = logging.getLogger(__name__)

_WAYS = (DIRECT, TUNNEL)
_THEIRS = "website_database_theirs"  # The password of the account in a database that was here before.
# Seconds before the first look for due backups, and between two of them.
_FIRST_LOOK, _NEXT_LOOK = 300, 600
_DAY = 86400
# Seconds between two looks if somebody has set up a new WordPress.
_NEXT_ASK = 5


def _secret(strId: str) -> str:
    """The name under which the password of a website's database is kept."""
    return f"website database {strId}"


class Websites(BaseRuntime):
    """Runs the websites, and gives them a way in from the internet when they have a name."""

    def __init__(self, objEngine: Engine) -> None:
        """Nothing runs yet."""
        super().__init__(objEngine)
        self.objKit = Kit(objEngine.objPaths.programs)
        self.objHouse = house.House(self.objKit, objEngine.objPaths.pthRoot / "websites", self._changed, self.password)
        self._choose_database()
        # Only open when the control panel has no way of the same kind that the names could use too.
        self.objDoor = Door(self.objKit, self._changed)
        self._lckWork = threading.Lock()
        self._blnOn = False
        self._dicTold: dict[str, str] = {}
        self._lckCopies = threading.Lock()
        self.objCare = care.Care(
            self.objHouse,
            lambda objSite, objTask: self.copy_now(objSite, objTask, copies.UPDATE),
            lambda objSite, objCopy, objTask: self.put_back(objSite, objCopy, objTask, blnCare=True),
        )
        # Who a new WordPress belongs to. Only here until it is set up, because there is a password in it.
        self.dicOwners: dict[str, care.Owner] = {}
        self._lckSetup = threading.Lock()
        self._dblLook = time.monotonic() + _FIRST_LOOK
        self._dblAsked = 0.0
        # When the backup of a website failed, so that it is tried again tomorrow and not every few minutes.
        self._dicMissed: dict[str, float] = {}
        # What somebody started on the control panel, for which website, and what came of the last one.
        self.objJob: Task | None = None
        self.strJobFor, self.strJobSaid, self.blnJobWell = "", "", True
        self._lckJob = threading.Lock()

    @property
    def options(self) -> WebsitesSettings:
        """What the user chose."""
        return self.objEngine.settings.objWebsites

    # Keeping them running

    def start(self) -> None:
        """Starts them beside everything else, because a database can take a while."""
        self._blnOn = True
        for objSite in self.options.lstSites:
            with contextlib.suppress(OSError):
                copies.recover(kinds.root(Path(objSite.strFolder)))
        self.objEngine.background(self._bring, "websites")

    def reload(self) -> None:
        """Takes over what changed. A website that is as before goes on without a break."""
        self.objEngine.background(self._bring, "websites")

    def tick(self, dblNow: float) -> None:
        """Starts again what ended, and keeps the names leading here."""
        self._lead()
        self.objDoor.tick()
        if self.objHouse.due():
            self.objEngine.background(self._bring, "websites")
        elif self.objHouse.proved():
            self.objEngine.background(self.objHouse.settle, "websites-settle")
        if time.monotonic() >= self._dblLook:
            self._dblLook = time.monotonic() + _NEXT_LOOK
            self.objEngine.background(self._look_after, "websites-backups", blnHeavy=True)
        if time.monotonic() >= self._dblAsked and any(objSite.blnSetup for objSite in self.options.lstSites):
            self._dblAsked = time.monotonic() + _NEXT_ASK
            self.objEngine.background(self._open_finished, "websites-setup")

    def _look_after(self) -> None:
        """The backups and the updates that are due, one after the other."""
        self._copy_due()
        for objSite in list(self.options.lstSites):
            if self._blnOn and objSite.blnOn and self.objCare.due(objSite):
                with contextlib.suppress(KitError, OSError, programs.ProgramError):
                    self.keep_new(objSite, Task("Updating WordPress"))

    def keep_new(self, objSite: WebsiteSettings, objTask: Task) -> str:
        """Updates a WordPress with everything in it, and tells everybody what came of it. Gives the same in words."""
        strBad = f"The website {objSite.strName} was not updated"
        try:
            objResult = self.objCare.keep_new(objSite, objTask)
        except (KitError, OSError, programs.ProgramError) as excError:
            self.objEngine.report_problem(strBad, str(excError))
            raise
        if objResult.lstWell:
            strDone = care.words_for(objResult.lstWell)
            self.objEngine.announce_event(Kind.UPDATED, f"The website {objSite.strName} was updated", strDone, Level.GOOD)
        for dicOne in objResult.lstBad:
            self.objEngine.report_problem(strBad, f"{dicOne['name']} {dicOne['version']}: {dicOne['why']}")
        if strLeft := care.words_for(objResult.lstBad):
            raise KitError(f"Not everything could be updated: {strLeft}")
        return "Updated" if objResult.lstWell else "Everything is up to date."

    def _open_finished(self) -> None:
        """Sets a new WordPress up, and lets everybody in as soon as it has an owner."""
        # It is called again every few seconds, and setting up takes longer.
        if self._lckSetup.acquire(blocking=False):
            try:
                self._set_up_new()
            finally:
                self._lckSetup.release()

    def _set_up_new(self) -> None:
        """Goes through every WordPress that nobody owns yet."""
        for objSite in self.options.lstSites:
            if not objSite.blnSetup or not objSite.blnOn or not self.objHouse.objDatabase.running:
                continue
            if self.objHouse.works(objSite.strId) and (objOwner := self.dicOwners.get(objSite.strId)):
                try:
                    self.objCare.install(objSite, objOwner)
                except KitError as excError:
                    strBad = f"The website {objSite.strName} has to be set up by hand"
                    self.objEngine.report_problem(strBad, str(excError))
                finally:
                    self.dicOwners.pop(objSite.strId, None)
            with contextlib.suppress(KitError, OSError, programs.ProgramError):
                if wordpress.has_owner(self.objHouse.objDatabase, objSite):
                    objSite.blnSetup = False
                    self.objEngine.save_settings()

    def stop(self) -> None:
        """Ends them all."""
        self._blnOn = False
        if (objOther := self._panel_door()) is not None:
            objOther.lead({})
        self.objDoor.stop()
        self.objHouse.stop()

    def _bring(self) -> None:
        """Makes everything as it is chosen."""
        with self._lckWork:
            if self._blnOn:
                self.objHouse.bring(self.options)
        # Somebody turned it off meanwhile.
        if not self._blnOn:
            self.objHouse.stop()

    def _changed(self) -> None:
        """Tells once about a website that stopped working, and not again until it has worked."""
        dicNow = {strId: strWhy for strId, strWhy in self.objHouse.dicStates.items() if strWhy}
        for objSite in self.options.lstSites:
            if objSite.strId in dicNow and objSite.strId not in self._dicTold:
                self.objEngine.report_problem(f"The website {objSite.strName} does not work", dicNow[objSite.strId])
        self._dicTold = dicNow

    def password(self, objSite: WebsiteSettings) -> str:
        """The password of a website's database. It is made once, because the files of the website have it too."""
        objSecrets, strName = self.objEngine.objSecrets, _secret(objSite.strId)
        if not objSecrets.has(strName):
            objSecrets.set(strName, database.new_password())
        if not (strPassword := objSecrets.get(strName)):
            raise KitError("This account cannot read the password of the database.")
        return strPassword

    # Names

    def _panel(self):
        """The control panel, when it is on."""
        return self.objEngine.objFeatures.get("site")

    def _panel_door(self) -> Door | None:
        """The way in of the control panel, when the names of the websites can use it too."""
        objPanel = self._panel()
        objDoor = objPanel.objDoor if objPanel is not None else None
        return objDoor if objDoor is not None and objDoor.strWay in _WAYS else None

    def names(self) -> dict[str, int]:
        """The names that lead to a website, each with its port."""
        if self.options.strWay not in _WAYS:
            return {}
        return {
            objSite.strAddress: objSite.intPort
            for objSite in self.options.lstSites
            if objSite.blnOn
            and not objSite.blnSetup
            and objSite.strAddress
            and front.clean_name(objSite.strAddress) == objSite.strAddress
        }

    def _lead(self) -> None:
        """Lets the names in: through the control panel's way when it is the same kind, and else through an own one."""
        dicNames, objShared = self.names(), self._panel_door()
        if objShared is not None and objShared.strWay == self.options.strWay:
            dicNames.pop(objShared.strName, None)
            if self.objDoor.strWay:
                self.objDoor.stop()
            objShared.lead(dicNames)
            return
        if objShared is not None:
            objShared.lead({})
        if not dicNames:
            if self.objDoor.strWay:
                self.objDoor.stop()
            return
        strMain = next(iter(dicNames))
        intPort = dicNames.pop(strMain)
        tupHave = (self.objDoor.strWay, self.objDoor.strName, self.objDoor.objProgram)
        if tupHave != (self.options.strWay, strMain, program_for(self.options.strWay, self.options.strWebServer)):
            self.objDoor.stop()
            self.objDoor.lead(dicNames)
            self.objDoor.start(self.options.strWay, strMain, intPort, self.options.strWebServer)
        elif self.objDoor.dicNames[strMain] != intPort:
            self.objDoor.start(self.options.strWay, strMain, intPort, self.options.strWebServer)
        else:
            self.objDoor.lead(dicNames)

    def door(self) -> Door:
        """The way in that the names use now."""
        objShared = self._panel_door()
        return objShared if objShared is not None and objShared.strWay == self.options.strWay else self.objDoor

    # What a page shows

    def state(self, objSite: WebsiteSettings) -> tuple[str, str]:
        """How a website is doing in a word, and why."""
        if not objSite.blnOn:
            return "Off", ""
        strWhy = self.objHouse.dicStates.get(objSite.strId)
        if strWhy is None:
            return "Starting", ""
        return ("Problem", strWhy) if strWhy else ("Running", "")

    def address(self, objSite: WebsiteSettings) -> str:
        """Where the website opens: under its name once that works, and else on this computer."""
        if objSite.strAddress and (self.options.strWay == OWN or objSite.strAddress in self.door().setOpen):
            return f"https://{objSite.strAddress}"
        return f"http://localhost:{objSite.intPort}"

    # Changing them

    def why_not(self, objSite: WebsiteSettings) -> str:
        """What is wrong with the choices for a website, or nothing."""
        lstOthers = [objOther for objOther in self.options.lstSites if objOther.strId != objSite.strId]
        objPanel = self.objEngine.settings.objSite
        if not objSite.strName.strip():
            return "Type in a name."
        if any(objOther.strName.casefold() == objSite.strName.strip().casefold() for objOther in lstOthers):
            return "Another website has this name."
        if not objSite.strFolder or not Path(objSite.strFolder).is_dir():
            return "Choose its folder."
        if objSite.blnSetup and not (objSite.strPhp and objSite.strDatabase):
            return "WordPress needs PHP and a database."
        if objSite.blnSetup and backends.SYSTEM_PHP in backends.ALL_PHPS and objSite.strPhp != backends.SYSTEM_PHP.strId:
            return "WordPress needs the PHP of your system."
        if objSite.strDatabase and not self.options.blnTheirs and (strRival := backends.MARIADB.rival()):
            return (
                f"{strRival} is on this computer, and {backends.MARIADB.strName} would replace it. Choose it under Database."
            )
        if self._holds_the_app(Path(objSite.strFolder)):
            return "The app keeps its own files in this folder. Choose another one."
        if objSite.intPort in (
            *(objOther.intPort for objOther in lstOthers),
            objPanel.intPort,
            objPanel.intOwnPort,
            self.options.intDatabasePort,
        ):
            return f"Port {objSite.intPort} is already used."
        if objSite.strAddress:
            strClean = front.clean_name(objSite.strAddress)
            if not strClean:
                return "This is not a name for a website. It looks like www.example.com."
            if strClean in (objPanel.strDoorName, *(objOther.strAddress for objOther in lstOthers)):
                return f"{strClean} already leads to another website."
        return ""

    def _holds_the_app(self, pthFolder: Path) -> bool:
        """Says if a folder has the app's own files in it, with its passwords, or is inside of them."""
        pthReal, pthOwn = pthFolder.resolve(), self.objEngine.objPaths.pthRoot.resolve()
        return pthOwn.is_relative_to(pthReal) or pthReal.is_relative_to(pthOwn)

    def next_port(self) -> int:
        """A port for one more website."""
        objPanel = self.objEngine.settings.objSite
        lstTaken = [objPanel.intPort, objPanel.intOwnPort, self.options.intDatabasePort]
        return ports.next_free(8600, [*lstTaken, *(objSite.intPort for objSite in self.options.lstSites)])

    def needed(self, objSite: WebsiteSettings) -> list[Program]:
        """The programs that one website needs and that are not here yet."""
        objAlone = WebsitesSettings(
            self.options.strWebServer, self.options.strWay, blnTheirs=self.options.blnTheirs, lstSites=[objSite]
        )
        lstAll = house.needed(objAlone)
        if objSite.strAddress and self.options.strWay in _WAYS:
            lstAll.append(program_for(self.options.strWay, self.options.strWebServer))
        return [objOne for objOne in dict.fromkeys(lstAll) if not self.objKit.version(objOne)]

    def save(self, objSite: WebsiteSettings, objTask: Task, *, blnReplace: bool = False) -> None:
        """Gets what a new or changed website needs, and uses it from now on. Nothing changes when that fails."""
        if strWhy := self.why_not(objSite):
            raise KitError(strWhy)
        objSite.strName = objSite.strName.strip()
        objSite.strAddress = front.clean_name(objSite.strAddress)
        for objProgram in self.needed(objSite):
            self.install_program(objProgram, objTask)
        self._open_way(objSite, objTask, blnReplace=blnReplace)
        objTask.check()
        if objSite.strDatabase and not any(objOne.strDatabase for objOne in self.options.lstSites):
            # The first one decides where the database listens. Another MariaDB may be there already.
            lstTaken = [objOne.intPort for objOne in self.options.lstSites] + [objSite.intPort]
            self.options.intDatabasePort = ports.next_free(self.options.intDatabasePort, lstTaken)
        lstSites = self.options.lstSites
        if objSite.blnSetup and objSite.strId not in [objOther.strId for objOther in lstSites]:
            wordpress.set_up(objSite, self.password(objSite), current(), objTask)
        for intAt, objOther in enumerate(lstSites):
            if objOther.strId == objSite.strId:
                lstSites[intAt] = objSite
                break
        else:
            lstSites.append(objSite)
        self.objEngine.save_settings()

    def _open_way(self, objSite: WebsiteSettings, objTask: Task, *, blnReplace: bool) -> None:
        """Prepares the way in for the name of a website, when it has a new one."""
        objBefore = next((objOne for objOne in self.options.lstSites if objOne.strId == objSite.strId), None)
        blnNew = objBefore is None or objBefore.strAddress != objSite.strAddress
        if objSite.strAddress and self.options.strWay in _WAYS:
            self._let_in(self.options.strWay, [objSite.strAddress] if blnNew else [], objTask, blnReplace=blnReplace)

    def _let_in(self, strWay: str, lstNames: list[str], objTask: Task, *, blnReplace: bool) -> None:
        """Gets everything ready that new names need to lead here."""
        if strWay == TUNNEL:
            for strName in lstNames:
                tunnel.connect(self.objKit, strName, objTask, blnReplace=blnReplace)
        elif strWay == DIRECT:
            front.give_rights(self.objKit, program_for(DIRECT, self.options.strWebServer), objTask)
            for intPort in front.PORTS if LINUX else ():
                firewall.allow(intPort, "tcp")

    def way_needs(self, strWay: str) -> list[Program]:
        """The program that a way for the names needs and that is not here yet."""
        if strWay not in _WAYS or not any(objSite.strAddress for objSite in self.options.lstSites):
            return []
        objProgram = program_for(strWay, self.options.strWebServer)
        return [] if self.objKit.version(objProgram) else [objProgram]

    def set_way(self, strWay: str, objTask: Task, *, blnReplace: bool = False) -> None:
        """Leads the names here in another way from now on."""
        lstNames = [objSite.strAddress for objSite in self.options.lstSites if objSite.strAddress]
        for objProgram in self.way_needs(strWay):
            self.install_program(objProgram, objTask)
        if lstNames:
            self._let_in(strWay, lstNames, objTask, blnReplace=blnReplace)
        objTask.check()
        self.options.strWay = strWay
        self.objEngine.save_settings()

    def _choose_database(self) -> None:
        """Lets the websites use the app's own database, or the one that was here before."""
        pthOwn, objOptions = self.objHouse.pthData / "database", self.options
        self.objHouse.objDatabase = (
            TheirDatabase(
                pthOwn, objOptions.intTheirPort, objOptions.strTheirUser, lambda: self.objEngine.objSecrets.get(_THEIRS)
            )
            if objOptions.blnTheirs
            else database.Database(self.objKit, pthOwn)
        )

    def _no_data_left(self) -> None:
        """What is in one database does not move to the other one, so no website may still have one."""
        # shortcut: moving the data is left out, because MySQL and MariaDB do not understand each other's files in full.
        if lstNames := [objSite.strName for objSite in self.options.lstSites if objSite.strDatabase]:
            raise KitError(f"First turn the database off here: {', '.join(lstNames)}.")

    def use_theirs(self, intPort: int, strUser: str, strPassword: str, objTask: Task) -> None:
        """Uses a database server that was here before, once the account works. Its password goes to the other secrets."""
        self._no_data_left()
        objTask.update("Trying the account")
        TheirDatabase(self.objHouse.pthData / "database", intPort, strUser, lambda: strPassword).look()
        self.objEngine.objSecrets.set(_THEIRS, strPassword)
        self.options.blnTheirs, self.options.intTheirPort, self.options.strTheirUser = True, intPort, strUser
        self._swap_database()

    def use_ours(self) -> None:
        """Goes back to the app's own database, and forgets the account."""
        self._no_data_left()
        self.objEngine.objSecrets.set(_THEIRS, "")
        self.options.blnTheirs = False
        self._swap_database()

    def _swap_database(self) -> None:
        """Ends what was used before, and takes the other one."""
        with self._lckWork, self._lckCopies:
            self.objHouse.objDatabase.stop()
            self._choose_database()
        self.objEngine.save_settings()

    def set_server(self, strServer: str, strLine: str, objTask: Task) -> None:
        """Lets another web server do it, or another version of it."""
        objProgram = next(objOne for objOne in front.SERVERS if objOne.strId == strServer)
        if not self.objKit.version(objProgram):
            self.install_program(objProgram, objTask, strLine)
        elif strLine != self.objKit.line(objProgram):
            self.update_program(objProgram, objTask, strLine)
        if self.options.strWay == DIRECT and self.names():
            front.give_rights(self.objKit, objProgram, objTask)
        objTask.check()
        self.options.strWebServer = strServer
        self.objEngine.save_settings()

    def remove(self, objSite: WebsiteSettings, *, blnDatabase: bool) -> None:
        """Takes a website out of the list. Its folder always stays, and its database unless somebody wants it gone."""
        if objSite.strDatabase and blnDatabase and not self.objHouse.objDatabase.running:
            raise KitError("The database does not run, so it cannot be deleted now.")
        self.options.lstSites = [objOne for objOne in self.options.lstSites if objOne.strId != objSite.strId]
        if objSite.strDatabase and blnDatabase:
            self.objHouse.objDatabase.forget(objSite.strDatabase)
            self.objEngine.objSecrets.set(_secret(objSite.strId), "")
        self.objEngine.save_settings()
        self.dicOwners.pop(objSite.strId, None)
        with contextlib.suppress(OSError):
            remove_tree(self.objHouse.own(objSite.strId))

    # Backups

    def kept(self, objSite: WebsiteSettings) -> Path:
        """The folder with the backups of a website, inside of the one for all backups."""
        return self.objEngine.backup_folder / "websites" / objSite.strId

    def copy_now(self, objSite: WebsiteSettings, objTask: Task, strWhy: str = copies.BY_HAND) -> copies.Copy | None:
        """Makes a backup. The ones that the app makes by itself are left out while nothing has changed."""
        with self._lckCopies:
            objCopy = copies.make(
                objSite, self.objHouse.objDatabase, self.kept(objSite), objTask, strWhy, blnEvenSame=bool(strWhy)
            )
            copies.thin(self.kept(objSite))
        strOther = self.objEngine.settings.objBackup.strCopyTo.strip()
        if objCopy is not None and strOther:
            try:
                copies.carry(objCopy.pthFile, Path(strOther) / "websites" / objSite.strId)
                copies.thin(Path(strOther) / "websites" / objSite.strId)
            except OSError as excError:
                self.objEngine.announce_event(Kind.BACKUP_FAILED, "Second copy failed", str(excError), Level.WARNING)
        return objCopy

    def put_back(self, objSite: WebsiteSettings, objCopy: copies.Copy, objTask: Task, *, blnCare: bool = False) -> None:
        """Makes a website as it was, after a backup of how it is now. Visitors get no answer meanwhile.

        ``blnCare`` says that an update broke it a moment ago, so there is nothing to keep of how it is now.
        """
        if not blnCare:
            if self.objCare.strNow == objSite.strId:
                raise KitError("This website is being updated.")
            self.copy_now(objSite, objTask, copies.BEFORE)
        with self._lckWork, self._lckCopies:
            self.objHouse.setHeld.add(objSite.strId)
            try:
                self._bring_held()
                objDatabase = self.objHouse.objDatabase
                strPassword = self.password(objSite) if objSite.strDatabase else ""
                copies.put_back(objSite, strPassword, objDatabase, objCopy, self.kept(objSite), objTask)
            finally:
                self.objHouse.setHeld.discard(objSite.strId)
                self._bring_held()
        self.objEngine.announce_event(Kind.RESTORED, f"{objSite.strName} was restored", when(objCopy.dblMadeAt), Level.GOOD)

    def _bring_held(self) -> None:
        """Closes or opens the website that is being restored. The caller holds the lock."""
        if self._blnOn:
            self.objHouse.bring(self.options)

    def begin(self, objSite: WebsiteSettings, strTitle: str, fncDo: Callable[[Task], object]) -> bool:
        """Does something slow beside everything else, one thing at a time. Says if it could begin."""
        with self._lckJob:
            if self.objJob is not None:
                return False
            objTask = self.objJob = Task(strTitle)
            self.strJobFor, self.strJobSaid, self.blnJobWell = objSite.strId, "", True

        def work() -> None:
            """The slow part, and what the page says at the end."""
            strSaid, blnWell = "That did not work.", False
            try:
                varSaid = fncDo(objTask)
                strDone = "Backup finished" if strTitle == "Backing up" else "Done"
                strSaid, blnWell = varSaid if isinstance(varSaid, str) else strDone, True
            except (KitError, OSError, programs.ProgramError) as excError:
                strSaid = str(excError)
            finally:
                self.strJobSaid, self.blnJobWell, self.objJob = strSaid, blnWell, None

        self.objEngine.background(work, "websites-job", blnHeavy=True)
        return True

    def _copy_due(self) -> None:
        """Makes the backups that are due, one after the other."""
        for objSite in list(self.options.lstSites):
            # One from before a WordPress has an owner would open it to strangers when it comes back.
            if not self._blnOn or not objSite.blnOn or not objSite.intCopyDays or objSite.blnSetup:
                continue
            lstHave = [objCopy for objCopy in copies.all_in(self.kept(objSite)) if objCopy.strWhy != copies.BEFORE]
            dblLast = max(self._dicMissed.get(objSite.strId, 0.0), lstHave[0].dblMadeAt if lstHave else 0.0)
            if time.time() < dblLast + objSite.intCopyDays * _DAY:
                continue
            # Also when nothing changed: the next look is tomorrow, because reading everything takes a while too.
            self._dicMissed[objSite.strId] = time.time() - (objSite.intCopyDays - 1) * _DAY
            try:
                self.copy_now(objSite, Task("Backing up"), "")
            except (KitError, programs.ProgramError) as excError:
                strTitle = f"The website {objSite.strName} was not backed up"
                self.objEngine.announce_event(Kind.BACKUP_FAILED, strTitle, str(excError), Level.ERROR)

    # Programs

    def install_program(self, objProgram: Program, objTask: Task, strLine: str | None = None) -> str:
        """Gets one of the programs."""
        strVersion = getting.install(self.objKit, objProgram, self.objEngine.objPaths.downloads, objTask, strLine)
        if objProgram is backends.MARIADB and WINDOWS:
            # A newer line changes the databases for good. So it stays on this one while that gets its fixes.
            self.objKit.stay(objProgram, ".".join(strVersion.split(".")[:2]))
        return strVersion

    def update_program(self, objProgram: Program, objTask: Task, strLine: str | None = None) -> str:
        """Gets the newest version of a program. What uses it starts again with that, the control panel's way too."""
        objPanel = self._panel()
        if objPanel is not None and objPanel.objDoor.strWay and objPanel.objDoor.objProgram is objProgram:
            strVersion = objPanel.update_program(objProgram, objTask, strLine)
        else:
            strVersion = self.install_program(objProgram, objTask, strLine)
        if self.objDoor.strWay and self.objDoor.objProgram is objProgram:
            if self.objDoor.strWay == DIRECT and front.needs_rights():
                front.give_rights(self.objKit, objProgram, objTask)
            self.objDoor.stop()
        self.objEngine.background(self._bring, "websites")
        return strVersion

    def in_use(self, objProgram: Program) -> bool:
        """Says if a website needs a program, so that it cannot be taken away. One that is turned off counts too."""
        lstSites = self.options.lstSites
        if objProgram is backends.MARIADB:
            return any(objSite.strDatabase for objSite in lstSites)
        if lstSites and objProgram is house.server_for(self.options.strWebServer):
            return True
        return any(objSite.strPhp == objProgram.strId for objSite in lstSites) or (
            bool(self.names()) and objProgram is self.door().objProgram
        )

    def remove_program(self, objProgram: Program) -> None:
        """Takes a program away that no website needs any more."""
        if self.in_use(objProgram):
            raise KitError(f"A website uses {objProgram.strName}.")
        self.objKit.remove(objProgram)

    def look_for_programs(self, *, blnInstall: bool) -> None:
        """Looks for newer versions, and gets them when the user wants that and nobody has to type a password."""
        self.objKit.look()
        # The control panel looks after the web servers itself, when it is on.
        tupOurs = backends.ALL if self._panel() is None else (*backends.ALL_PHPS, backends.MARIADB)
        for objProgram in tupOurs if blnInstall else ():
            blnAsks = objProgram.objPackage is not None and objProgram.blnInPlace
            if self.objKit.newer(objProgram) and not blnAsks and not getting.needs_somebody(objProgram):
                try:
                    self.update_program(objProgram, Task("Updating"))
                except (KitError, DownloadError, runtimes.RuntimeProblem) as excError:
                    self.objEngine.announce_event(Kind.TASK_FAILED, f"{objProgram.strName} was not updated", str(excError))


def create(objEngine: Engine) -> Websites:
    """Makes the feature."""
    return Websites(objEngine)
