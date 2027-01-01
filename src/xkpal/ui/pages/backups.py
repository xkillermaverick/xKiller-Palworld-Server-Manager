"""Backups to go back to, and the worlds on this server."""

from __future__ import annotations

import contextlib
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtWidgets import QFileDialog

from ...core import away, backup, disks, gamecopies, saves, text
from ...core.language import shown
from ..forms import Choice, Form
from ..links import show_place
from ..seasons import Seasons
from ..widgets import Ask, Group, Line, Page, Panel, Picked, Table, Tabs, button, label

if TYPE_CHECKING:
    from ...core.backup import Backup
    from ...core.engine import Engine
    from ..window import Window

# Who makes backups, and what that means.
_MAKERS = (
    (gamecopies.BOTH, "This app and Palworld"),
    (gamecopies.APP, "Only this app"),
    (gamecopies.GAME, "Only Palworld"),
    (gamecopies.NOBODY, "Nobody"),
)
_MEANING = {
    gamecopies.BOTH: "Two sets. Palworld keeps about a week beside the world. This app keeps more, wherever you want.",
    gamecopies.APP: "One set, with less work for the disk.",
    gamecopies.GAME: "Palworld keeps about a week, beside the world. This app still backs up before it changes the world.",
    gamecopies.NOBODY: "This app still backs up before it changes the world.",
}

# The copy on the internet: the kinds, and what an address of each looks like.
AWAY = (("", "Not used"), ("webdav", "WebDAV, such as Nextcloud"), ("s3", "S3, such as Backblaze B2"))
AWAY_LIKE = {
    "webdav": "https://cloud.example.com/remote.php/dav/files/mia/palworld",
    "s3": "https://s3.eu-central-1.example.com/my-bucket/palworld",
}


@dataclass(frozen=True, slots=True)
class Seen:
    """What is on the disks: both kinds of backups, the worlds, and if a broken disk would take everything."""

    lstMade: list[Backup]
    lstGame: list[Backup]
    lstWorlds: list[saves.World]
    # False when the world and every backup are on one disk. None when the system does not tell.
    blnApart: bool | None
    # A folder on another disk. It can be the one this app uses already, while only Palworld makes backups.
    pthBetter: Path | None


def _look(objEngine: Engine) -> Seen:
    """Reads the folders. A second copy on another disk is as good as backups that are there."""
    objLayout = objEngine.objLayout
    lstMade = backup.list_backups(objEngine.backup_folder)
    if objLayout is None:
        return Seen(lstMade, [], [], None, None)
    lstPlaces = [objEngine.backup_folder] if gamecopies.makers(objEngine) in {gamecopies.BOTH, gamecopies.APP} else []
    if strSecond := objEngine.settings.objBackup.strCopyTo.strip():
        lstPlaces.append(Path(strSecond))
    lstApart = [disks.apart(objLayout.pthRoot, pthOne) for pthOne in lstPlaces] or [False]
    blnApart = True if True in lstApart else None if None in lstApart else False
    pthBetter = gamecopies.better_place(objEngine) if blnApart is False else None
    return Seen(lstMade, gamecopies.active(objLayout), saves.list_worlds(objLayout), blnApart, pthBetter)


class Backups(Page):
    """The page with the backups and the worlds."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the page."""
        super().__init__("Backups")
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        objEngine = self.objEngine
        self.btnMake = button("Back up now", lambda: self.objBridge.attempt(objEngine.back_up), "primary")
        self.layTop.addWidget(self.btnMake)

        # The two kinds are apart, because Palworld's own are many and gone after a while.
        self.wgtKinds = Tabs(["This app", "Palworld"])
        self.wgtKinds.sigChosen.connect(lambda _intTab: self._list())
        self.lblTotal = label("", "soft", blnWrap=False)
        self.add(self.wgtKinds)
        pnlKept = Panel()
        self.tblList = Table(
            [
                ("Made", lambda objBackup: text.when(objBackup.dblMadeAt), lambda objBackup: objBackup.dblMadeAt),
                ("Why", lambda objBackup: objBackup.label, lambda objBackup: objBackup.label),
                ("Size", lambda objBackup: text.size(objBackup.intSize), lambda objBackup: objBackup.intSize),
            ],
            "No backups yet.",
            strIcon="archive",
            intHeight=360,
            strName="Backups",
        )
        pnlKept.add(self.tblList)
        self.btnBack = button("Restore", self._restore, "primary")
        self.btnKeep = button("Keep", self._keep)
        self.btnKeep.setToolTip(shown("Makes it a backup of this app. Palworld deletes its own after a while."))
        self.btnStart = button("Starting world", self._begin_with)
        self.btnStart.setToolTip(shown("The timetable can put it back at set times, for events and lessons."))
        self.btnDelete = button("Delete", self._delete, "danger")
        pnlKept.add(
            Picked(
                self.tblList,
                "Choose a backup to restore or check it.",
                self.btnBack,
                button("Check", self._check),
                self.btnKeep,
                self.btnStart,
                self.btnDelete,
                lstAlways=[self.lblTotal, button("Open folder", self._open_backups)],
            )
        )
        self.tblList.sigPicked.connect(self._fit)
        self.add(pnlKept)
        self._makers()

        pnlPlaces = Form(self.objBridge, "Location")
        self.txtFolder = pnlPlaces.folder(
            "Folder",
            "Your backups move along.",
            str(objEngine.backup_folder),
            self._move,
        )
        objOptions = objEngine.settings.objBackup
        self.txtSecond = pnlPlaces.folder(
            "Second copy",
            "Best on another disk.",
            objOptions.strCopyTo,
            self._copy_to,
        )
        self.txtSecond.setPlaceholderText(shown("Not used"))
        self.btnForget = button("Stop second copy", lambda: self._copy_to(""))
        pnlPlaces.add_row(self.btnForget, 1)
        self.add(pnlPlaces)
        self._away()

        pnlWorlds = Group("Worlds")
        self.tblWorlds = Table(
            [
                (
                    "World",
                    lambda objWorld: f"{self._called(objWorld)} (in use)" if objWorld.blnActive else self._called(objWorld),
                    lambda objWorld: objWorld.strId,
                ),
                ("Players", lambda objWorld: objWorld.intPlayers, lambda objWorld: objWorld.intPlayers),
                ("Size", lambda objWorld: text.size(objWorld.intSize), lambda objWorld: objWorld.intSize),
                ("Last saved", lambda objWorld: text.when(objWorld.dblSavedAt), lambda objWorld: objWorld.dblSavedAt),
            ],
            "No worlds yet.",
            strIcon="globe",
            intHeight=240,
            strName="Worlds",
        )
        pnlWorlds.add(self.tblWorlds)
        self.btnLoad = button("Use this world", self._load)
        pnlWorlds.add(
            Picked(
                self.tblWorlds,
                "Choose a world to use it or open its folder.",
                self.btnLoad,
                button("Open folder", lambda: self._open(self.tblWorlds.current.pthFolder)),
                lstAlways=[button("Add world", self._add)],
            )
        )
        self.tblWorlds.sigPicked.connect(self._picked)
        self.add(pnlWorlds)
        self.wgtSeasons = Seasons(frmWindow)
        self.add(self.wgtSeasons)

        self.finish()
        self._blnListing = False
        self._varSeen: object = None
        self._objSeen = Seen([], [], [], None, None)
        self._list()

    def _called(self, objWorld: saves.World) -> str:
        """What a world is called: the season it was played in, or the start of its ID."""
        return self.objEngine.objSeasons.name_of(objWorld.strId) or objWorld.strId[:8]

    def _away(self) -> None:
        """The copy on the internet: where, who asks, and how many stay there."""
        objOptions = self.objEngine.settings.objBackup
        pnlAway = Form(self.objBridge, "Copy on the internet")
        pnlAway.choice("Kind", "", objOptions, "strAway", AWAY, lambda _varNew: self._fit_away())
        txtAddress = pnlAway.text("Address", "", objOptions, "strAwayAddress", blnWide=True)
        txtUser = pnlAway.text("Name", "", objOptions, "strAwayUser", blnWide=True)
        txtSecret = pnlAway.secret("Password", "Backups hold the server's passwords too.", away.KEPT_AS)
        numKeep = pnlAway.number("How many there", "", objOptions, "intAwayKeep")
        btnTry = button("Try it", self._try_away)
        pnlAway.add_row(btnTry, button("Get backups from there", self._bring), 1)
        self.txtAway, self.lblAwayUser = txtAddress, txtUser.parentWidget().lblName
        self.lstAway = [txtAddress.parentWidget(), txtUser.parentWidget(), txtSecret.parentWidget().parentWidget()]
        self.lstAway += [numKeep.parentWidget(), btnTry.parentWidget()]
        self.add(pnlAway)
        self._fit_away()

    def _fit_away(self) -> None:
        """Shows only what the chosen kind needs, with its own words."""
        strKind = self.objEngine.settings.objBackup.strAway
        for wgtRow in self.lstAway:
            wgtRow.setVisible(bool(strKind))
        self.lblAwayUser.setText(shown("Access key" if strKind == "s3" else "Name"))
        self.txtAway.setPlaceholderText(AWAY_LIKE.get(strKind, ""))

    def _try_away(self) -> None:
        """Asks that place for its list, which takes the right address, name and password."""

        def ask() -> str:
            """Counts what is there."""
            objPlace = away.place_of(self.objEngine)
            if objPlace is None:
                raise away.AwayError("Write the address first.")
            return f"It works. {text.count(len(objPlace.names()), 'backup')} there."

        self.objBridge.run(ask, lambda strSaid: self.frmWindow.say(strSaid, "good"))

    def _bring(self) -> None:
        """Brings the backups back that are not here."""
        self.objBridge.attempt(self.objEngine.bring_backups)

    def _makers(self) -> None:
        """Who makes backups: this app, Palworld or both, and where they should be."""
        self.pnlMakers = Form(self.objBridge)
        self.cboMakers = Choice()
        for strWho, strWords in _MAKERS:
            self.cboMakers.addItem(shown(strWords), strWho)
        self.cboMakers.setMinimumWidth(200)
        self.cboMakers.activated.connect(lambda _intIndex: self._choose_makers(self.cboMakers.currentData()))
        self.wgtMakers = Line("Who makes backups", " ", self.cboMakers)
        self.pnlMakers.add(self.wgtMakers)
        self.btnBetter = button("", self._use_better)
        self.wgtDisk = Line("Everything is on one disk", " ", self.btnBetter)
        self.pnlMakers.add(self.wgtDisk)
        self.add(self.pnlMakers)

    # Showing

    def refresh(self) -> None:
        """Brings the page up to date. The folders are read beside the window, so that it stays quick."""
        objEngine = self.objEngine
        objNow = self.frmWindow.objLatest
        blnIdle = objNow.objTask is None
        self.btnMake.setEnabled(blnIdle and objEngine.objLayout is not None)
        self.btnForget.parentWidget().setVisible(bool(objEngine.settings.objBackup.strCopyTo))
        self._picked()
        self._show_makers()
        self.wgtSeasons.refresh()
        objOptions = objEngine.settings.objBackup
        self.txtFolder.setText(str(objEngine.backup_folder))
        tupState = (
            objEngine.backup_folder,
            objOptions.strCopyTo,
            objEngine.objLayout,
            blnIdle,
            tuple(objEngine.objHistory.recent(1)),
            self.cboMakers.currentData(),
        )
        if tupState != self._varSeen and not self._blnListing:
            self._varSeen, self._blnListing = tupState, True
            self.objBridge.run(lambda: _look(objEngine), self._fill, fncEnded=self._looked)

    def _looked(self) -> None:
        """The folders can be read again."""
        self._blnListing = False

    def _show_makers(self) -> None:
        """Says who makes backups now, and what that means."""
        strWho = gamecopies.makers(self.objEngine)
        self.cboMakers.setCurrentIndex(self.cboMakers.findData(strWho))
        strText = _MEANING[strWho]
        if gamecopies.waits(self.objEngine):
            strText += " Palworld follows with the next start of the server."
        self.wgtMakers.lblHelp.setText(shown(strText))
        self.pnlMakers.setVisible(self.objEngine.objLayout is not None)

    def _show_disk(self) -> None:
        """Warns when one broken disk would take the world and all its backups, and offers a better place."""
        objSeen = self._objSeen
        self.wgtDisk.setVisible(objSeen.blnApart is False)
        strText = "If it breaks, the world and its backups are gone."
        if objSeen.pthBetter is None:
            strText += " A USB drive or a synced folder is safer."
        elif objSeen.pthBetter == self.objEngine.backup_folder:
            self.btnBetter.setText(shown("Use this app too"))
            strText += " This app keeps its own on another disk."
        else:
            self.btnBetter.setText(shown(f"Use {objSeen.pthBetter.parent}"))
        self.btnBetter.setVisible(objSeen.pthBetter is not None)
        self.wgtDisk.lblHelp.setText(shown(strText))

    def _list(self) -> None:
        """Shows the backups of the chosen kind."""
        objSeen, blnGame = self._objSeen, self._game_shown()
        lstShown = objSeen.lstGame if blnGame else objSeen.lstMade
        self.wgtKinds.setVisible(bool(objSeen.lstGame))
        self.tblList.fill(lstShown)
        intTotal = sum(objOne.intSize for objOne in lstShown)
        self.lblTotal.setText(
            shown(f"{text.count(len(lstShown), 'backup')}, {text.size(intTotal)} in total" if lstShown else "")
        )
        self.lblTotal.setVisible(bool(lstShown))
        self._fit()

    def _game_shown(self) -> bool:
        """Says if Palworld's own copies are on the screen."""
        return self.wgtKinds.intChosen == 1 and bool(self._objSeen.lstGame)

    def _fit(self) -> None:
        """Offers what fits the kind of backup. Palworld looks after its own, so only a copy of one can be kept."""
        blnChosen, blnGame = self.tblList.current is not None, self._game_shown()
        self.btnKeep.setVisible(blnChosen and blnGame)
        self.btnDelete.setVisible(blnChosen and not blnGame)
        self.btnStart.setVisible(blnChosen and not blnGame and self.tblList.current.strReason != "start")

    def _fill(self, objSeen: Seen) -> None:
        """Shows the backups and worlds that were found."""
        self._objSeen = objSeen
        self._list()
        self._show_disk()
        lstWorlds = objSeen.lstWorlds
        self.tblWorlds.fill(lstWorlds)

    def _picked(self) -> None:
        """Lets only the buttons work that fit what is chosen."""
        blnIdle = self.frmWindow.objLatest.objTask is None
        for btnOne in (self.btnBack, self.btnKeep, self.btnBetter, self.cboMakers):
            btnOne.setEnabled(blnIdle)
        objWorld = self.tblWorlds.current
        self.btnLoad.setEnabled(objWorld is not None and not objWorld.blnActive and blnIdle)

    def _open(self, pthFolder: Path) -> None:
        """Opens a folder in the file manager."""
        pthFolder.mkdir(parents=True, exist_ok=True)
        show_place(pthFolder)

    def _open_backups(self) -> None:
        """Opens the folder with the backups that are on the screen."""
        lstGame = self._objSeen.lstGame
        self._open(lstGame[0].pthLocation.parent if self._game_shown() else self.objEngine.backup_folder)

    # Doing

    def _choose_makers(self, strWho: str) -> None:
        """Lets this app, Palworld, both or nobody make backups."""
        if strWho == gamecopies.makers(self.objEngine):
            return
        if strWho == gamecopies.NOBODY and not Ask.sure(
            self.frmWindow, "Go without backups?", _MEANING[strWho], "Go without", blnDanger=True
        ):
            self._show_makers()
            return
        self.objBridge.attempt(lambda: gamecopies.choose(self.objEngine, strWho))
        self.refresh()

    def _use_better(self) -> None:
        """Puts the backups on the other disk. When only Palworld makes them, this app begins to do it too."""
        pthBetter = self._objSeen.pthBetter
        if pthBetter is None or (pthBetter != self.objEngine.backup_folder and not self._move(str(pthBetter))):
            return
        if gamecopies.makers(self.objEngine) == gamecopies.GAME:
            self.objBridge.attempt(lambda: gamecopies.choose(self.objEngine, gamecopies.BOTH))

    def _keep(self) -> None:
        """Turns one of Palworld's copies into a backup of this app."""
        varItem = self.tblList.current
        self.objBridge.attempt(lambda: self.objEngine.keep_copy(varItem))

    def _begin_with(self) -> None:
        """Makes the chosen backup the starting world."""
        backup.set_starting_world(self.objEngine.backup_folder, self.tblList.current)
        self.refresh()

    def _restore(self) -> None:
        """Puts the chosen backup back, after asking."""
        varItem = self.tblList.current
        strRunning = "The server restarts, and everyone is disconnected. " if self.frmWindow.objLatest.running else ""
        if Ask.sure(
            self.frmWindow,
            f"Go back to {text.when(varItem.dblMadeAt)}?",
            f"{strRunning}The world is backed up first.",
            "Restore",
        ):
            self.objBridge.attempt(lambda: self.objEngine.restore(varItem))

    def _check(self) -> None:
        """Checks if the chosen backup is complete."""
        varItem = self.tblList.current

        def look() -> bool:
            """Says if it is. Palworld's own copies are folders, and cannot be saved in parts."""
            if varItem.pthLocation.is_dir():
                gamecopies.check(varItem)
                return True
            with contextlib.suppress(backup.BackupError):
                backup.check(varItem.pthLocation)
                return True
            return False

        def show(blnWhole: bool) -> None:
            """Says how the check ended."""
            if blnWhole:
                self.frmWindow.say(f"The backup from {text.when(varItem.dblMadeAt)} is complete.", "good")
            else:
                self._offer_rest(varItem)

        self.objBridge.run(look, show)

    def _offer_rest(self, objDamaged: backup.Backup) -> None:
        """Offers to save what can still be read of a damaged backup."""
        if Ask.sure(
            self.frmWindow,
            f"The backup from {text.when(objDamaged.dblMadeAt)} is damaged",
            "What can still be read is saved as a new backup. The damaged one stays as it is.",
            "Save the rest",
        ):
            self.objBridge.attempt(lambda: self.objEngine.mend(objDamaged))

    def _delete(self) -> None:
        """Deletes the chosen backup, after asking."""
        varItem = self.tblList.current
        if Ask.sure(
            self.frmWindow,
            f"Delete the backup from {text.when(varItem.dblMadeAt)}?",
            "This cannot be undone.",
            "Delete",
            blnDanger=True,
        ):
            self.objBridge.run(lambda: backup.remove(varItem.pthLocation), lambda _: self._again())

    def _again(self) -> None:
        """Reads the folders again."""
        self._varSeen = None
        self.refresh()

    def _move(self, strFolder: str) -> bool:
        """Uses another folder for backups, and takes those that are there along. Says if it was wanted."""
        intThere = len(self._objSeen.lstMade)
        if intThere and not Ask.sure(
            self.frmWindow, f"Keep backups in {strFolder}?", f"{text.count(intThere, 'backup')} will be moved there.", "Move"
        ):
            self.txtFolder.setText(str(self.objEngine.backup_folder))
            return False
        blnBegun = self.objBridge.attempt(lambda: self.objEngine.move_backups(Path(strFolder)))
        self.txtFolder.setText(strFolder if blnBegun else str(self.objEngine.backup_folder))
        return blnBegun

    def _copy_to(self, strFolder: str) -> None:
        """Uses a second folder for a copy of every backup."""
        self.objEngine.settings.objBackup.strCopyTo = strFolder
        self.txtSecond.setText(strFolder)
        self.objBridge.save_soon()
        self.refresh()

    def _load(self) -> None:
        """Lets the server load the chosen world, after asking."""
        objWorld = self.tblWorlds.current
        strRunning = "The server restarts, and everyone is disconnected. " if self.frmWindow.objLatest.running else ""
        if Ask.sure(self.frmWindow, "Use this world?", f"{strRunning}The world in use now is kept.", "Use this world"):
            self.objBridge.attempt(lambda: self.objEngine.switch_world(objWorld.strId))

    def _add(self) -> None:
        """Copies a world from somewhere else and uses it."""
        strPath = QFileDialog.getExistingDirectory(self.frmWindow, shown("Choose the world folder with Level.sav in it"))
        if strPath and Ask.sure(
            self.frmWindow,
            "Add this world and use it?",
            "For a co-op game, use World tools instead, so the host keeps the character.",
            "Add world",
        ):
            self.objBridge.attempt(lambda: self.objEngine.import_world(Path(strPath)))


create = Backups
