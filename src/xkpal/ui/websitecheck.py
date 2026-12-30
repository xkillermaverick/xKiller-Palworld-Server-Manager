"""Three questions about a website: is it safe, does it have the usual files, and how does it get to its database."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QBuffer, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QImage
from PySide6.QtWidgets import QFileDialog, QFrame, QHBoxLayout, QLineEdit, QScrollArea, QVBoxLayout, QWidget
from shiboken6 import isValid

from ..core.language import Name, shown
from ..core.settings import WebsiteSettings
from ..core.websites import guard, rights, rootfiles
from .forms import Choice
from .links import show_place
from .widgets import Ask, Group, Icon, Line, button, label

if TYPE_CHECKING:
    from ..core.parts.websites import Websites
    from .window import Window

_WRONG = {
    "everybody": "Every user of this computer can change it.",
    "read": "It has passwords in it, and others on this computer can read it.",
    "leads": "It leads to a place outside of the folder.",
    "cannot": "The website cannot read it.",
}
_WHO = (
    (rootfiles.NO_TRAINING, "Search engines, no AI training"),
    (rootfiles.EVERYONE, "Everyone"),
    (rootfiles.NOBODY, "Nobody"),
)
_ASKS = {
    "about": ("What is the website about?", "One sentence.", "A clan for people who play Palworld together."),
    "people": ("Who made the website?", "Everyone can read it.", "Anna, Bo"),
    "ads": (
        "Who sells the ads?",
        "Your ad service gives you this line.",
        "google.com, pub-1234567890, DIRECT, f08c47fec0942fa0",
    ),
    "contact": ("Who gets reports?", "Everyone can read it, so do not take a private address.", "security@example.com"),
}
_TALLEST = 540


class Sheet(Ask):
    """A window with only a way out, for lists that somebody looks at."""

    def __init__(self, frmWindow: Window, strTitle: str) -> None:
        """Starts empty."""
        super().__init__(frmWindow, strTitle, "", "Done")
        self.setMinimumWidth(640)
        self.btnBack.hide()
        self.frmWindow = frmWindow
        self.wgtInside = QWidget()
        self.layInside = QVBoxLayout(self.wgtInside)
        self.layInside.setContentsMargins(0, 0, 0, 0)
        self.layInside.setSpacing(12)
        self.wgtList = QScrollArea()
        self.wgtList.setWidgetResizable(True)
        self.wgtList.setFrameShape(QFrame.Shape.NoFrame)
        self.wgtList.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.wgtList.setWidget(self.wgtInside)
        self.layFields.addWidget(self.wgtList)

    def fit_list(self) -> None:
        """As tall as the list, up to a point. Qt only knows the height of new lines a moment later."""
        QTimer.singleShot(0, self._grow)
        self._grow()

    def _grow(self) -> None:
        """Takes the height of what is in the list now."""
        if not isValid(self):
            return
        intWide = self.minimumWidth() - 52
        blnFlows = self.layInside.hasHeightForWidth()
        intHigh = self.layInside.heightForWidth(intWide) if blnFlows else self.layInside.sizeHint().height()
        self.wgtList.setFixedHeight(min(intHigh + 2, _TALLEST))
        self.fit()


class SecurityCheck(Sheet):
    """Looks through a website, shows what is wrong, and repairs the permissions."""

    def __init__(self, frmWindow: Window, objWork: Websites, objSite: WebsiteSettings) -> None:
        """Starts looking at once."""
        super().__init__(frmWindow, "Security")
        self.objSite = objSite
        self.objRepair = rights.Repair(objWork.objHouse.own(objSite.strId))
        self.lstWrong: list[rights.Wrong] = []
        self.pnlFound = Group("Files")
        self.pnlRights = Group("Permissions")
        self.layInside.addWidget(self.pnlFound)
        self.layInside.addWidget(self.pnlRights)
        self._look()

    def _look(self) -> None:
        """Reads the whole folder on another thread."""
        for pnlOne in (self.pnlFound, self.pnlRights):
            pnlOne.empty()
            pnlOne.add(label("Looking", "soft"))
        self.fit_list()
        pthFolder, objSite = Path(self.objSite.strFolder), self.objSite

        def done(tupFound: tuple[list[guard.Finding], list[rights.Wrong]]) -> None:
            """Shows it, unless the window was closed."""
            if isValid(self):
                self._show(*tupFound)

        self.frmWindow.objBridge.run(lambda: (guard.look(objSite), rights.find(pthFolder)), done)

    def _show(self, lstFound: list[guard.Finding], lstWrong: list[rights.Wrong]) -> None:
        """Shows everything that was found."""
        self.lstWrong = lstWrong
        self.pnlFound.empty()
        for objOne in lstFound:
            self.pnlFound.add(self._line(objOne.strTitle, objOne.strText, objOne.strPath, blnBad=objOne.strLevel == "bad"))
        if not lstFound:
            self.pnlFound.add(label("Nothing suspicious was found.", "good"))
        self.pnlRights.empty()
        for objWrong in lstWrong:
            self.pnlRights.add(self._line(Name(objWrong.strPath or "."), _WRONG[objWrong.strWhat], objWrong.strPath))
        if not lstWrong:
            self.pnlRights.add(label("Only you can change the files.", "good"))
        lstButtons = []
        if any(objWrong.strWhat != "leads" for objWrong in lstWrong):
            lstButtons.append(
                button("Repair", lambda: self._change(lambda: self.objRepair.do(Path(self.objSite.strFolder), lstWrong)))
            )
        if self.objRepair.past:
            lstButtons.append(button("Undo last repair", lambda: self._change(self.objRepair.undo)))
        if lstButtons:
            self.pnlRights.add_row(*lstButtons, 1)
        self.fit_list()

    def _line(self, strTitle: str, strText: str, strPath: str, *, blnBad: bool = False) -> Line:
        """One finding, with a way to the file."""
        pthOne = Path(self.objSite.strFolder) / strPath
        btnShow = button("Show", lambda: show_place(pthOne if pthOne.is_dir() else pthOne.parent)) if strPath else None
        wgtLine = Line(strTitle, strText, btnShow, wgtLead=Icon("circle-alert", "bad" if blnBad else "warn", 18))
        if strPath and strPath != strTitle:
            wgtLine.lblHelp.setText(f"{strPath}\n{shown(strText)}")
        return wgtLine

    def _change(self, fncWork: Callable[[], int]) -> None:
        """Repairs or goes back, and looks again."""

        def ended() -> None:
            """Shows how it is now."""
            if isValid(self):
                self._look()

        self.pnlRights.setEnabled(False)
        self.frmWindow.objBridge.run(fncWork, fncEnded=lambda: (ended(), isValid(self) and self.pnlRights.setEnabled(True)))


class StandardFiles(Sheet):
    """The files every website is asked for, each with a button to make or open it."""

    def __init__(self, frmWindow: Window, objSite: WebsiteSettings) -> None:
        """Shows which ones are there."""
        super().__init__(frmWindow, "Standard files")
        self.objSite = objSite
        self.pnlFiles = Group("")
        self.layInside.addWidget(self.pnlFiles)
        self.layInside.addWidget(
            label("robots.txt is a request. Most services follow it, and nothing makes the others do so.", "soft")
        )
        self._show()

    def _show(self) -> None:
        """Draws the list again."""
        self.pnlFiles.empty()
        for objFile in rootfiles.ALL:
            pthFile = rootfiles.file(self.objSite, objFile)
            blnThere = pthFile.is_file()
            strText = objFile.strText
            if objFile.strFile == rootfiles.SECURITY and rootfiles.runs_out(self.objSite):
                strText = "It has expired or soon will. Make it again."
            wgtButtons = QWidget()
            layButtons = across(wgtButtons)
            if blnThere:
                # A page would open in the browser, where nobody can change it. Its folder is of more use.
                blnText = pthFile.suffix == ".txt"
                pthOpen = pthFile if blnText else pthFile.parent
                layButtons.addWidget(button("Edit" if blnText else "Show", lambda pthOpen=pthOpen: show_place(pthOpen)))
            btnMake = button("Make again" if blnThere else "Make", lambda objFile=objFile: self._make(objFile))
            btnMake.setAccessibleDescription(objFile.strFile)
            layButtons.addWidget(btnMake)
            wgtLine = Line(
                Name(objFile.strFile),
                strText,
                wgtButtons,
                wgtLead=Icon("circle-check" if blnThere else "circle", "good" if blnThere else "soft", 18),
            )
            self.pnlFiles.add(wgtLine)
        self.fit_list()

    def _make(self, objFile: rootfiles.RootFile) -> None:
        """Asks what has to be known, and writes the file."""
        strSaid: str | None = ""
        if objFile.strAsks == "robots":
            strSaid = self._ask_who()
        elif objFile.strAsks == "address" and not self.objSite.strAddress:
            Ask.sure(
                self,
                "It needs an address",
                "Give the website its address first, under Edit.",
                "OK",
            )
            return
        elif objFile.strAsks == "picture":
            self._pick_picture()
            return
        elif objFile.strAsks in _ASKS:
            strTitle, strText, strHint = _ASKS[objFile.strAsks]
            strSaid = Ask.words(self, strTitle, strText, "Make", "", strHint)
            while strSaid is not None and (strWrong := rootfiles.wrong(objFile, strSaid.strip())):
                strSaid = Ask.words(self, strTitle, strWrong, "Make", strSaid, strHint)
        if strSaid is None:
            return
        self._attempt(lambda: rootfiles.make(self.objSite, objFile, strSaid))
        if objFile.strAsks == "line" and Ask.sure(
            self, "One line for your pages", "Phones find it through a line in the head of each page.", "Copy the line"
        ):
            QGuiApplication.clipboard().setText(f'<link rel="manifest" href="/{objFile.strFile}">')

    def _attempt(self, fncWork: Callable[[], object]) -> None:
        """Writes something, says when that does not work, and shows what is there now."""
        self.lblProblem.hide()
        try:
            fncWork()
        except OSError as excError:
            self.lblProblem.setText(shown(f"It could not be written. {excError.strerror or ''}".strip()))
            self.lblProblem.show()
        self._show()

    def _pick_picture(self) -> None:
        """Makes the small pictures from one the user chooses."""
        strFile, _strKind = QFileDialog.getOpenFileName(
            self, shown("Choose a picture"), "", "PNG, JPEG, WebP (*.png *.jpg *.jpeg *.webp)"
        )
        if not strFile:
            return
        dicPngs = pictures_from(strFile)
        if not dicPngs:
            self.lblProblem.setText(shown("This picture cannot be read."))
            self.lblProblem.show()
            return
        self._attempt(lambda: rootfiles.put_pictures(self.objSite, dicPngs))

    def _ask_who(self) -> str | None:
        """Asks who may read the website."""
        frmAsk = Ask(self, "Who may read the website?", "", "Make")
        cboWho = Choice()
        for strWho, strWords in _WHO:
            cboWho.addItem(shown(strWords), strWho)
        frmAsk.layFields.addWidget(cboWho)
        return str(cboWho.currentData()) if frmAsk.exec() else None


def pictures_from(strFile: str) -> dict[int, bytes]:
    """The middle of a picture in every size a website needs, or nothing when it cannot be read."""
    objWhole = QImage(strFile)
    if objWhole.isNull():
        return {}
    intSide = min(objWhole.width(), objWhole.height())
    objSquare = objWhole.copy((objWhole.width() - intSide) // 2, (objWhole.height() - intSide) // 2, intSide, intSide)
    dicPngs = {}
    for intSize in rootfiles.PICTURES:
        objBuffer = QBuffer()
        objBuffer.open(QBuffer.OpenModeFlag.WriteOnly)
        objSquare.scaled(intSize, intSize, mode=Qt.TransformationMode.SmoothTransformation).save(objBuffer, "PNG")
        dicPngs[intSize] = bytes(objBuffer.data().data())
    return dicPngs


def across(wgtBox: QWidget) -> QHBoxLayout:
    """A row without edges."""
    layMain = QHBoxLayout(wgtBox)
    layMain.setContentsMargins(0, 0, 0, 0)
    layMain.setSpacing(8)
    return layMain


class DatabaseAccess(Sheet):
    """What a website has to be told to get to its database."""

    def __init__(self, frmWindow: Window, objWork: Websites, objSite: WebsiteSettings) -> None:
        """Shows the four or five things its installer asks for."""
        super().__init__(frmWindow, "Database")
        pnlAll = Group("")
        self.layInside.addWidget(pnlAll)
        intPort = objWork.options.intDatabasePort
        for strTitle, strValue in (
            ("Database", objSite.strDatabase),
            ("User", objSite.strDatabase),
            ("Password", objWork.password(objSite)),
            ("Server", f"127.0.0.1:{intPort}"),
        ):
            pnlAll.add(self._line(strTitle, strValue))
        self.layInside.addWidget(label("Only programs on this computer can reach it. Each website has its own.", "soft"))
        self.fit_list()

    def _line(self, strTitle: str, strValue: str) -> Line:
        """One of them, with a button that copies it."""
        wgtBox = QWidget()
        layMain = across(wgtBox)
        txtValue = QLineEdit(strValue)
        txtValue.setReadOnly(True)
        txtValue.setMinimumWidth(230)
        txtValue.setAccessibleName(shown(strTitle))
        blnHidden = strTitle == "Password"
        if blnHidden:
            txtValue.setEchoMode(QLineEdit.EchoMode.Password)
            btnShow = button("Show")
            btnShow.setCheckable(True)
            btnShow.toggled.connect(
                lambda blnOn: txtValue.setEchoMode(QLineEdit.EchoMode.Normal if blnOn else QLineEdit.EchoMode.Password)
            )
            layMain.addWidget(btnShow)
        layMain.insertWidget(0, txtValue)
        layMain.addWidget(button("Copy", lambda: QGuiApplication.clipboard().setText(strValue)))
        return Line(strTitle, "", wgtBox)


def check(frmWindow: Window, objWork: Websites, objSite: WebsiteSettings) -> None:
    """Looks through a website for holes."""
    SecurityCheck(frmWindow, objWork, objSite).exec()


def show_files(frmWindow: Window, objSite: WebsiteSettings) -> None:
    """Shows the usual files of a website."""
    StandardFiles(frmWindow, objSite).exec()


def show_database(frmWindow: Window, objWork: Websites, objSite: WebsiteSettings) -> None:
    """Shows how the website gets to its database."""
    DatabaseAccess(frmWindow, objWork, objSite).exec()
