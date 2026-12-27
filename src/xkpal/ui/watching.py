"""The tab about attacks: what stands open, which program files changed, and what the watch looks at."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QHBoxLayout, QWidget

from ..core import text
from ..core.events import Event, Kind
from ..core.language import shown
from ..core.scanners import virustotal
from ..core.watching import openings
from ..core.watching.programs import CHANGED, GONE, NEW, Change, Programs
from .forms import FeatureForm, Lines
from .noticed import Noticed
from .widgets import Empty, Group, Line, Pane, button, row

if TYPE_CHECKING:
    from .window import Window

FEATURE = "protection_watch"
_WHAT = {CHANGED: "Changed", NEW: "New", GONE: "Gone"}


class Watching(Pane):
    """What looks like an attack or a break-in. The app only tells, and what happens is up to the user."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the tab."""
        super().__init__()
        self.layColumn.setSpacing(26)
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        self.pnlDoubts = Group(
            "Was this you?",
            "Neither Steam nor this app did it. If you or a mod did, say that it is fine.",
            button("All of it is fine", self._all_fine),
        )
        self.layColumn.addWidget(self.pnlDoubts)
        self.pnlOpen = Group("Open doors", "Settings that make it easier for a stranger to get in.")
        self.layColumn.addWidget(self.pnlOpen)
        self.pnlForm = FeatureForm(self.objBridge, FEATURE)
        self._choices()
        self.layColumn.addWidget(self.pnlForm)
        self.pnlForm.setVisible(not self.objEngine.distant)
        self.pnlNoticed = Noticed(frmWindow, FEATURE, self._belongs, "Nothing looked like an attack.")
        self.layColumn.addWidget(self.pnlNoticed)
        self._varOpen: object = None
        self._varDoubts: object = None

    @staticmethod
    def _belongs(objEvent: Event) -> bool:
        """Says if an event is about an attack."""
        return objEvent.strKind == Kind.WATCH

    @property
    def objWatch(self) -> Any:
        """The running feature, or None while it is off."""
        return self.objEngine.objFeatures.get(FEATURE)

    @property
    def objPrograms(self) -> Programs:
        """The list of program files, also while the watch is off."""
        return self.objWatch.objPrograms if self.objWatch is not None else Programs(self.objEngine.objPaths.watched)

    def _choices(self) -> None:
        """What the watch looks at."""
        objChoice, pnlInside = self.objEngine.settings.objWatch, self.pnlForm.pnlInside
        pnlInside.switch(
            "Guessed passwords",
            "Somebody who tries many admin passwords at the REST or RCON port.",
            objChoice,
            "blnGuesses",
        )
        pnlInside.number("Tell me after", "Wrong passwords within 5 minutes.", objChoice, "intWrong", "wrong passwords")
        pnlInside.switch(
            "Strangers at the control ports",
            "Connections from the internet to REST or RCON. Players never use these.",
            objChoice,
            "blnStrangers",
        )
        pnlInside.switch(
            "Floods",
            "Far more traffic than your players send, or one address with very many connections.",
            objChoice,
            "blnFloods",
        )
        pnlInside.switch(
            "Changed program files",
            "Compares the server's programs after each start with how they were before.",
            objChoice,
            "blnPrograms",
        )
        pnlInside.switch(
            "Programs the server starts", "The game itself never starts any. Mods and intruders do.", objChoice, "blnStarted"
        )
        pnlInside.switch("Mods that appear", "Mods in the server's folder that this app did not add.", objChoice, "blnMods")
        wgtKnown = Lines(objChoice.lstKnown, "203.0.113.7 or 203.0.113.0/24", self._know, "Add an address")
        pnlInside.add(
            Line(
                "Known addresses",
                "Your own website, panel or home. They are never called strangers.",
                wgtKnown,
                blnStacked=True,
            )
        )

    def _know(self, lstAddresses: list[str]) -> None:
        """Keeps the list of known addresses."""
        self.objEngine.settings.objWatch.lstKnown = lstAddresses
        self.objBridge.save_soon()

    # Keeping up to date

    def show_news(self) -> None:
        """Shows what changed since the last time."""
        self._show_open(openings.find(self.objEngine))
        self._show_doubts()
        self.pnlNoticed.show_news()

    def _show_open(self, lstFound: list[openings.Opening]) -> None:
        """The settings that let strangers in, each with a button to where it is changed."""
        if lstFound == self._varOpen:
            return
        self._varOpen = lstFound
        self.pnlOpen.empty()
        if not lstFound:
            self.pnlOpen.add(Empty("shield-check", "Nothing stands open."))
        for objOpening in lstFound:
            btnThere = button(objOpening.strButton, lambda objOpening=objOpening: self.frmWindow.open(objOpening.strPage))
            self.pnlOpen.add(Line(objOpening.strTitle, objOpening.strWords, btnThere))

    def _show_doubts(self) -> None:
        """The program files that are not what they were, and the programs that the server started."""
        objWatch, objKnown = self.objWatch, self.objPrograms.known()
        objLayout = self.objEngine.objLayout
        blnThis = objLayout is not None and not self.objEngine.distant and objKnown.strServer == str(objLayout.pthRoot)
        lstChanges = objKnown.lstChanges if blnThis else []
        lstStarted = list(objWatch.lstStarted) if objWatch is not None else []
        varNow = ([(objChange.strFile, objChange.strPrint) for objChange in lstChanges], lstStarted)
        self.pnlDoubts.setVisible(bool(lstChanges or lstStarted))
        if varNow == self._varDoubts:
            return
        self._varDoubts = varNow
        self.pnlDoubts.empty()
        for strName in lstStarted:
            wgtButtons = self._buttons(strName, lambda strName=strName: objWatch.allow_start(strName), [])
            self.pnlDoubts.add(
                Line(strName, "The server started this program. The game itself never starts any.", wgtButtons)
            )
        for objChange in reversed(lstChanges):
            strName = objChange.strFile.rpartition("/")[2]
            wgtButtons = self._buttons(
                strName,
                lambda objChange=objChange: self.objPrograms.settle(objChange.strFile),
                self._look_up(objChange),
            )
            strWords = (
                f"{_WHAT.get(objChange.strWhat, '')} {text.when(objChange.dblAt, blnInside=True)}. {objChange.strFile}"
            )
            self.pnlDoubts.add(Line(strName, strWords, wgtButtons))

    def _buttons(self, strName: str, fncFine: Callable[[], None], lstMore: list[QWidget]) -> QWidget:
        """What can be done about one line."""
        btnFine = button("It is fine", lambda: self.objBridge.run(fncFine, lambda _: self.show_news()))
        btnFine.setAccessibleDescription(shown(strName))
        wgtButtons = QWidget()
        layButtons: QHBoxLayout = row(*lstMore, btnFine, intSpacing=10)
        layButtons.setContentsMargins(0, 0, 0, 0)
        wgtButtons.setLayout(layButtons)
        return wgtButtons

    @staticmethod
    def _look_up(objChange: Change) -> list[QWidget]:
        """A way to ask VirusTotal about a file. One that is gone has nothing to ask about."""
        if not objChange.strPrint:
            return []
        btnOnline = button("More about it", lambda: QDesktopServices.openUrl(QUrl(virustotal.PAGE + objChange.strPrint)))
        btnOnline.setToolTip(shown("Opens its page at VirusTotal."))
        return [btnOnline]

    def _all_fine(self) -> None:
        """Takes everything from the list."""
        objWatch, objPrograms = self.objWatch, self.objPrograms

        def work() -> None:
            """Remembers that all of it is fine."""
            objPrograms.settle()
            for strName in list(objWatch.lstStarted) if objWatch is not None else []:
                objWatch.allow_start(strName)

        self.objBridge.run(work, lambda _: self.show_news())
