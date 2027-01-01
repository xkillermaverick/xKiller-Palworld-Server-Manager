"""Looks for mods on the websites the user chose, fetches them, and tells about new versions once a day."""

from __future__ import annotations

import threading
import time
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

from ..addons import LOADERS, Addon
from ..download import DownloadError
from ..engine import Busy, Engine
from ..events import Kind, Level
from ..features import BaseRuntime
from ..modstore import ArrivalChanged, byhand, placing
from ..modstore.arrivals import Awaited, md5_of
from ..modstore.goods import Details, Found, Have, ModFile, Source, Wish
from ..modstore.judge import Fit
from ..modstore.keeper import FILE, Kept, Origin
from ..modstore.nexus import Nexus
from ..modstore.shown import SOURCES
from ..modstore.thunder import Thunder
from ..tasks import Task

DAY = 86400


class ModStore(BaseRuntime):
    """The websites with mods, and everything between finding one and having it on the server."""

    def __init__(self, objEngine: Engine) -> None:
        """Starts with nothing found."""
        super().__init__(objEngine)
        self.tupSources: tuple[Source, ...] = (Nexus(), Thunder())
        self.dicNewer: dict[str, ModFile] = {}
        self.dblCheckedAt: float | None = None
        self.strProblem = ""
        self.objAwaited: Awaited | None = None
        self.strArrival = ""  # What the page says about the download somebody went for.
        self.dicTasks: dict[tuple[str, str], Task] = {}  # The last job for each mod, so that its page can follow it.
        self._dblNext = time.time() + 60
        self._setSaid: set[tuple[str, str]] = set()
        self._setTried: set[tuple[str, str]] = set()
        self._lckChecking = threading.Lock()

    @property
    def options(self):
        """The user's choices for this part."""
        return self.objEngine.settings.objModStore

    @property
    def sources(self) -> list[Source]:
        """The websites that are turned on."""
        dicOn = {Nexus.strId: self.options.blnNexus, Thunder.strId: self.options.blnThunder}
        return [objSource for objSource in self.tupSources if dicOn[objSource.strId]]

    def source(self, strId: str) -> Source:
        """One website that is turned on."""
        for objSource in self.sources:
            if objSource.strId == strId:
                return objSource
        raise DownloadError("That website is turned off.")

    # Looking around

    def find(self, strSource: str, objWish: Wish) -> tuple[int, list[Found]]:
        """Looks for mods on one website."""
        return self.source(strSource).find(objWish)

    def details(self, objFound: Found) -> Details:
        """Reads the page of one mod."""
        return self.source(objFound.strSource).details(objFound)

    def missing(self, objDetails: Details, objFile: ModFile | None = None) -> list[Addon]:
        """The loaders that a mod needs and this server does not have."""
        objLayout = self.objEngine.objLayout
        if objLayout is None:
            return []
        dicThere = {placing.UE4SS: placing.script_folder(objLayout), placing.SCHEMA: placing.schema_folder(objLayout)}
        return [objAddon for objAddon in self.loaders(objDetails, objFile) if dicThere.get(objAddon.strId) is None]

    @staticmethod
    def loaders(objDetails: Details, objFile: ModFile | None = None) -> list[Addon]:
        """The loaders that a mod needs, told by its files and by its page."""
        setWanted = {placing.loader_of(objNeed.strName) for objNeed in objDetails.lstNeeds}
        lstFiles = [objFile] if objFile is not None else objDetails.lstFiles[:1]
        for objOne in lstFiles:
            setWanted.update(placing.sort_out(list(objOne.tupInside), objDetails.objFound.strName).needs)
        if placing.SCHEMA in setWanted:
            setWanted.add(placing.UE4SS)
        return [objAddon for objAddon in LOADERS if objAddon.strId in setWanted]

    def by_hand(self, objDetails: Details) -> list[byhand.Step]:
        """What to do for whoever wants to install a mod without this app. Nothing when it cannot work here."""
        objFound, objFile = objDetails.objFound, objDetails.best or next(iter(objDetails.lstFiles), None)
        blnPlayer, objLayout = objFound.enmFit is Fit.PLAYER, self.objEngine.objLayout
        lstLoaders = self.loaders(objDetails, objFile) if blnPlayer else self.missing(objDetails, objFile)
        if blnPlayer:
            objLayout = byhand.players_own()
        if objLayout is None or objFound.enmFit is Fit.OTHER:
            return []
        if not all(objAddon.fits(objLayout.blnWindows) for objAddon in lstLoaders):
            return []
        strSite = SOURCES.get(objFound.strSource, "")
        return byhand.steps(objLayout, objFile, objFound.strName, strSite, objFound.strPage, lstLoaders, blnPlayer=blnPlayer)

    def installed(self, objFound: Found) -> Kept | None:
        """The entry of this mod, when it is on the server."""
        objLayout = self.objEngine.objLayout
        if objLayout is None:
            return None
        for objKept in self.objEngine.objMods.kept(objLayout):
            if (objKept.strSource, objKept.strMod) == (objFound.strSource, objFound.strId):
                return objKept
        return None

    # Getting one

    @staticmethod
    def origin(objFound: Found, objFile: ModFile) -> Origin:
        """What is remembered about where a mod came from."""
        return Origin(
            strName=objFound.strName,
            strSource=objFound.strSource,
            strMod=objFound.strId,
            strFile=objFile.strId,
            strVersion=objFile.strVersion or objFound.strVersion,
            strAuthor=objFound.strAuthor,
            strPage=objFound.strPage,
        )

    def fetch(self, objFound: Found, objFile: ModFile, lstNeeds: Sequence[Addon] = ()) -> Task:
        """Downloads a file that the website gives to everybody, and puts it in the server with the loaders it needs."""
        objKept, objFrom = self.installed(objFound), self.origin(objFound, objFile)
        return self._noted(
            objFrom,
            self.objEngine.fetch_mod(
                objFile, objFrom, strReplaces=objKept.strId if objKept else "", tupNeeds=tuple(lstNeeds)
            ),
        )

    def _noted(self, objFrom: Origin, objTask: Task) -> Task:
        """Remembers the job for a mod."""
        self.dicTasks[objFrom.strSource, objFrom.strMod] = objTask
        return objTask

    def await_file(self, objFound: Found, objFile: ModFile, pthFolder: Path, lstNeeds: Sequence[Addon] = ()) -> None:
        """Waits for a file that somebody downloads with their browser."""
        objKept = self.installed(objFound)
        self.dicTasks.pop((objFound.strSource, objFound.strId), None)
        self.objAwaited = Awaited(objFound, objFile, pthFolder, objKept.strId if objKept else "", tuple(lstNeeds))
        self._tell(f"Waiting for {objFile.strName or objFound.strName} in your downloads folder.")

    def stop_waiting(self) -> None:
        """Forgets about the file."""
        self.objAwaited = None
        self._tell("")

    def _tell(self, strWords: str) -> None:
        """Says on the page how it goes."""
        if strWords != self.strArrival:
            self.strArrival = strWords
            self.objEngine.objBus.publish(ArrivalChanged())

    def _look_for_file(self) -> None:
        """Takes the file in when it is complete."""
        objAwaited = self.objAwaited
        if objAwaited is None:
            return
        if objAwaited.over:
            self.stop_waiting()
            return
        pthFile = objAwaited.look()
        if pthFile is None:
            if objAwaited.coming:
                self._tell("Your browser is downloading it.")
            return
        if self.objEngine.busy:
            self._tell("The file is here. It goes in as soon as the server is done with something else.")
            return
        self.objAwaited = None
        try:
            objFrom = self._recognize(objAwaited, pthFile)
            self._tell("")
            self.take_in(pthFile, objFrom, objAwaited.strReplaces, objAwaited.tupNeeds)
        except (Busy, OSError, ValueError) as excError:
            self._tell(str(excError))
            self.objEngine.report_problem(f"{objAwaited.objFound.strName} could not be added", str(excError))

    def _recognize(self, objAwaited: Awaited, pthFile: Path) -> Origin:
        """Asks the website which file this is. People can pick another one there than they did here."""
        objFrom = self.origin(objAwaited.objFound, objAwaited.objFile)
        try:
            tupKnown = self.source(objAwaited.objFound.strSource).recognize(md5_of(pthFile))
        except DownloadError:
            return objFrom
        if tupKnown is None:
            return objFrom
        objFound, objFile = tupKnown
        if objFound.strId != objAwaited.objFound.strId:
            objAwaited.strReplaces = ""
        return self.origin(objFound, objFile)

    def hand_over(self, pthFile: Path) -> Task:
        """Takes a file that somebody picked, instead of the one this part is waiting for."""
        objAwaited = self.objAwaited
        if objAwaited is None:
            raise ValueError("Nothing is waiting for a file any more. Get the mod again.")
        objTask = self.take_in(pthFile, self._recognize(objAwaited, pthFile), objAwaited.strReplaces, objAwaited.tupNeeds)
        self.stop_waiting()
        return objTask

    def take_in(self, pthFile: Path, objFrom: Origin, strReplaces: str = "", tupNeeds: tuple[Addon, ...] = ()) -> Task:
        """Puts a file that is on this computer in the server. The file itself stays where it is."""
        return self._noted(objFrom, self.objEngine.renew_mod(pthFile, objFrom, strReplaces, tupNeeds))

    def sent(self, objFound: Found, objFile: ModFile, pthFile: Path, lstNeeds: Sequence[Addon] = ()) -> Task:
        """Installs a file that came through the control panel, and deletes it there. The website says which one it is."""
        objKept = self.installed(objFound)
        objAwaited = Awaited(objFound, objFile, pthFile.parent, objKept.strId if objKept else "", tuple(lstNeeds))
        objFrom = self._recognize(objAwaited, pthFile)
        objTask = self.objEngine.renew_mod(pthFile, objFrom, objAwaited.strReplaces, objAwaited.tupNeeds, blnOurs=True)
        if self.objAwaited is not None and self.objAwaited.objFound.strId == objFound.strId:
            self.stop_waiting()
        # The page that is open follows the mod it is about, even when the file was another one.
        self.dicTasks[objFound.strSource, objFound.strId] = objTask
        return self._noted(objFrom, objTask)

    # New versions

    def tick(self, dblNow: float) -> None:
        """Waits for a file, looks for new versions once a day, and installs them when nobody is playing."""
        if self.objAwaited is not None:
            self._look_for_file()
        if self.options.blnLook and dblNow >= self._dblNext:
            self._dblNext = dblNow + DAY
            self.objEngine.background(self.check, "mod-update-check")
        elif self.options.blnInstall and self.dicNewer and not self.objEngine.busy:
            self._install()

    def kept(self) -> list[Kept]:
        """The mods on this server that came from a website."""
        objLayout = self.objEngine.objLayout
        if objLayout is None:
            return []
        return [objKept for objKept in self.objEngine.objMods.kept(objLayout) if objKept.strSource != FILE]

    def newer(self) -> list[tuple[Kept, ModFile]]:
        """What is installed and has a newer version."""
        return [
            (objKept, self.dicNewer[objKept.strId])
            for objKept in self.kept()
            if objKept.strId in self.dicNewer and self.dicNewer[objKept.strId].strId != objKept.strFile
        ]

    def check(self) -> None:
        """Asks each website about everything that came from it, in one question."""
        with self._lckChecking:
            self.strProblem = ""
            lstKept = self.kept()
            dicNewer: dict[str, ModFile] = {}
            for objSource in self.sources:
                lstHave = [
                    Have(objKept.strId, objKept.strMod, objKept.strFile, objKept.strVersion)
                    for objKept in lstKept
                    if objKept.strSource == objSource.strId
                ]
                if not lstHave:
                    continue
                try:
                    dicNewer |= objSource.newer(lstHave)
                except DownloadError as excError:
                    self.strProblem = str(excError)
            self.dicNewer = dicNewer
            if not self.strProblem:
                self.dblCheckedAt = time.time()
            for objKept, objFile in self.newer():
                if (objKept.strId, objFile.strId) not in self._setSaid:
                    self._setSaid.add((objKept.strId, objFile.strId))
                    strTitle = f"{objKept.strName} {objFile.strVersion} is out" if objFile.strVersion else ""
                    self.objEngine.announce_event(
                        Kind.UPDATE_AVAILABLE, strTitle or f"There is a newer {objKept.strName}", "", Level.INFO
                    )
            self.objEngine.objBus.publish(ArrivalChanged())

    def update(self, objKept: Kept, objFile: ModFile) -> Task:
        """Gets a new version that the website gives to everybody."""
        objFrom = Origin(
            objKept.strName,
            objKept.strSource,
            objKept.strMod,
            objFile.strId,
            objFile.strVersion,
            objKept.strAuthor,
            objKept.strPage,
        )
        return self.objEngine.fetch_mod(objFile, objFrom, strReplaces=objKept.strId)

    def as_found(self, objKept: Kept) -> Found:
        """What is installed, in the form of a result, so that its page can be opened."""
        return replace(
            Found(objKept.strSource, objKept.strMod, objKept.strName),
            strAuthor=objKept.strAuthor,
            strVersion=objKept.strVersion,
            strPage=objKept.strPage,
        )

    def _install(self) -> None:
        """Installs one new version. The next one waits its turn, and one that failed is not tried again."""
        objEngine = self.objEngine
        objMetrics = objEngine.objSnapshot.objMetrics
        if objMetrics is not None and objMetrics.intPlayers:
            return
        for objKept, objFile in self.newer():
            if objFile.strAddress and (objKept.strId, objFile.strId) not in self._setTried:
                self._setTried.add((objKept.strId, objFile.strId))
                try:
                    self.update(objKept, objFile)
                except Busy:
                    self._setTried.discard((objKept.strId, objFile.strId))
                return


create = ModStore
