"""The tab with older versions of the server: which are kept here, how to go back, and how to get more from Steam."""

from __future__ import annotations

import shutil
from typing import TYPE_CHECKING

from PySide6.QtWidgets import QCheckBox, QDialog, QHBoxLayout, QWidget

from ..core import saves, text, versionlist, versions
from ..core.backup import Backup
from ..core.language import shown
from ..core.steamcmd import SteamError, tidy_account
from .closed import Closed
from .forms import Choice, Form
from .links import go
from .widgets import Ask, Group, Line, Pane, button, label

if TYPE_CHECKING:
    from .window import Window


class OlderVersions(Pane):
    """Everything about using another version than the newest one."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the tab."""
        super().__init__()
        self.layColumn.setSpacing(26)
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        self._lstKept: list[versions.Kept] | None = None
        self._tupShown: tuple[object, ...] | None = None
        self._blnReading = False
        self._blnListed: bool | None = None
        self.wgtClosed = Closed(self.objBridge, "tool.versions")
        self.layColumn.addWidget(self.wgtClosed)
        self._this_server()
        self._kept_ones()
        self._from_steam()

    def _this_server(self) -> None:
        """What is in use, and if it stays that way."""
        objOptions = self.objEngine.settings.objServerUpdate
        pnlForm = Form(self.objBridge, "This server")
        self.wgtNow = Line("Reading the version")
        pnlForm.add(self.wgtNow)
        self.chkStay = pnlForm.switch(
            "Stay on this version",
            "The server is not updated. Players with a newer version cannot join.",
            objOptions,
            "blnStay",
            lambda _blnOn: self._show_now(),
        )
        pnlForm.number(
            "Older versions to keep",
            "Each takes about 5 GB.",
            objOptions,
            "intKeepVersions",
            "versions",
            strZero="None",
        )
        self.layColumn.addWidget(pnlForm)

    def _kept_ones(self) -> None:
        """The versions on this disk."""
        self.pnlKept = Group("Kept on this computer")
        self.layColumn.addWidget(self.pnlKept)

    def _from_steam(self) -> None:
        """Getting one that is not on this disk."""
        self.pnlSteam = Form(
            self.objBridge,
            "From Steam",
            "Needs a Steam account that owns Palworld. You sign in at Steam itself.",
        )
        self.txtAccount = self.pnlSteam.text("Steam account", "", self.objEngine.settings.objServerUpdate, "strSteamAccount")
        self.pnlSteam.add(Line("Sign in", "Needed once on this computer.", button("Open Steam's sign-in", self._sign_in)))
        self.cboOlder = Choice()
        self.cboOlder.setAccessibleName(shown("Version"))
        self.cboOlder.setMinimumWidth(270)
        self.pnlSteam.add(Line("Version", "", self.cboOlder))
        btnList = button("Show all", self._open_list, "link")
        self.btnFetch = button("Get", self._fetch)
        self.pnlSteam.add_row(btnList, 1, button("Enter a number", self._typed), self.btnFetch)
        self.layColumn.addWidget(self.pnlSteam)

    # What is shown

    def refresh(self) -> None:
        """Brings the tab up to date. The disk is read beside the window, because it can be slow."""
        objLayout = self.objEngine.objLayout
        blnHere = objLayout is not None and objLayout.installed and self.objEngine.can_keep_versions
        self.pnlKept.setVisible(blnHere)
        self.pnlSteam.setVisible(blnHere and self.objEngine.can_fetch_versions)
        self.wgtClosed.refresh()
        self.pnlKept.setEnabled(self.wgtClosed.isHidden())
        self.pnlSteam.setEnabled(self.wgtClosed.isHidden())
        self._show_now()
        if not blnHere or self._blnReading:
            return
        self._blnReading = True

        def work() -> list[versions.Kept]:
            """Reads the kept ones."""
            return versions.kept(objLayout, self.objEngine.objVersions)

        def done(lstKept: list[versions.Kept]) -> None:
            """Shows them."""
            self._lstKept = lstKept
            self._show_kept()

        def ended() -> None:
            """The next look may begin."""
            self._blnReading = False

        self.objBridge.run(work, done, fncEnded=ended)
        if self._blnListed is not objLayout.blnWindows:
            self._blnListed = objLayout.blnWindows
            self.cboOlder.clear()
            for strName, strManifest in versionlist.older(objLayout.blnWindows).items():
                self.cboOlder.addItem(shown(strName[0].upper() + strName[1:]), strManifest)

    def _show_now(self) -> None:
        """Says which version is in use and which one the world was played with."""
        objEngine = self.objEngine
        # Going back to an older version turns it on.
        blnBefore = self.chkStay.blockSignals(True)
        self.chkStay.setChecked(objEngine.settings.objServerUpdate.blnStay)
        self.chkStay.blockSignals(blnBefore)
        if objEngine.objLayout is None or not objEngine.objLayout.installed:
            self.wgtNow.lblName.setText(shown("There is no server on this computer yet"))
            self.wgtNow.lblHelp.hide()
            return
        objVersion = objEngine.objVersions.know(versions.identify(objEngine.objLayout))
        lstWords = [f"Build {objVersion.strBuild}."] if objVersion.strBuild and objVersion.called else []
        strWorld = objEngine.objVersions.played_with(saves.active_world(objEngine.objLayout))
        if strWorld and strWorld != objVersion.called:
            lstWords.append(f"The world was last played with version {strWorld}.")
        if not objEngine.can_keep_versions:
            lstWords.append("Your panel keeps the older versions.")
        self.wgtNow.lblName.setText(
            shown(objVersion.title if objVersion.called else f"{objVersion.title}, never started here")
        )
        self.wgtNow.lblHelp.setText(shown(" ".join(lstWords)))
        self.wgtNow.lblHelp.setVisible(bool(lstWords))

    def _show_kept(self) -> None:
        """Shows a line for each version on the disk."""
        lstKept = self._lstKept or []
        tupNow = tuple((objKept.pthFolder.name, objKept.objVersion.title, objKept.objVersion.dblLast) for objKept in lstKept)
        if tupNow == self._tupShown:
            return
        self._tupShown = tupNow
        self.pnlKept.empty()
        for objKept in lstKept:
            objVersion = objKept.objVersion
            strUsed = f"Used until {text.when(objVersion.dblLast)}" if objVersion.dblLast else "Never used here"
            wgtButtons = QWidget()
            layButtons = QHBoxLayout(wgtButtons)
            layButtons.setContentsMargins(0, 0, 0, 0)
            layButtons.setSpacing(8)
            layButtons.addWidget(button("Remove", lambda objKept=objKept: self._remove(objKept)))
            layButtons.addWidget(button("Use", lambda objKept=objKept: self._use(objKept)))
            self.pnlKept.add(Line(objVersion.title, f"{strUsed}. {text.size(objKept.intSize)}.", wgtButtons))
        if not lstKept:
            self.pnlKept.add(label("None yet. The next update keeps the version you have now.", "soft"))

    # What the buttons do

    def _use(self, objKept: versions.Kept) -> None:
        """Asks what should happen with the world, and changes the version."""
        blnNewer, objWorld = self.objEngine.world_for(objKept)
        strTitle = objKept.objVersion.title
        strText = "The server restarts and the world is backed up first."
        if blnNewer and objWorld is None:
            strText += (
                " The world was already played with a newer version. An older server may not open it or may lose things "
                "from it, and there is no backup from before."
            )
        frmAsk = Ask(self.frmWindow, f"Use {strTitle[0].lower() + strTitle[1:]}?", strText, "Use")
        chkWorld = None
        if blnNewer and objWorld is not None:
            chkWorld = self._world_choice(objWorld)
            frmAsk.layFields.addWidget(chkWorld)
            frmAsk.layFields.addWidget(
                label(
                    "Everything played since then stays in the backup.",
                    "soft",
                )
            )
        if frmAsk.exec() != QDialog.DialogCode.Accepted:
            return
        objChosen = objWorld if chkWorld is not None and chkWorld.isChecked() else None
        self.objBridge.attempt(lambda: self.objEngine.use_version(objKept, objChosen))

    @staticmethod
    def _world_choice(objWorld: Backup) -> QCheckBox:
        """The question if the world of that time comes back too."""
        chkWorld = QCheckBox(shown(f"Also restore the world from {text.when(objWorld.dblMadeAt)}"))
        chkWorld.setChecked(True)
        return chkWorld

    def _remove(self, objKept: versions.Kept) -> None:
        """Deletes a kept version, after asking."""
        strTitle = objKept.objVersion.title
        if Ask.sure(
            self.frmWindow,
            f"Remove {strTitle[0].lower() + strTitle[1:]}?",
            f"This frees {text.size(objKept.intSize)}.",
            "Remove",
            blnDanger=True,
        ):
            self.objBridge.run(lambda: shutil.rmtree(objKept.pthFolder, ignore_errors=True), fncEnded=self.refresh)

    def _account(self) -> bool:
        """Says if there is a usable account name, and tells the user when not."""
        try:
            tidy_account(self.objEngine.settings.objServerUpdate.strSteamAccount)
        except SteamError as excError:
            self.frmWindow.say(str(excError))
            self.txtAccount.setFocus()
            return False
        return True

    def _sign_in(self) -> None:
        """Opens Steam's own program."""
        if self._account():
            self.objBridge.attempt(self.objEngine.sign_in_to_steam)

    def _fetch(self) -> None:
        """Gets the chosen version."""
        if self._account() and self.cboOlder.currentData():
            self.objBridge.attempt(lambda: self.objEngine.fetch_version(str(self.cboOlder.currentData())))

    def _typed(self) -> None:
        """Gets a version by its number on Steam."""
        if not self._account():
            return
        strManifest = Ask.words(
            self.frmWindow,
            "Get by number",
            "Steam calls it the manifest ID.",
            "Get",
            strHint="5639160186534591031",
        )
        if strManifest:
            self.objBridge.attempt(lambda: self.objEngine.fetch_version(strManifest))

    def _open_list(self) -> None:
        """Opens the page that lists every number."""
        objLayout = self.objEngine.objLayout
        if objLayout is not None:
            go(versionlist.LISTS.format(versionlist.depot(objLayout.blnWindows)))
