"""The mods of a server of another game: what is there, its loader, a file of one's own, and the website with more."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QScrollArea, QWidget

from ..core import text
from ..core.download import DownloadError
from ..core.games.server import GameServer
from ..core.games.stores import Mod, Store
from ..core.language import Name, shown
from ..core.modstore.goods import Found
from .links import go, show_place
from .widgets import Ask, Group, Icon, Line, Page, Search, Switch, button, label

if TYPE_CHECKING:
    from .window import Window


def _together(*lstParts: QWidget) -> QWidget:
    """Some controls side by side at the end of a line."""
    wgtBox = QWidget()
    layBox = QHBoxLayout(wgtBox)
    layBox.setContentsMargins(0, 0, 0, 0)
    layBox.setSpacing(8)
    for wgtOne in lstParts:
        if hasattr(wgtOne, "setAutoDefault"):
            wgtOne.setAutoDefault(False)
        layBox.addWidget(wgtOne)
    return wgtBox


class GameMods(Page):
    """The tab with its mods."""

    def __init__(self, frmWindow: Window, objServer: GameServer, fncBegin: Callable[[bool], object]) -> None:
        """Starts empty. ``fncBegin`` shows that a job began, or says why not."""
        super().__init__("")
        self.frmWindow, self.objServer, self._fncBegin = frmWindow, objServer, fncBegin
        self.pnlMods = Group("")
        self.add(self.pnlMods)
        self.finish()

    def show_mods(self) -> None:
        """Draws the list again."""
        objMods = self.objServer.mods
        self.pnlMods.empty()
        if objLoader := objMods.loader:
            self._draw_one(objLoader, objLoader.strVersion or "Without it no mod is loaded")
        lstAll = objMods.here()
        for objMod in lstAll:
            strAbout = " · ".join(strOne for strOne in (objMod.strVersion, shown(text.size(objMod.intSize))) if strOne)
            self._draw_one(objMod, Name(strAbout), lambda objMod=objMod: self._delete(objMod))
        if strMissing := objMods.missing:
            self.pnlMods.add(label(strMissing, "soft"))
            lstGet = [button(f"Get {strName}", lambda strName=strName: self._loader(strName)) for strName in objMods.offered]
            if lstGet:
                self.pnlMods.add_row(*lstGet, 1, blnJoined=True)
            return
        if not lstAll:
            self.pnlMods.add(label("No mods yet.", "soft"))
        blnStore = objMods.store is not None
        lstButtons = [button("Find mods", self._find, "primary")] if blnStore else []
        lstButtons.append(button("Add file", self._file))
        if blnStore and (lstAll or objLoader):
            lstButtons.append(button("Update all", self._update))
        lstButtons.append(button("Open folder", self._folder))
        for btnOne in lstButtons:
            btnOne.setAutoDefault(False)
        self.pnlMods.add_row(*lstButtons, 1, blnJoined=not lstAll)

    def _draw_one(self, objMod: Mod, strAbout: str, fncDelete: Callable[[], None] | None = None) -> None:
        """One line of the list: its name, its switch, and a way to delete it."""
        chkOn = Switch(objMod.strName, objMod.blnOn)
        chkOn.toggled.connect(lambda blnOn: self._change(lambda: self.objServer.mods.turn(objMod, blnOn)))
        lstParts: list[QWidget] = [chkOn]
        if fncDelete is not None:
            btnDelete = button("Delete", fncDelete)
            btnDelete.setAccessibleDescription(objMod.strName)
            lstParts.insert(0, btnDelete)
        strIcon = "puzzle" if fncDelete is not None else "box"
        self.pnlMods.add(Line(Name(objMod.strName), strAbout, _together(*lstParts), wgtLead=Icon(strIcon, "soft", 18)))

    def _change(self, fncDo: Callable[[], object]) -> None:
        """Changes the folder. A server that runs has read it already, and on Windows holds on to it."""
        try:
            fncDo()
        except OSError as excError:
            strWhy = excError.strerror or str(excError)
            self.frmWindow.say("Stop the server first." if self.objServer.objRunner.running else strWhy, "warn")
        else:
            if self.objServer.objRunner.running:
                self.frmWindow.say("It counts after the next start.", "")
        QTimer.singleShot(0, self.show_mods)

    def _delete(self, objMod: Mod) -> None:
        """Deletes one, after asking."""
        if Ask.sure(
            self, f"Delete {objMod.strName}?", "Its settings stay in the folder of the server.", "Delete", blnDanger=True
        ):
            self._change(lambda: self.objServer.mods.delete(objMod))

    def _folder(self) -> None:
        """Opens the folder, which is made with the first mod."""
        pthFolder = self.objServer.mods.folder
        if pthFolder is not None:
            self._change(lambda: pthFolder.mkdir(parents=True, exist_ok=True))
            show_place(pthFolder)

    def _file(self) -> None:
        """Takes files that somebody has already."""
        lstFiles, _strKind = QFileDialog.getOpenFileNames(self, shown("Add file"))
        for strFile in lstFiles:
            if not self.frmWindow.objBridge.attempt(lambda strFile=strFile: self.objServer.mods.add(Path(strFile))):
                break
        self.show_mods()

    def _closed(self) -> bool:
        """Says if the server is closed. What it runs with cannot be replaced before."""
        if self.objServer.objRunner.running:
            self.frmWindow.say("Stop the server first.", "warn")
        return not self.objServer.objRunner.running

    def _loader(self, strName: str) -> None:
        """Gets the program that loads mods."""
        if self._closed():
            self._job(f"Getting {strName}", lambda objTask: self.objServer.mods.get_loader(strName, objTask), "", strName)

    def _update(self) -> None:
        """Gets what is newer."""
        if not self._closed():
            return
        self._job("Updating mods", self.objServer.mods.update, "Every mod is up to date.")

    def get(self, objFound: Found) -> None:
        """Gets one that was found, and what it needs."""
        self._job(f"Getting {objFound.strName}", lambda objTask: self.objServer.mods.get(objFound.strId, objTask), "")

    def _job(self, strTitle: str, fncDo: Callable, strNothing: str, strName: str = "") -> None:
        """Does something that takes a while, and shows the list again at its end."""
        objBridge = self.frmWindow.objBridge

        def work(objTask) -> None:
            """The slow part. The last words come through the bridge, because this is another thread."""
            lstCame = fncDo(objTask)
            strCame = f"{strName} is installed" if strName else f"{text.count(len(lstCame), 'mod')} added"
            objBridge.sigNotice.emit(strCame if lstCame else strNothing, "good")

        self._fncBegin(self.objServer.begin(strTitle, work))
        tmrEnd = QTimer(self, interval=500)

        def look() -> None:
            """Waits for the end."""
            if self.objServer.objTask is None:
                tmrEnd.stop()
                self.show_mods()

        tmrEnd.timeout.connect(look)
        tmrEnd.start()

    def _find(self) -> None:
        """Opens the search."""
        if (objStore := self.objServer.mods.store) is not None:
            FindGameMods(self.frmWindow, self, objStore).exec()


class FindGameMods(Ask):
    """Looks for mods that run on this server."""

    def __init__(self, frmWindow: Window, pnlMods: GameMods, objStore: Store) -> None:
        """Shows the most used ones first."""
        super().__init__(frmWindow, "Find mods", "", "Done")
        self.frmWindow, self.pnlMods, self._intPage, self._intAsked = frmWindow, pnlMods, 0, 0
        self.btnBack.hide()
        self.setMinimumSize(760, 620)
        self.objStore = objStore
        self.txtSearch = Search(f"Search {objStore.strName}")
        self.layFields.addWidget(self.txtSearch)
        self.layFields.addSpacing(6)
        self.pnlFound = Group("")
        wgtInside = Page("")
        wgtInside.add(self.pnlFound)
        wgtInside.finish()
        wgtRoll = QScrollArea()
        wgtRoll.setWidgetResizable(True)
        wgtRoll.setFrameShape(QScrollArea.Shape.NoFrame)
        wgtRoll.setWidget(wgtInside)
        self.layFields.addWidget(wgtRoll, 1)
        self.layBody.setStretch(self.layBody.indexOf(self.lblProblem) - 1, 1)
        self._tmrType = QTimer(self, interval=400, singleShot=True)
        self._tmrType.timeout.connect(lambda: self.look(0))
        self.txtSearch.textChanged.connect(lambda _strWords: self._tmrType.start())
        self.look(0)
        self.txtSearch.setFocus()

    def look(self, intPage: int) -> None:
        """Asks the website. An answer to an older question is not shown."""
        self._intPage, self._intAsked = intPage, self._intAsked + 1
        intAsked, strWords = self._intAsked, self.txtSearch.text()
        if not intPage:
            self.pnlFound.empty()
            self.pnlFound.add(label("Searching", "soft"))

        def ask() -> tuple[int, list[Found], str]:
            """The question, in a thread of its own."""
            try:
                return *self.pnlMods.objServer.mods.find(strWords, intPage), ""
            except DownloadError as excError:
                return 0, [], str(excError)

        self.frmWindow.objBridge.run(ask, lambda tupSaid: self._draw(*tupSaid) if intAsked == self._intAsked else None)

    def _draw(self, intAll: int, lstFound: list[Found], strWhy: str) -> None:
        """Draws the results, or why there are none."""
        self.pnlFound.empty()
        for objFound in lstFound:
            btnGet = button("Add", lambda objFound=objFound: self._get(objFound))
            btnPage = button("Page", lambda objFound=objFound: go(objFound.strPage))
            for btnOne in (btnPage, btnGet):
                btnOne.setAccessibleDescription(objFound.strName)
            strAbout = (
                f"{objFound.strSummary}\n{objFound.strAuthor} · {shown(text.count(objFound.intDownloads, 'download'))}"
            )
            self.pnlFound.add(Line(Name(objFound.strName), Name(strAbout), _together(btnPage, btnGet)))
        if not lstFound:
            self.pnlFound.add(label(strWhy or "No mods match this.", "soft"))
        btnBefore = button("Previous", lambda: self.look(self._intPage - 1))
        btnNext = button("Next", lambda: self.look(self._intPage + 1))
        btnBefore.setEnabled(self._intPage > 0)
        btnNext.setEnabled((self._intPage + 1) * self.objStore.intPage < intAll)
        if intAll > self.objStore.intPage:
            for btnOne in (btnBefore, btnNext):
                btnOne.setAutoDefault(False)
            self.pnlFound.add_row(btnBefore, btnNext, 1)

    def _get(self, objFound: Found) -> None:
        """Gets it beside everything else."""
        self.pnlMods.get(objFound)
