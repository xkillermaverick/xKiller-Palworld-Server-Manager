"""Looks for mods on websites: a search, cards with the results, and a view of one mod with its files."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QStandardPaths, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from ..core import text
from ..core.download import DownloadError
from ..core.language import Name, shown
from ..core.modstore import placing
from ..core.modstore.goods import PAGE, SORTS, Details, Found, ModFile, Wish
from ..core.modstore.judge import Fit
from ..core.modstore.keeper import Kept
from .forms import Choice, FeatureForm
from .modcards import CardGrid, ModCard, Picture, Pictures
from .widgets import Ask, Banner, Card, Empty, Group, Line, Page, Search, Tabs, button, clear, label, row, set_role

if TYPE_CHECKING:
    from ..core.addons import Addon
    from ..core.parts.modstore import ModStore
    from .window import Window

MOD_FILES = "Mods (*.zip *.7z *.rar *.pak)"
_MOST_FILES = 12  # Shown at once. A few mods have a hundred files.
_MOST_WORDS = 6000


def downloads_folder() -> Path:
    """Where the browser puts what it downloads."""
    strFolder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
    return Path(strFolder) if strFolder else Path.home() / "Downloads"


def get_file(frmWindow: Window, objPart: ModStore, objFound: Found, objFile: ModFile, objKept: Kept | None) -> bool:
    """Gets a file: right here when the website gives it to everybody, and otherwise with the browser."""
    if objKept is not None and frmWindow.objLatest.running:
        strNew = f"{objFound.strName} {objFile.strVersion}".strip()
        strText = f"The server stops for a moment to change to {strNew}, and starts again. The version from before is kept."
        if not Ask.sure(frmWindow, f"Update {objFound.strName}?", strText, "Update"):
            return False
    if objFile.strAddress:
        return frmWindow.objBridge.attempt(lambda: objPart.fetch(objFound, objFile))
    objPart.await_file(objFound, objFile, downloads_folder())
    QDesktopServices.openUrl(QUrl(objFile.strPage))
    return True


def what_it_is(objFile: ModFile, strMod: str) -> tuple[str, bool]:
    """Says what kind of mod a file holds, and whether it can go in a server."""
    if not objFile.tupInside:
        return "The website does not say what is in it", True
    objPlan = placing.sort_out(list(objFile.tupInside), strMod)
    if not objPlan.dicMoves:
        return placing.refuse(objFile.tupInside), False
    return objPlan.kinds, True


class Arriving(Banner):
    """Tells about a file that the browser is downloading."""

    def __init__(self, frmWindow: Window) -> None:
        """Stays away until there is something to say."""
        super().__init__()
        self.frmWindow, self.objBridge = frmWindow, frmWindow.objBridge
        self.wgtIcon.show_as("download", "indigo")
        self.objBridge.sigMods.connect(self.look)

    @property
    def part(self) -> ModStore | None:
        """The part of the app that waits for it."""
        return self.frmWindow.objEngine.objFeatures.get("mod_store")

    def look(self) -> None:
        """Shows how it goes."""
        objPart = self.part
        if objPart is None or not objPart.strArrival:
            self.hide()
        elif objPart.objAwaited is None:
            self.show_for(objPart.strArrival, ("Dismiss", objPart.stop_waiting))
        else:
            strHow = "On the page that opened, sign in and choose the slow or manual download. The rest goes by itself."
            self.show_for(f"{objPart.strArrival} {strHow}", ("Choose the file", self._pick), ("Stop", objPart.stop_waiting))

    def _pick(self) -> None:
        """Takes a file from another folder than the usual one."""
        strFile, _strKind = QFileDialog.getOpenFileName(
            self.frmWindow, shown("Choose the downloaded file"), str(downloads_folder()), MOD_FILES
        )
        if strFile and (objPart := self.part) is not None:
            self.objBridge.run(lambda: objPart.hand_over(Path(strFile)))


class ModView(QWidget):
    """Everything about one mod, and the button to get it."""

    def __init__(self, frmWindow: Window, objPictures: Pictures, fncBack: Callable[[], None]) -> None:
        """Prepares the places for its words, its files and what it needs."""
        super().__init__()
        self.frmWindow, self.objBridge, self.objPictures = frmWindow, frmWindow.objBridge, objPictures
        self.objFound: Found | None = None
        self.objDetails: Details | None = None
        self.objKept: Kept | None = None
        self.lstMissing: list[Addon] = []
        self._lstGet: list[QPushButton] = []
        layColumn = QVBoxLayout(self)
        layColumn.setContentsMargins(0, 0, 0, 0)
        layColumn.setSpacing(16)
        self.btnBack = button("Back to the results", fncBack)
        layColumn.addLayout(row(self.btnBack, 1))

        self.pnlHead = Card()
        self.lblName, self.lblBy = label("", "section"), label("", "soft")
        self.lblSummary, self.lblFit, self.lblState = label(), label("", "soft"), label("", "soft")
        self.btnGet = button("", self._go, "primary")
        self.btnPage = button("Open its page", self._open_page)
        layWords = QVBoxLayout()
        layWords.setSpacing(6)
        for wgtItem in (self.lblName, self.lblBy, self.lblSummary, self.lblFit, self.lblState):
            layWords.addWidget(wgtItem)
        layWords.addSpacing(8)
        layWords.addStretch(1)
        layWords.addLayout(row(self.btnGet, self.btnPage, 1))
        self._layHead = QHBoxLayout()
        self._layHead.setSpacing(20)
        self._layPicture = QVBoxLayout()
        self._layHead.addLayout(self._layPicture)
        self._layHead.addLayout(layWords, 1)
        self.pnlHead.layOuter.addLayout(self._layHead)
        layColumn.addWidget(self.pnlHead)
        self.layMore = QVBoxLayout()
        self.layMore.setSpacing(16)
        layColumn.addLayout(self.layMore)

    def show_mod(self, objFound: Found) -> None:
        """Shows what the results already told, and asks the website for the rest."""
        self.objFound, self.objDetails, self.objKept, self.lstMissing = objFound, None, None, []
        clear(self.layMore)
        clear(self._layPicture)
        wgtPicture = Picture(300)
        self._layPicture.addWidget(wgtPicture)
        self._layPicture.addStretch(1)
        self.objPictures.want(objFound.strPicture, wgtPicture.show_picture)
        self.lblName.setText(objFound.strName)
        lstBy = [
            f"Made by {objFound.strAuthor}" if objFound.strAuthor else "",
            f"version {objFound.strVersion}" if objFound.strVersion else "",
        ]
        lstBy += [text.updated(objFound.dblUpdated) if objFound.dblUpdated else ""]
        lstBy += [text.count(objFound.intLikes, "like"), text.count(objFound.intDownloads, "download")]
        self.lblBy.setText(shown(", ".join(filter(None, lstBy))))
        self.lblSummary.setText(objFound.strSummary)
        self.lblFit.setText(shown(f"{objFound.enmFit}."))
        set_role(self.lblFit, {Fit.SERVER: "good", Fit.UNKNOWN: "soft"}.get(objFound.enmFit, "warn"))
        self.lblState.setText(shown("Reading its page"))
        self.btnGet.hide()
        self.ask()

    @property
    def part(self) -> ModStore | None:
        """The part of the app that knows the websites."""
        return self.frmWindow.objEngine.objFeatures.get("mod_store")

    def ask(self) -> None:
        """Reads the page of the mod, and looks what of it is on the server."""
        objPart, objFound, objKnown = self.part, self.objFound, self.objDetails
        if objPart is None or objFound is None:
            return

        def work() -> tuple[Details, list[Addon], Kept | None] | str:
            """Runs away from the window."""
            try:
                objDetails = objKnown or objPart.details(objFound)
            except DownloadError as excError:
                return str(excError)
            return objDetails, objPart.missing(objDetails), objPart.installed(objFound)

        def done(varFound: tuple[Details, list[Addon], Kept | None] | str) -> None:
            """Shows it, unless another mod was opened meanwhile."""
            if objFound is not self.objFound:
                return
            if isinstance(varFound, str):
                self.lblState.setText(shown(varFound))
                return
            blnFirst = self.objDetails is None
            self.objDetails, self.lstMissing, self.objKept = varFound
            if blnFirst:
                self._fill()
            self.refresh()

        self.objBridge.run(work, done)

    # Filling

    def _fill(self) -> None:
        """Shows the files, what it needs, and what its author wrote."""
        assert self.objDetails is not None
        self._lstGet = []
        if self.objDetails.lstFiles:
            self.layMore.addWidget(self._files(self.objDetails.lstFiles))
        lstNeeds = [objNeed for objNeed in self.objDetails.lstNeeds if not placing.loader_of(objNeed.strName)]
        if lstNeeds:
            pnlNeeds = Group("What its author says it needs")
            for objNeed in lstNeeds:
                btnOpen = button("Open its page", lambda strPage=objNeed.strPage: QDesktopServices.openUrl(QUrl(strPage)))
                btnOpen.setAccessibleName(shown(f"Open the page of {objNeed.strName}"))
                pnlNeeds.add(Line(Name(objNeed.strName), objNeed.strNote, btnOpen if objNeed.strPage else None))
            self.layMore.addWidget(pnlNeeds)
        strWords = self.objDetails.strText
        if strWords:
            pnlAbout = Card("What its author writes")
            blnLong = len(strWords) > _MOST_WORDS
            pnlAbout.add(label(strWords[:_MOST_WORDS].rsplit(" ", 1)[0] + " ..." if blnLong else strWords))
            if blnLong:
                pnlAbout.add_row(button("Read the rest", self._open_page), 1)
            self.layMore.addWidget(pnlAbout)

    def _files(self, lstFiles: list[ModFile]) -> Group:
        """The list of files. The rest of a long one appears after a click."""
        pnlFiles = Group("Files")
        for objFile in lstFiles[:_MOST_FILES]:
            pnlFiles.add(self._file(objFile))
        if len(lstFiles) > _MOST_FILES:

            def more() -> None:
                """Shows the other files too."""
                btnMore.hide()
                for objFile in lstFiles[_MOST_FILES:]:
                    pnlFiles.add(self._file(objFile))
                self.refresh()

            btnMore = button(f"Show all {len(lstFiles)} files", more)
            pnlFiles.add_row(btnMore, 1, blnJoined=False)
        return pnlFiles

    def _file(self, objFile: ModFile) -> Line:
        """One file: its name, what is in it, and the button to get it."""
        assert self.objFound is not None
        strKind, blnFits = what_it_is(objFile, self.objFound.strName)
        lstFacts = [
            objFile.strGroup if objFile.strGroup != "Main" else "",
            strKind,
            text.size(objFile.intSize) if objFile.intSize else "",
            text.day(objFile.dblAt) if objFile.dblAt else "",
        ]
        strFacts = ". ".join(strFact.rstrip(".") for strFact in lstFacts if strFact)
        strName = objFile.strName or self.objFound.strName
        if objFile.strVersion and objFile.strVersion not in strName:
            strName = f"{strName} {objFile.strVersion}"
        btnGet = button("Get it", lambda: self._get(objFile)) if blnFits else None
        if btnGet is not None:
            btnGet.setAccessibleName(shown(f"Get {strName}"))
            btnGet.setProperty("file", objFile.strId)
            self._lstGet.append(btnGet)
        return Line(strName, "\n".join(filter(None, (objFile.strText[:300], strFacts))), btnGet)

    # Acting

    @property
    def best(self) -> ModFile | None:
        """The file to offer first. Nothing when there are several to choose from."""
        if self.objDetails is None:
            return None
        lstMain = [
            objFile
            for objFile in self.objDetails.lstFiles
            if objFile.strGroup in ("Main", "") and what_it_is(objFile, self.objDetails.objFound.strName)[1]
        ]
        return lstMain[0] if len(lstMain) == 1 or (lstMain and lstMain[0].strAddress) else None

    def refresh(self) -> None:
        """Makes the button say what comes next."""
        if self.objDetails is None:
            return
        blnIdle = self.frmWindow.objLatest.objTask is None
        lstFiles = self.objDetails.lstFiles
        objBest = self.best
        strGet = "Add to the server" if objBest is not None and objBest.strAddress else "Get it on the website"
        strState = ""
        if self.objKept is not None:
            blnNow = any(objFile.strId == self.objKept.strFile for objFile in lstFiles)
            strState = "It is on your server."
            if self.objKept.strVersion:
                strState = f"Version {self.objKept.strVersion} is on your server."
            if blnNow and (objBest is None or objBest.strId == self.objKept.strFile):
                objBest = None
            elif objBest is not None:
                strGet = f"Update to {objBest.strVersion}" if objBest.strVersion else "Update"
        elif not lstFiles:
            strState = "It has no files to download."
        elif objBest is None:
            strState = "Choose one of its files below." if self._lstGet else "Nothing in it can go in a server."
        lstFit = [objAddon for objAddon in self.lstMissing if objAddon.fits(self._windows)]
        if self.lstMissing and self.objKept is None and (objBest is not None or self._lstGet):
            strNames = " and ".join(objAddon.strName for objAddon in self.lstMissing)
            strState = f"It needs {strNames}, which your server does not have yet."
            if len(lstFit) < len(self.lstMissing):
                strState = f"It needs {strNames}, which only works with the Windows version of the server."
            strGet = f"Install {strNames}"
        self.lblState.setText(shown(strState))
        self.lblState.setVisible(bool(strState))
        self.btnGet.setText(shown(strGet))
        blnInstall = bool(self.lstMissing) and self.objKept is None
        self.btnGet.setVisible(
            bool(self._lstGet) and (len(lstFit) == len(self.lstMissing) if blnInstall else objBest is not None)
        )
        self.btnGet.setEnabled(blnIdle)
        for btnGet in self._lstGet:
            blnHere = self.objKept is not None and btnGet.property("file") == self.objKept.strFile
            btnGet.setText(shown("Installed" if blnHere else "Get it"))
            btnGet.setEnabled(blnIdle and not blnHere and not blnInstall)

    @property
    def _windows(self) -> bool:
        """Says if the server is the Windows version."""
        objLayout = self.frmWindow.objEngine.objLayout
        return objLayout is None or objLayout.blnWindows

    def _go(self) -> None:
        """Does what the button says: installs a loader, or gets the mod."""
        if self.lstMissing and self.objKept is None:
            lstMissing = self.lstMissing
            strNames = " and ".join(objAddon.strName for objAddon in lstMissing)
            strRestart = "The server restarts to load it. " if self.frmWindow.objLatest.running else ""
            if Ask.sure(
                self.frmWindow,
                f"Install {strNames}?",
                f"{strRestart}It comes from its authors' own GitHub page. Other people made it, so ask them for help with it.",
                "Install",
            ):
                self.objBridge.attempt(lambda: self.frmWindow.objEngine.install_addon(*lstMissing))
        elif (objBest := self.best) is not None:
            self._get(objBest)

    def _get(self, objFile: ModFile) -> None:
        """Gets one file."""
        if self.part is not None and self.objFound is not None:
            get_file(self.frmWindow, self.part, self.objFound, objFile, self.objKept)

    def _open_page(self) -> None:
        """Opens the mod on its website."""
        if self.objFound is not None and self.objFound.strPage:
            QDesktopServices.openUrl(QUrl(self.objFound.strPage))


class FindMods(QWidget):
    """The tab that looks for mods."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the choices, the search and the place for the results."""
        super().__init__()
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        self.objPictures = Pictures(self)
        self.lstSources: list[str] = []
        self.strSource = ""
        self._blnChoosing = False  # The websites are shown although some are on.
        self._intAsked = self._intPage = 0
        self._blnBusy = True
        layColumn = QVBoxLayout(self)
        layColumn.setContentsMargins(0, 0, 0, 0)
        layColumn.setSpacing(16)

        self.pnlSetup = FeatureForm(self.objBridge, "mod_store")
        objOptions = self.objEngine.settings.objModStore
        frmInside = self.pnlSetup.pnlInside
        frmInside.switch(
            "Nexus Mods",
            "The largest collection. You need a free account there, and download with your browser. "
            "This app then finds the file and puts it in the right folder.",
            objOptions,
            "blnNexus",
        )
        frmInside.switch(
            "Thunderstore", "A small collection. No account is needed, and one click is enough.", objOptions, "blnThunder"
        )
        frmInside.switch(
            "Look for new versions once a day", "Tells you when a mod from a website has one.", objOptions, "blnLook"
        )
        frmInside.switch(
            "Install new versions while nobody is playing",
            "Only for mods from Thunderstore. The version from before is kept, so you can go back.",
            objOptions,
            "blnInstall",
        )
        layColumn.addWidget(self.pnlSetup)

        self.wgtResults = QWidget()
        layResults = QVBoxLayout(self.wgtResults)
        layResults.setContentsMargins(0, 0, 0, 0)
        layResults.setSpacing(14)
        self.txtSearch = Search("Search for mods")
        self.cboCategory, self.cboSort = Choice(), Choice()
        self.cboCategory.addItem(shown("All kinds"), "")
        self.cboCategory.setAccessibleName(shown("Kind"))
        self.cboSort.setAccessibleName(shown("Order"))
        for strSort, strWords in SORTS.items():
            self.cboSort.addItem(shown(strWords), strSort)
        self.btnSites = button("Websites", self._choose_sites)
        self._layTop = row(self.txtSearch, self.cboCategory, self.cboSort, self.btnSites, intSpacing=10)
        self._layTop.setStretch(0, 1)
        layResults.addLayout(self._layTop)
        self.wgtWhich: Tabs | None = None
        self.lblCount = label("", "soft")
        self._layCount = row(self.lblCount, intSpacing=12)
        layResults.addLayout(self._layCount)
        self.wgtGrid = CardGrid()
        layResults.addWidget(self.wgtGrid)
        self.wgtNone = Empty("puzzle", "")
        self.wgtNone.hide()
        layResults.addWidget(self.wgtNone)
        self.btnMore = button("Show more", lambda: self.look(blnMore=True))
        self.btnMore.hide()
        layResults.addLayout(row(1, self.btnMore, 1))
        layColumn.addWidget(self.wgtResults)

        self.wgtMod = ModView(frmWindow, self.objPictures, self.back)
        self.wgtMod.hide()
        layColumn.addWidget(self.wgtMod)

        self._tmrTyping = QTimer(self, singleShot=True, interval=450)
        self._tmrTyping.timeout.connect(self.look)
        self.txtSearch.textChanged.connect(lambda _strText: self._tmrTyping.start())
        self.txtSearch.returnPressed.connect(self.look)
        self.cboCategory.currentIndexChanged.connect(lambda _intIndex: self.look())
        self.cboSort.currentIndexChanged.connect(lambda _intIndex: self.look())
        self.destroyed.connect(self.objPictures.close)
        self.refresh()

    @property
    def part(self) -> ModStore | None:
        """The part of the app that knows the websites."""
        return self.objEngine.objFeatures.get("mod_store")

    # What is shown

    def refresh(self) -> None:
        """Shows the choices until a website is on, and the results from then on."""
        objPart = self.part
        lstSources = [objSource.strId for objSource in objPart.sources] if objPart is not None else []
        if lstSources != self.lstSources:
            self.lstSources = lstSources
            self._show_which()
        if not lstSources:
            self._blnChoosing = True  # They stay in view until "Done", also when the first website is on.
        self.btnSites.setText(shown("Done" if self._blnChoosing else "Websites"))
        blnOpen = self.wgtMod.isVisibleTo(self)
        self.pnlSetup.setVisible(not blnOpen and self._blnChoosing)
        self.wgtResults.setVisible(not blnOpen and bool(lstSources))
        blnBusy = self.frmWindow.objLatest.objTask is not None
        if blnOpen:
            if self._blnBusy and not blnBusy:
                self.wgtMod.ask()  # A job ended, so something may have been installed.
            self.wgtMod.refresh()
        self._blnBusy = blnBusy

    def _show_which(self) -> None:
        """Shows a choice between the websites, when there is one."""
        if self.wgtWhich is not None:
            self.wgtWhich.setParent(None)
            self.wgtWhich.deleteLater()
            self.wgtWhich = None
        if not self.lstSources:
            self.strSource = ""
            return
        assert self.part is not None
        if len(self.lstSources) > 1:
            self.wgtWhich = Tabs([objSource.strName for objSource in self.part.sources])
            self._layCount.insertWidget(0, self.wgtWhich)
            if self.strSource in self.lstSources:
                self.wgtWhich.pick(self.lstSources.index(self.strSource))
            self.wgtWhich.sigChosen.connect(self._change_source)
        if self.strSource not in self.lstSources:
            self._change_source(0)

    def _change_source(self, intIndex: int) -> None:
        """Looks on another website."""
        self.strSource = self.lstSources[intIndex]
        self.cboCategory.blockSignals(True)
        self.cboCategory.clear()
        self.cboCategory.addItem(shown("All kinds"), "")
        self.cboCategory.blockSignals(False)
        self.look()

    def _choose_sites(self) -> None:
        """Shows or hides the choices about websites."""
        self._blnChoosing = not self._blnChoosing
        self.refresh()

    # Looking

    def look(self, *, blnMore: bool = False) -> None:
        """Asks the website, away from the window. Only the answer to the last question is shown."""
        self._tmrTyping.stop()
        objPart, strSource = self.part, self.strSource
        if objPart is None or not strSource:
            return
        self._intAsked += 1
        intAsked, self._intPage = self._intAsked, self._intPage + 1 if blnMore else 0
        objWish = Wish(
            self.txtSearch.text().strip(), self.cboCategory.currentData() or "", self.cboSort.currentData(), self._intPage
        )
        self.btnMore.setEnabled(False)
        if not blnMore:
            self.objPictures.forget()
            self.lblCount.setText(shown("Looking"))

        def work() -> Any:
            """Runs away from the window."""
            try:
                tupFound = objPart.find(strSource, objWish)
                return tupFound, objPart.source(strSource).categories(), {objKept.strMod for objKept in objPart.kept()}
            except DownloadError as excError:
                return str(excError)

        self.objBridge.run(work, lambda varFound: self._show(varFound, blnMore) if intAsked == self._intAsked else None)

    def _show(self, varFound: Any, blnMore: bool) -> None:
        """Shows the results, or why there are none."""
        self.btnMore.setEnabled(True)
        if isinstance(varFound, str):
            self.lblCount.setText("")
            self.btnMore.setText(shown("Try again"))
            self.btnMore.show()
            self.wgtNone.setText(shown(varFound))
            self.wgtNone.setVisible(not blnMore)
            if blnMore:
                self._intPage -= 1
                self.frmWindow.say(varFound, "bad")
            else:
                self._intPage = -1
                self.wgtGrid.show_cards([])
            return
        (intAll, lstFound), lstCategories, setHave = varFound
        if self.cboCategory.count() == 1:
            self.cboCategory.blockSignals(True)
            for strCategory in lstCategories:
                self.cboCategory.addItem(shown(strCategory), strCategory)
            self.cboCategory.blockSignals(False)
        lstCards = [ModCard(objFound, objFound.strId in setHave, self.open_mod) for objFound in lstFound]
        self.wgtGrid.show_cards(lstCards, blnMore=blnMore)
        for wgtCard in lstCards:
            self.objPictures.want(wgtCard.objFound.strPicture, wgtCard.show_picture)
        self.lblCount.setText(shown(text.count(intAll, "mod") if intAll else ""))
        self.wgtNone.setText(shown("Nothing was found. Try other words, or all kinds."))
        self.wgtNone.setVisible(not intAll)
        self.btnMore.setText(shown("Show more"))
        self.btnMore.setVisible((self._intPage + 1) * PAGE < intAll)

    # One mod

    def open_mod(self, objFound: Found) -> None:
        """Shows one mod instead of the results."""
        self.wgtMod.show_mod(objFound)
        self.wgtMod.show()
        self.refresh()
        self._to_top()
        self.wgtMod.btnBack.setFocus(Qt.FocusReason.OtherFocusReason)

    def back(self) -> None:
        """Shows the results again, where they were."""
        objFound, objKept = self.wgtMod.objFound, self.wgtMod.objKept
        self.wgtMod.hide()
        self.refresh()
        if not self.strSource:
            return
        for wgtCard in self.wgtGrid.lstCards:
            if objFound is not None and wgtCard.objFound.strId == objFound.strId:
                wgtCard.mark(objKept is not None)
                wgtCard.setFocus(Qt.FocusReason.OtherFocusReason)
                QTimer.singleShot(0, wgtCard, lambda wgtCard=wgtCard: self._bring(wgtCard))

    def _page(self) -> Any:
        """The page this is on, which scrolls."""
        wgtAbove = self.parentWidget()
        while wgtAbove is not None and not isinstance(wgtAbove, Page):
            wgtAbove = wgtAbove.parentWidget()
        return wgtAbove

    def _to_top(self) -> None:
        """Starts at the top of what is shown."""
        if (frmPage := self._page()) is not None:
            frmPage.verticalScrollBar().setValue(0)

    def _bring(self, wgtCard: ModCard) -> None:
        """Scrolls to the card that was open."""
        if (frmPage := self._page()) is not None:
            frmPage.ensureWidgetVisible(wgtCard, 0, 80)
