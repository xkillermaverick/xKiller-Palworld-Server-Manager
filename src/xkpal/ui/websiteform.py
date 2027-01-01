"""The dialog for one of the user's websites: its folder, its PHP, its database and its address."""

from __future__ import annotations

import copy
import re
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QTimeZone
from PySide6.QtWidgets import QDialog, QLineEdit

from ..core.business.customers import is_email
from ..core.hosting import backends
from ..core.language import shown
from ..core.settings import WebsiteSettings
from ..core.websites import care, kinds, wordpress
from ..core.websites.database import clean_name
from .forms import Form
from .widgets import Ask, Pane, Panes, Tabs

if TYPE_CHECKING:
    from ..core.parts.websites import Websites
    from .window import Window

TABS = ("Website", "Details", "WordPress")
_COPIES = (("0", "Never"), ("1", "Every day"), ("7", "Every week"))
_KEEP = (("all", "Everything"), ("small", "All but new main versions"), ("", "Nothing"))
# WordPress asks for no length, but everybody on the internet can try.
_SHORTEST = 12


def php_choices() -> tuple[tuple[str, str], ...]:
    """Every PHP that can be used here, the newest first."""
    lstAll = [("", "None")]
    for objProgram in sorted(backends.ALL_PHPS, key=lambda objOne: objOne is not backends.SYSTEM_PHP):
        strWords = f"{objProgram.strName} (too old)" if backends.ended(objProgram) else objProgram.strName
        lstAll.append((objProgram.strId, strWords))
    return tuple(lstAll)


class WebsiteForm(Ask):
    """Asks for everything a website needs. Nothing is kept before the button is pressed."""

    def __init__(self, frmWindow: Window, objWork: Websites, objSite: WebsiteSettings, *, blnNew: bool) -> None:
        """Shows a website, or the start of a new one."""
        super().__init__(frmWindow, "Add website" if blnNew else "Edit website", "", "Add" if blnNew else "Save")
        self.setMinimumWidth(580)
        self.frmWindow, self.objWork, self.blnNew = frmWindow, objWork, blnNew
        self.objBefore, self.objDraft = objSite, copy.deepcopy(objSite)
        # Says if the chosen folder has nothing in it, and if there is a WordPress.
        self._blnEmpty = False
        self._blnPress = not blnNew and kinds.look(Path(objSite.strFolder)).strName == kinds.WORDPRESS.strName
        # Who a new WordPress belongs to.
        self.strUser = self.strEmail = self.strPassword = ""
        self.wgtTabs = Tabs(TABS)
        self.layFields.addWidget(self.wgtTabs)
        self.layFields.addSpacing(6)
        self.layFields.addWidget(Panes(self.wgtTabs, (self._usual, self._details, self._press_details)))
        self.wgtTabs.sigChosen.connect(lambda _intIndex: self.fit())
        self._show()

    def _usual(self, wgtPane: Pane) -> None:
        """What everybody has to choose."""
        frmRows = Form(self.frmWindow.objBridge, fncDraft=self._show)
        self.txtFolder = frmRows.folder(
            "Folder", "Visitors can open what is in it.", self.objDraft.strFolder, self._folder, "Choose"
        )
        self.wgtFolderLine = self.txtFolder.parentWidget().parentWidget()
        self.chkPress = frmRows.switch(
            "Set up WordPress", "The app downloads it and connects its database.", self, "blnWordPress", self._press
        )
        self.wgtPressLine = self.chkPress.parentWidget()
        lstOwner = [
            frmRows.text("User name", "You sign in to WordPress with it.", self, "strUser", intLimit=60),
            frmRows.text("Email", "For a new password.", self, "strEmail", "you@example.com", intLimit=100),
            frmRows.text("Password", f"At least {_SHORTEST} characters.", self, "strPassword", intLimit=100),
        ]
        lstOwner[2].setEchoMode(QLineEdit.EchoMode.Password)
        for txtOne, strField in zip(lstOwner, ("strUser", "strEmail", "strPassword"), strict=True):
            txtOne.textChanged.connect(lambda strText, strField=strField: self._typed(strField, strText, self))
        self.txtUser, self.txtEmail, self.txtPassword = lstOwner
        self.lstOwnerLines = [txtOne.parentWidget() for txtOne in lstOwner]
        self.txtName = frmRows.text("Name", "", self.objDraft, "strName", "My website", intLimit=60)
        self.txtName.textChanged.connect(lambda strText: self._typed("strName", strText))
        self.cboPhp = frmRows.choice("PHP", "", self.objDraft, "strPhp", php_choices())
        self.wgtPhpLine = self.cboPhp.parentWidget()
        self.chkData = frmRows.switch("Database", "", self, "blnDatabase", lambda _blnOn: self._show())
        self.wgtDataLine = self.chkData.parentWidget()
        self.txtAddress = frmRows.text("Address", "", self.objDraft, "strAddress", "www.example.com", intLimit=253)
        self.txtAddress.textChanged.connect(lambda strText: self._typed("strAddress", strText))
        self.wgtAddressLine = self.txtAddress.parentWidget()
        frmRows.switch("Open in this network", "Phones and other computers at home can open it.", self.objDraft, "blnHome")
        wgtPane.layColumn.addWidget(frmRows)

    def _details(self, wgtPane: Pane) -> None:
        """What only some have to change."""
        frmRows = Form(self.frmWindow.objBridge, fncDraft=self._show)
        frmRows.number("Port", "", self.objDraft, "intPort")
        self.chkFirst = frmRows.switch(
            "Short addresses",
            "The first page answers for every address, as WordPress wants it.",
            self.objDraft,
            "blnFirstPage",
        )
        frmRows.number("Largest upload", "", self.objDraft, "intUploadMb", "MB")
        frmRows.choice("Automatic backups", "", self, "strCopies", _COPIES)
        lstPhp = [
            frmRows.number("Memory for a page", "", self.objDraft, "intMemoryMb", "MB"),
            frmRows.number("Time for a page", "", self.objDraft, "intSeconds", "seconds"),
            frmRows.number("Pages at once", "", self.objDraft, "intWorkers"),
            frmRows.switch("Start programs", "PHP can start programs on this computer.", self.objDraft, "blnStartsPrograms"),
            frmRows.switch(
                "PHP in upload folders",
                "Attackers put their own there. Few websites need it.",
                self.objDraft,
                "blnPhpInUploads",
            ),
        ]
        self.lstPhpLines = [wgtOne.parentWidget() for wgtOne in lstPhp]
        wgtPane.layColumn.addWidget(frmRows)

    def _press_details(self, wgtPane: Pane) -> None:
        """What is only for WordPress."""
        frmRows = Form(self.frmWindow.objBridge, fncDraft=self._show)
        frmRows.choice(
            "Keep WordPress up to date",
            "Its plug-ins and themes too. A backup is made first.",
            self.objDraft,
            "strKeepNew",
            _KEEP,
        )
        self.chkCode = frmRows.switch(
            "Edit code in WordPress",
            "Whoever gets into an account could put their own there.",
            self.objDraft,
            "blnEditsCode",
        )
        self.chkApps = frmRows.switch(
            "Old apps (XML-RPC)", "Few need it, and attackers try passwords there.", self.objDraft, "blnOldApps"
        )
        wgtPane.layColumn.addWidget(frmRows)

    # The database is a switch here, and a name in the settings.

    @property
    def blnDatabase(self) -> bool:
        """Says if it has a database."""
        return bool(self.objDraft.strDatabase)

    @blnDatabase.setter
    def blnDatabase(self, blnOn: bool) -> None:
        """Gives it one, or takes it away. A name it had before comes back."""
        lstTaken = [objOne.strDatabase for objOne in self.objWork.options.lstSites if objOne.strId != self.objDraft.strId]
        strName = self.objBefore.strDatabase or kinds.database_name(
            self.objDraft.strName, [*lstTaken, "mysql", "sys", "test"]
        )
        self.objDraft.strDatabase = clean_name(strName) if blnOn else ""

    @property
    def blnWordPress(self) -> bool:
        """Says if a new WordPress goes into the folder."""
        return self.objDraft.blnSetup

    @blnWordPress.setter
    def blnWordPress(self, blnOn: bool) -> None:
        """Keeps the wish."""
        self.objDraft.blnSetup = blnOn

    def _press(self, blnOn: bool) -> None:
        """Chooses everything WordPress needs, or takes it back."""
        objKind = kinds.WORDPRESS if blnOn else kinds.look(Path(self.objDraft.strFolder))
        self._choose_for(objKind)
        # A new one starts with both doors closed. One that was there before may need them.
        self.chkCode.setChecked(not blnOn)
        self.chkApps.setChecked(not blnOn)
        self._show()

    def _choose_for(self, objKind: kinds.Kind) -> None:
        """Chooses what a website of this kind needs."""
        self.cboPhp.setCurrentIndex(max(0, self.cboPhp.findData(kinds.best_php(self.objWork.objKit, objKind))))
        self.objDraft.strPhp = str(self.cboPhp.currentData())
        self.chkData.setChecked(objKind.blnDatabase)
        self.chkFirst.setChecked(objKind.blnFirstPage)

    @property
    def strCopies(self) -> str:
        """How often backups are made, as the list has it."""
        return str(self.objDraft.intCopyDays)

    @strCopies.setter
    def strCopies(self, strDays: str) -> None:
        """Keeps what was chosen."""
        self.objDraft.intCopyDays = int(strDays)

    def _folder(self, strFolder: str) -> None:
        """Takes a folder, and chooses what a website of its kind needs."""
        objKind = kinds.look(Path(strFolder))
        self.objDraft.strFolder = str(objKind.pthFolder)
        self.txtFolder.setText(self.objDraft.strFolder)
        self._blnPress = objKind.strName == kinds.WORDPRESS.strName
        if not self.objDraft.strName:
            self.txtName.setText(Path(strFolder).name[:60])
            self.objDraft.strName = self.txtName.text()
        if self.blnNew:
            self._blnEmpty = wordpress.fits(Path(strFolder))
            self.chkPress.setChecked(False)
            self._choose_for(objKind)
        self.wgtFolderLine.lblHelp.setText(shown("It is empty." if self._blnEmpty else objKind.strWords))
        self._show()

    def _typed(self, strField: str, strText: str, objTarget: object | None = None) -> None:
        """Every letter counts at once, so that the button right after it already knows."""
        setattr(objTarget or self.objDraft, strField, strText.strip())
        self.lblProblem.hide()

    def _show(self) -> None:
        """Shows only what belongs to the choices, and what each one means."""
        if not hasattr(self, "chkApps"):
            return
        objProgram = backends.php(self.objDraft.strPhp)
        for wgtLine in self.lstPhpLines:
            wgtLine.setVisible(objProgram is not None)
        # A new WordPress has both, so there is nothing to choose.
        self.wgtPhpLine.setVisible(not self.blnWordPress)
        self.wgtDataLine.setVisible(objProgram is not None and not self.blnWordPress)
        self.wgtPressLine.setVisible(self.blnNew and self._blnEmpty)
        for wgtLine in self.lstOwnerLines:
            wgtLine.setVisible(self.blnNew and self.blnWordPress)
        self.wgtTabs.reveal(2, self._blnPress or self.blnWordPress)
        self._explain(self.wgtPhpLine, self._about_php(objProgram))
        strData = "" if not self.objDraft.strDatabase else "Its name and password are under More, Database."
        self._explain(self.wgtDataLine, strData)
        blnWay = bool(self.objWork.options.strWay)
        self._explain(self.wgtAddressLine, "" if blnWay else "Choose under Addresses how it leads here.")
        self.lblProblem.hide()
        self.fit()

    @staticmethod
    def _explain(wgtLine, strText: str) -> None:
        """Changes the words under a name."""
        wgtLine.lblHelp.setText(shown(strText))
        wgtLine.lblHelp.setVisible(bool(strText))

    @staticmethod
    def _about_php(objProgram: backends.Program | None) -> str:
        """What somebody should know about this PHP."""
        if objProgram is None:
            return ""
        if backends.ended(objProgram):
            return "Nobody closes its security holes any more."
        if objProgram is not backends.SYSTEM_PHP and backends.SYSTEM_PHP in backends.ALL_PHPS:
            return "WordPress needs the PHP of your system."
        return ""

    @property
    def objOwner(self) -> care.Owner | None:
        """Who a new WordPress belongs to, or nothing when there is none to set up."""
        if not (self.blnNew and self.blnWordPress):
            return None
        strZone = QTimeZone.systemTimeZoneId().data().decode("ascii", "replace")
        return care.Owner(self.objDraft.strName, self.strUser, self.strEmail, self.strPassword, strZone)

    def _owner_wrong(self) -> str:
        """What is missing about the owner of a new WordPress, or nothing."""
        if self.objOwner is None:
            return ""
        # What WordPress takes for a name.
        if not re.fullmatch(r"[A-Za-z0-9 _.@-]{3,60}", self.strUser):
            return "The user name needs at least 3 letters or numbers, without accents."
        if not is_email(self.strEmail):
            return "Type in an email address."
        if len(self.strPassword) < _SHORTEST:
            return f"The password needs at least {_SHORTEST} characters."
        return ""

    def accept(self) -> None:
        """Closes only when everything fits, and asks once more about a PHP that is dangerous."""
        if not self.objDraft.strPhp:
            self.objDraft.strDatabase = ""
        if strWrong := self.objWork.why_not(self.objDraft) or self._owner_wrong():
            self.lblProblem.setText(shown(strWrong))
            self.lblProblem.show()
            self.fit()
            return
        objProgram = backends.php(self.objDraft.strPhp)
        if objProgram is not None and backends.ended(objProgram) and self.objDraft.strPhp != self.objBefore.strPhp:
            strText = (
                f"Nobody closes the security holes of {objProgram.strName} any more. Attackers look for websites with it, "
                "and what they run there can reach your files. Use it only until the website works with a newer one."
            )
            if not Ask.sure(self, "Use an old PHP?", strText, "Use it anyway", blnDanger=True):
                return
        super().accept()


def ask(frmWindow: Window, objWork: Websites, objSite: WebsiteSettings, *, blnNew: bool) -> WebsiteSettings | None:
    """Asks, and gives the changed website, or nothing when the user backed out."""
    frmAsk = WebsiteForm(frmWindow, objWork, objSite, blnNew=blnNew)
    if frmAsk.exec() != QDialog.DialogCode.Accepted:
        return None
    if (objOwner := frmAsk.objOwner) is not None:
        objWork.dicOwners[objSite.strId] = objOwner
    return frmAsk.objDraft
